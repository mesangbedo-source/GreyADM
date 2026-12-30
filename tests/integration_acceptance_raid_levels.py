"""RAID-level acceptance integration test — file-backed loop fixtures.

    pytest tests/integration_acceptance_raid_levels.py

Permanent, distribution-neutral acceptance coverage of the five required
Linux software RAID levels (0, 1, 5, 6, 10) as **real kernel mdadm arrays
created through GreyADM's own operations** (`mdadm_create`, `mkfs`,
`mount`, `mdadm_fail`, `mdadm_add`, `mdadm_remove`, `mdadm_stop`), each
step verified independently with native tools (`mdadm --detail`,
`/proc/mdstat`, `findmnt`, `sha256sum`) and through the GreyADM RAID
probe.

Fixtures are provisioned and cleaned up automatically: sparse backing
files plus `losetup` loop devices.  Nothing host-specific is assumed — no
disk serial, no experimental-disk approval, no kernel device name.  The
only block devices this test touches are loop devices backed by files it
creates and deletes, so it is safe on any machine with loop + md support
and elevation.  It never contacts a physical disk.

Each level is an independently identifiable test method with its own md
device number and its own loop fixtures:

    test_raid0_two_members      2 members, no redundancy
    test_raid1_two_members      2 members, 1-device fault tolerance
    test_raid5_three_members    3 members, 1-device fault tolerance
    test_raid6_four_members     4 members, 2-device fault tolerance
    test_raid10_four_members    4 members, 1-device fault tolerance

RAID 5/6 verify their parity guarantees explicitly (one and two
simultaneous member losses) and check the payload SHA-256 before
degradation, during degradation and after recovery.  RAID 0 is exercised
according to its non-redundant architecture: mdadm must refuse to fail a
member, because doing so would destroy the array.

Two readiness rules learned the hard way and encoded here:
  * a freshly created array is transiently "degraded, recovering" while
    the initial resync assembles it — every level waits for all members
    active and the array clean before fault injection;
  * a failed member stays in the superblock until removed, so recovery
    follows the product's canonical fail -> remove -> add sequence and
    then waits for the array to be whole again;

Skips only for genuinely unavoidable environmental limitations — no
elevation, no loop facility, insufficient free space, an occupied md
device name, or a kernel missing the level's md personality.  Every skip
message names the limitation.  (Elevation: this test drives GreyADM's
privileged helper, so run it as root or with `sudo -v` fresh; see the
repository security model.)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core.execute import run_helper              # noqa: E402
from greyadm.probes.raid import collect as raid_collect  # noqa: E402

MEMBER_MB = 256          # per-member backing file size (sparse)
PAYLOAD_MB = 4           # integrity payload written inside the array
READY_TIMEOUT = 120      # seconds for a fresh array to settle
RECOVERY_TIMEOUT = 300   # seconds to wait for a rebuild/resync to finish
WORKDIR_ROOT = os.environ.get("GREYADM_RAID_LEVELS_WORKDIR", "")
FS = "ext4"              # filesystem on top of the array (integrity medium)


# ----------------------------------------------------------------------
# native / GreyADM helpers (independent of the application)
# ----------------------------------------------------------------------
def _sudo(*argv, timeout=180):
    p = subprocess.run(["sudo", "-n", *argv], capture_output=True,
                       text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def _plan(op, args):
    return json.dumps({"root_check": "yes", "confirm": "YES",
                       "plan": [{"op": op, "args": args}]})


def _greyadm(op, args):
    """Run one op through GreyADM's privileged helper; assert success."""
    res = run_helper(["--execute"], stdin=_plan(op, args))
    assert res.get("ok"), f"op {op} failed: {res}"
    return res


def _greyadm_try(op, args):
    """Non-fatal variant: returns the helper result."""
    return run_helper(["--execute"], stdin=_plan(op, args))


def _mdstat() -> str:
    with open("/proc/mdstat") as fh:
        return fh.read()


def _mdstat_line(md: str) -> str:
    name = md.rsplit("/", 1)[-1]
    for line in _mdstat().splitlines():
        if line.startswith(name + " :"):
            return line
    return ""


def _detail(md: str) -> tuple[int, str]:
    rc, out, _ = _sudo("mdadm", "--detail", md)
    return rc, out


def _detail_fields(md: str) -> dict:
    """The human-readable mdadm --detail fields this test relies on."""
    rc, out = _detail(md)
    if rc != 0:
        return {}
    f: dict = {}
    m = re.search(r"^\s*State\s*:\s*(.+?)\s*$", out, re.M)
    if m:
        f["state"] = m.group(1)
    for key in ("Active Devices", "Failed Devices", "Raid Devices",
                "Spare Devices"):
        m = re.search(rf"^\s*{re.escape(key)}\s*:\s*(\d+)", out, re.M)
        if m:
            f[key.lower().replace(" ", "_")] = int(m.group(1))
    return f


def _detail_export(md: str) -> dict:
    rc, out, _ = _sudo("mdadm", "--detail", md, "--export")
    if rc != 0:
        return {}
    d = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            d[k] = v
    return d


def _member_devices(export: dict) -> list[str]:
    return sorted(v for k, v in export.items()
                  if k.startswith("MD_DEVICE_") and k.endswith("_DEV"))


def _probe(md: str) -> dict | None:
    for a in raid_collect().get("arrays", []):
        if a.get("path") == md:
            return a
    return None


def _wait_active(md: str, members: int, timeout: int) -> bool:
    """Wait until every member is active again (rebuild finished).

    The rebuilding device is not counted as active until it completes,
    so this is the real 'rebuild done' signal — unlike sync_action,
    which is idle both before the rebuild starts and after it ends.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _detail_fields(md).get("active_devices") == members:
            return True
        time.sleep(1.0)
    return False


def _wait_healthy(md: str, members: int,
                  timeout: int = READY_TIMEOUT) -> bool:
    """Poll until the array is whole again: every member active, nothing
    failed, no spare left over, and not degraded/recovering.

    A freshly created array is transiently 'degraded, recovering' while
    the initial resync assembles it, and a rebuild likewise keeps the
    rebuilding device out of the active count — so 'sync_action == idle'
    alone is NOT a safe completion signal (it is true before the rebuild
    even starts).  The member/health counts are the real end state.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        f = _detail_fields(md)
        state = f.get("state", "")
        if f.get("active_devices") == members and f.get("failed_devices") == 0 \
                and f.get("spare_devices", 0) == 0 \
                and "degraded" not in state and "recovering" not in state:
            return True
        time.sleep(1.0)
    return False


def _free_bytes() -> int:
    root = WORKDIR_ROOT or tempfile.gettempdir()
    return shutil.disk_usage(root).free


def _required_bytes(members: int, spares: int) -> int:
    # sparse backing files: worst case where every block is written
    return ((members + spares) * MEMBER_MB + PAYLOAD_MB) * 1024 * 1024


def _workdir(tag: str) -> str:
    root = WORKDIR_ROOT
    if not root:
        for cand in ("/var/tmp", tempfile.gettempdir()):
            if os.path.isdir(cand) and shutil.disk_usage(cand).free \
                    >= _required_bytes(1, 1):
                root = cand
                break
        root = root or tempfile.gettempdir()
    return tempfile.mkdtemp(prefix=f"greyadm-raid-{tag}-", dir=root)


# ----------------------------------------------------------------------
# base class: fixture lifecycle + shared verification steps
# ----------------------------------------------------------------------
class _RaidLevelAcceptance(unittest.TestCase):
    LEVEL = ""
    MEMBERS = 0
    SPARES = 0
    MD = ""

    work = mnt = payload = None
    loops: list[str] = []
    spares: list[str] = []
    expect_sha = ""

    def setUp(self):
        self.failed: list[str] = []
        self.added: list[str] = []

    @classmethod
    def setUpClass(cls):
        if not _elevated():
            raise unittest.SkipTest(
                "elevation unavailable: this acceptance test drives "
                "GreyADM's privileged helper (sudo -n). Run as root, or "
                "refresh `sudo -v` in the same session first.")
        if not _loop_facility():
            raise unittest.SkipTest(
                "loop facility unavailable: /dev/loop-control or losetup "
                "missing — cannot provision disposable fixtures.")
        need = _required_bytes(cls.MEMBERS, cls.SPARES)
        if _free_bytes() < need:
            raise unittest.SkipTest(
                f"insufficient free space for {cls.LEVEL} fixtures: need "
                f"{need >> 20} MiB, have {_free_bytes() >> 20} MiB "
                f"(set GREYADM_RAID_LEVELS_WORKDIR to a larger filesystem).")
        personalities = open("/proc/mdstat").readline()
        if cls.LEVEL not in personalities:
            raise unittest.SkipTest(
                f"kernel md personality for {cls.LEVEL} not loaded "
                f"(/proc/mdstat: {personalities.strip()}).")
        if os.path.exists(cls.MD):
            raise unittest.SkipTest(
                f"{cls.MD} already exists — refusing to touch an unknown array.")

        cls.work = _workdir(cls.LEVEL)
        cls.mnt = os.path.join(cls.work, "mnt")
        os.makedirs(cls.mnt, exist_ok=True)
        cls.payload = os.path.join(cls.work, "payload.bin")
        data = os.urandom(PAYLOAD_MB * 1024 * 1024)
        with open(cls.payload, "wb") as fh:
            fh.write(data)
        cls.expect_sha = hashlib.sha256(data).hexdigest()

        # per-class fixture lists: never mutate the base-class defaults
        cls.loops = []
        cls.spares = []
        for i in range(cls.MEMBERS + cls.SPARES):
            img = os.path.join(cls.work, f"img{i}.img")
            rc, _, err = _sudo("truncate", "-s", f"{MEMBER_MB}M", img)
            assert rc == 0, f"cannot create backing file {img}: {err}"
            rc, out, err = _sudo("losetup", "-f", "--show", img)
            assert rc == 0, f"losetup failed for {img}: {err}"
            dev = out.strip()
            assert dev.startswith("/dev/loop"), f"unexpected device {dev}"
            (cls.loops if i < cls.MEMBERS else cls.spares).append(dev)

    @classmethod
    def tearDownClass(cls):
        # best-effort, order-safe teardown: unmount, stop the array,
        # detach every loop, delete the workdir.  Native --stop --force is
        # the cleanup path; the product op is exercised inside the tests.
        try:
            if cls.mnt:
                _sudo("umount", cls.mnt)
            if cls.MD and os.path.exists(cls.MD):
                _sudo("mdadm", "--stop", "--force", cls.MD)
                for _ in range(20):
                    if not os.path.exists(cls.MD):
                        break
                    time.sleep(0.5)
            for dev in cls.loops + cls.spares:
                _sudo("losetup", "-d", dev)
        finally:
            if cls.work:
                shutil.rmtree(cls.work, ignore_errors=True)
            cls.loops, cls.spares = [], []
            cls.work = cls.mnt = cls.payload = None

    # -- shared steps ---------------------------------------------------
    def create_and_verify(self):
        """Create through the product op; wait for the array to settle."""
        _greyadm("mdadm_create", {
            "device": self.MD, "level": self.LEVEL,
            "raid_devices": self.MEMBERS, "devices": self.loops})
        export = _detail_export(self.MD)
        assert export, f"mdadm --detail --export failed for {self.MD}"
        assert export.get("MD_LEVEL") == self.LEVEL, \
            f"kernel level is {export.get('MD_LEVEL')!r}, want {self.LEVEL}"
        assert export.get("MD_DEVICES") == str(self.MEMBERS), \
            f"member count {export.get('MD_DEVICES')} != {self.MEMBERS}"
        members = _member_devices(export)
        assert members == sorted(self.loops), \
            f"member devices {members} != {sorted(self.loops)}"
        assert self.LEVEL in _mdstat_line(self.MD), _mdstat_line(self.MD)
        assert _wait_healthy(self.MD, self.MEMBERS), \
            f"array never settled: {_detail_fields(self.MD)}"
        # GreyADM's own status surface must agree.
        probe = _probe(self.MD)
        assert probe, f"GreyADM raid probe misses {self.MD}: {raid_collect()}"
        assert probe.get("level") == self.LEVEL, probe
        assert len(probe.get("devices", [])) == self.MEMBERS, probe

    def seed_and_mount(self):
        """mkfs + mount through product ops; write and hash the payload."""
        _greyadm("mkfs", {"device": self.MD, "fstype": FS})
        res = _greyadm("mount", {"source": self.MD, "target": self.mnt,
                                 "fstype": FS})
        assert res.get("ok"), res
        rc, fm, _ = _sudo("findmnt", "-no", "SOURCE,FSTYPE", self.mnt)
        assert rc == 0 and self.MD.rsplit("/", 1)[-1] in fm and FS in fm, \
            f"findmnt disagrees with the mount: {fm!r}"
        rc, _, err = _sudo("cp", self.payload,
                           os.path.join(self.mnt, "payload.bin"))
        assert rc == 0, f"cannot stage payload: {err}"
        self.assertEqual(self._mounted_sha(), self.expect_sha,
                         "SHA-256 mismatch on a freshly seeded array")

    def _mounted_sha(self) -> str:
        rc, out, err = _sudo("sha256sum", os.path.join(self.mnt, "payload.bin"))
        assert rc == 0, f"sha256sum failed: {err}"
        return out.split()[0]

    def fail_member(self, member: str):
        self.failed.append(member)
        _greyadm("mdadm_fail", {"device": self.MD, "member": member})

    def add_member(self, member: str):
        self.added.append(member)
        _greyadm("mdadm_add", {"device": self.MD, "member": member})

    def remove_member(self, member: str):
        """mdadm refuses a hot-remove of a healthy member and the
        fail->remove transition is racy (transient EBUSY): retry."""
        last = None
        for _ in range(15):
            last = _greyadm_try("mdadm_remove",
                                {"device": self.MD, "member": member})
            if last.get("ok"):
                return
            time.sleep(2)
        raise AssertionError(f"mdadm_remove never succeeded: {last}")

    def assert_degraded(self, failed: list[str]):
        """The array must report the failed members and stay readable."""
        line = _mdstat_line(self.MD)
        assert line, f"{self.MD} vanished from /proc/mdstat"
        for m in failed:
            assert m.rsplit("/", 1)[-1] in line, \
                f"failed member {m} missing from mdstat: {line}"
        f = _detail_fields(self.MD)
        state = f.get("state", "")
        assert f.get("failed_devices") == len(failed), \
            f"failed-device count {f.get('failed_devices')} != {len(failed)}"
        assert f.get("active_devices") == self.MEMBERS - len(failed), \
            f"active count {f.get('active_devices')} != " \
            f"{self.MEMBERS - len(failed)} ({state!r})"
        assert "degraded" in state, f"array not reported degraded: {state!r}"
        self.assertEqual(self._mounted_sha(), self.expect_sha,
                         "data integrity lost while degraded")

    def recover(self):
        """Canonical recovery: add the replacements while the failed
        members are still present (md only schedules a rebuild into a
        slot still marked faulty), let the rebuild FINISH, then drop the
        failed members and require a clean, whole array.

        Both orderings matter and are verified here:
          * removing the failed member *before* adding the replacement
            leaves the spare idle — md will not rebuild into a merely
            free slot;
          * removing the failed member *while* the spare is still
            rebuilding aborts the rebuild (raid1 is left with a single
            active member), so the rebuild must complete first.
        """
        assert len(self.spares) >= len(self.failed), \
            f"not enough provisioned replacements ({len(self.spares)}) for " \
            f"{len(self.failed)} failed members"
        for replacement in self.spares:
            self.add_member(replacement)
        assert _wait_active(self.MD, self.MEMBERS, RECOVERY_TIMEOUT), \
            f"rebuild never completed: {_detail_fields(self.MD)} " \
            f"mdstat={_mdstat_line(self.MD)!r}"
        for old in self.failed:
            self.remove_member(old)
        assert _wait_healthy(self.MD, self.MEMBERS, READY_TIMEOUT), \
            f"array never became healthy after recovery: " \
            f"{_detail_fields(self.MD)} mdstat={_mdstat_line(self.MD)!r}"
        export = _detail_export(self.MD)
        assert export.get("MD_DEVICES") == str(self.MEMBERS), \
            f"active member count after recovery {export.get('MD_DEVICES')}"
        listed = _member_devices(export)
        for replacement in self.added:
            assert replacement in listed, \
                f"replacement {replacement} absent after recovery: {listed}"
        for old in self.failed:
            assert old not in listed, \
                f"failed member {old} still in array: {listed}"
        f = _detail_fields(self.MD)
        state = f.get("state", "")
        # mdadm reports "State : active" (not "clean") once a filesystem
        # has been written through the array, so health is asserted on
        # the device counts plus the absence of any fault word.
        assert f.get("active_devices") == self.MEMBERS \
            and f.get("failed_devices") == 0 \
            and f.get("spare_devices", 0) == 0, \
            f"array not whole after recovery: {f}"
        assert not any(w in state for w in ("degraded", "broken", "inactive",
                                            "recovering")), \
            f"array reports a fault after recovery: state={state!r} {f}"
        probe = _probe(self.MD)
        assert probe and not any(d.get("failed") for d in probe.get("devices", [])), \
            f"GreyADM probe still reports a failed member: {probe}"
        self.assertEqual(self._mounted_sha(), self.expect_sha,
                         "SHA-256 mismatch after recovery")

    def stop_array(self):
        """Stop through the product op and verify it is really gone."""
        _greyadm("mdadm_stop", {"device": self.MD})
        for _ in range(20):
            if not os.path.exists(self.MD):
                break
            time.sleep(0.5)
        assert not os.path.exists(self.MD), f"{self.MD} still present"
        assert self.MD.rsplit("/", 1)[-1] not in _mdstat(), _mdstat()

    def teardown_array(self):
        _sudo("umount", self.mnt)
        self.stop_array()


# ----------------------------------------------------------------------
# environment preconditions (explicit, named limitations only)
# ----------------------------------------------------------------------
def _elevated() -> bool:
    return subprocess.run(["sudo", "-n", "true"],
                          capture_output=True).returncode == 0


def _loop_facility() -> bool:
    return os.path.exists("/dev/loop-control") and shutil.which("losetup")


# ----------------------------------------------------------------------
# one independently identifiable acceptance test per RAID level
# ----------------------------------------------------------------------
class Raid0Acceptance(_RaidLevelAcceptance):
    """RAID 0 — striping, no redundancy (2 members)."""
    LEVEL, MEMBERS, SPARES, MD = "raid0", 2, 0, "/dev/md910"

    def test_raid0_two_members(self):
        self.create_and_verify()
        self.seed_and_mount()
        # Non-redundant by architecture: mdadm must REFUSE to fail a
        # member, because the array would be destroyed.  The refusal is
        # the product-level proof of non-redundancy; the array must stay
        # healthy and the data intact afterwards.
        before = _detail_fields(self.MD)
        res = _greyadm_try("mdadm_fail", {"device": self.MD,
                                          "member": self.loops[0]})
        assert not res.get("ok"), \
            f"raid0 accepted a member failure — unexpected: {res}"
        assert "will be failed" in json.dumps(res) or \
            "Cannot remove" in json.dumps(res), res
        after = _detail_fields(self.MD)
        assert after.get("active_devices") == before.get("active_devices") \
            and after.get("failed_devices") == 0, \
            f"raid0 array changed after a refused failure: {after}"
        self.assertEqual(self._mounted_sha(), self.expect_sha,
                         "raid0 data changed after a refused member failure")
        self.teardown_array()


class Raid1Acceptance(_RaidLevelAcceptance):
    """RAID 1 — mirroring, one-device fault tolerance (2 members)."""
    LEVEL, MEMBERS, SPARES, MD = "raid1", 2, 1, "/dev/md911"

    def test_raid1_two_members(self):
        self.create_and_verify()
        self.seed_and_mount()
        self.fail_member(self.loops[0])
        self.assert_degraded([self.loops[0]])
        self.recover()
        self.teardown_array()


class Raid5Acceptance(_RaidLevelAcceptance):
    """RAID 5 — single distributed parity, one-device fault tolerance."""
    LEVEL, MEMBERS, SPARES, MD = "raid5", 3, 1, "/dev/md912"

    def test_raid5_three_members(self):
        self.create_and_verify()
        self.seed_and_mount()
        self.fail_member(self.loops[0])
        self.assert_degraded([self.loops[0]])
        self.recover()
        self.teardown_array()


class Raid6Acceptance(_RaidLevelAcceptance):
    """RAID 6 — dual distributed parity, two simultaneous member losses."""
    LEVEL, MEMBERS, SPARES, MD = "raid6", 4, 2, "/dev/md913"

    def test_raid6_four_members(self):
        self.create_and_verify()
        self.seed_and_mount()
        # two devices fail at once: dual parity must keep the array up
        self.fail_member(self.loops[0])
        self.fail_member(self.loops[1])
        self.assert_degraded([self.loops[0], self.loops[1]])
        self.recover()
        self.teardown_array()


class Raid10Acceptance(_RaidLevelAcceptance):
    """RAID 10 — striped mirrors, one-device fault tolerance (4 members)."""
    LEVEL, MEMBERS, SPARES, MD = "raid10", 4, 1, "/dev/md914"

    def test_raid10_four_members(self):
        self.create_and_verify()
        self.seed_and_mount()
        self.fail_member(self.loops[0])
        self.assert_degraded([self.loops[0]])
        self.recover()
        self.teardown_array()


if __name__ == "__main__":
    unittest.main()
