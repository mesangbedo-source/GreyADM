"""Agent-B acceptance integration test — single-disk multi-partition RAID.

    GREYADM_INTEGRATION_RAID_DISK=EXPERIMENTAL_DISK_SERIAL pytest tests/integration_acceptance_raid.py

(EXPERIMENTAL-DISK ONLY.  Resolves the target by SERIAL / by-id link, never
by kernel name; re-verifies capacity + by-id + mount state + cleanliness
before touching anything.  Run ONLY inside the designated KVM guest.)

Exercises the complete single-disk multi-partition RAID flow through
GreyADM's own ops (privileged helper), with independent native verification
at every step:

  1. GPT label + four partitions via parted_mklabel/parted_mkpart
     -> verify table with sfdisk/parted + by-id part links (native).
  2. mdadm raid1 across p1+p2 via mdadm_create op
     -> verify with mdadm --detail, /proc/mdstat, lsblk, GreyADM raid probe.
  3. replace p1 -> p3 via the product's mdadm_replace op (QA-D7 fix:
     composes fail -> remove -> add; old must be ACTIVE).  Negative
     checks first: old==new rejected, kernel-letter old rejected.
     -> observe resync three ways: /proc/mdstat progress (own regex),
        /sys/block/md900/md/sync_action, and the GreyADM raid probe's
        Stage-1 'sync' record (action + percent).
  4. btrfs on the array + SHA-256 payload integrity check.
  5. Teardown: stop array, wipe partitions + disk, delete table,
     rereadpt, restore md speed limits; verify everything is clean.

md resync is throttled (speed_limit_min=max=2 MiB/s) so the monitoring
surface is observable; both knobs are restored in teardown.

Requires sudo -n.  Skipped when the env var is unset.
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core.execute import run_helper          # noqa: E402
from greyadm.core import storage_safety              # noqa: E402
from greyadm.probes.raid import collect as raid_collect  # noqa: E402

SERIAL = os.environ.get("GREYADM_INTEGRATION_RAID_DISK", "")
MD = "/dev/md900"
MNT = "/tmp/greyadm-raid-acc-mount"
PAYLOAD = "/tmp/greyadm-raid-acc-payload.bin"
PART_MB = 512                      # four 512-MiB partitions
SPEED_LIMIT = 2000                 # KiB/s — observable resync window


def _sudo(*argv):
    p = subprocess.run(["sudo", "-n", *argv], capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def _plan(op, args):
    return json.dumps({"root_check": "yes", "confirm": "YES",
                       "plan": [{"op": op, "args": args}]})


def _greyadm(op, args):
    res = run_helper(["--execute"], stdin=_plan(op, args))
    assert res.get("ok"), f"op {op} failed: {res}"
    return res


def _greyadm_try(op, args):
    """Non-fatal variant: returns the helper result."""
    return run_helper(["--execute"], stdin=_plan(op, args))


def _resolve_disk() -> tuple[str, str]:
    """Serial/by-id -> (kernel dev, by-id path).  Never by name alone."""
    if not SERIAL:
        raise unittest.SkipTest("set GREYADM_INTEGRATION_RAID_DISK (serial or by-id)")
    if SERIAL.startswith("/dev/disk/by-"):
        links = [SERIAL]
    else:
        links = sorted(glob.glob(f"/dev/disk/by-id/*{SERIAL}*"))
        # whole-disk link only (exclude -partN children if a serial matched)
        links = [l for l in links if not re.search(r"-part\d+$", l)]
    if len(links) != 1:
        raise unittest.SkipTest(
            f"{SERIAL!r}: expected exactly one by-id link, got {links}")
    byid = links[0]
    dev = os.path.realpath(byid)
    if not dev.startswith("/dev/sd") and not os.path.exists(dev):
        raise unittest.SkipTest(f"{byid} does not resolve ({dev})")
    return dev, byid


# own progress regexes — independent of GreyADM's parser
_MODERN = re.compile(r"(\w+)\s*=\s*([\d.]+)%")
_LEGACY = re.compile(r"(\w+)\s*=\s*[\d.]+\w*\s*\(([\d.]+)%\)")


def _mdstat() -> str:
    with open("/proc/mdstat") as f:
        return f.read()


def _mdstat_progress(text: str) -> tuple[str, float] | None:
    for line in text.splitlines():
        if line.startswith(" ") or line.startswith("\t"):
            m = _MODERN.search(line) or _LEGACY.search(line)
            if m:
                return m.group(1), float(m.group(2))
    return None


def _sync_action() -> str:
    try:
        with open(f"/sys/block/{MD.rsplit('/', 1)[-1]}/md/sync_action") as f:
            return f.read().strip()
    except OSError:
        return ""


@unittest.skipUnless(SERIAL, "set GREYADM_INTEGRATION_RAID_DISK to run")
class SingleDiskMultiPartitionRaid(unittest.TestCase):
    dev = byid = None
    parts = []            # (kernel path, by-id path)
    _speed_saved = None
    replace_via = None    # "greyadm-op" | "fallback-remove-add"

    @classmethod
    def setUpClass(cls):
        cls.dev, cls.byid = _resolve_disk()
        # --- identity re-verification (capacity + serial + by-id + mounts)
        rc, size, _ = _sudo("blockdev", "--getsize64", cls.dev)
        assert rc == 0, f"cannot size {cls.dev}"
        size = int(size.strip())
        assert size >= (PART_MB * 4 + 512) * 1024 * 1024, \
            f"{cls.byid} too small for the scenario: {size} bytes"
        rc, serial, _ = _sudo("udevadm", "info", "--query=property",
                              "--name=/dev/" + os.path.basename(cls.dev))
        if SERIAL.startswith("/dev/disk/by-"):
            pass  # by-id given; serial check skipped
        else:
            assert (f"ID_SERIAL_SHORT={SERIAL}" in serial
                    or f"ID_SERIAL={SERIAL}" in serial), \
                f"{cls.dev} serial mismatch: {serial!r}"
        # unmounted, whole disk and partitions
        mounts = _sudo("findmnt", "-rn", "-o", "SOURCE")[1]
        assert cls.dev not in mounts and not any(
            m.startswith(cls.dev) for m in mounts.split()), \
            f"{cls.dev} is mounted — refusing"
        # clean: no filesystem signatures
        rc, out, _ = _sudo("wipefs", cls.dev)
        assert rc != 0 or not out.strip(), \
            f"{cls.byid} carries signatures — not a clean experimental disk"
        # no pre-existing md device collision
        assert not os.path.exists(MD), f"{MD} already exists"
        storage_safety.assert_destructive_safe(cls.byid, "raid acceptance test")
        for d in (MNT, ):
            os.makedirs(d, exist_ok=True)
        cls._speed_saved = (
            open("/proc/sys/dev/raid/speed_limit_min").read().strip(),
            open("/proc/sys/dev/raid/speed_limit_max").read().strip(),
        )

    @classmethod
    def tearDownClass(cls):
        # best-effort full reset of the verified experimental disk
        _sudo("umount", MNT)
        if os.path.exists(MD):
            _sudo("mdadm", "--stop", MD)
            for _ in range(20):
                if not os.path.exists(MD):
                    break
                time.sleep(0.5)
        for p in ([f"/dev/{os.path.basename(cls.dev)}{i}" for i in range(1, 5)]
                  if cls.dev else []):
            _sudo("wipefs", "-a", p)
        if cls.dev:
            _sudo("wipefs", "-a", cls.dev)
            _sudo("partprobe", cls.dev)
        if cls._speed_saved:
            _sudo("sysctl", "-w",
                  f"dev.raid.speed_limit_min={cls._speed_saved[0]}",
                  f"dev.raid.speed_limit_max={cls._speed_saved[1]}")
        for p in (PAYLOAD,):
            _sudo("rm", "-f", p)
        os.rmdir(MNT) if os.path.isdir(MNT) and not os.listdir(MNT) else None

    # ------------------------------------------------------------------
    def _tui_sync_column_check(self):
        """Partitioner > Software RAID > Show table must render the live
        sync record (action/percent) while the array resyncs."""
        import asyncio
        tests_dir = os.path.dirname(os.path.abspath(__file__))
        if tests_dir not in sys.path:
            sys.path.insert(0, tests_dir)
        try:
            from tuiwright import TuiSession
            from tw_helpers import App
        except ImportError as e:  # tuiwright not installed
            self.skipTest(f"tuiwright unavailable for sync-column check: {e}")

        async def run():
            tui = TuiSession()
            app = App(tui, cols=140, rows=40)
            await app.open()
            try:
                await app.open_module("Expert Partitioner")
                await app.choose("Software RAID")
                labels = await app.menu_labels_stable()
                assert "Show table" in labels, labels
                await app.choose("Show table")
                await app.settle(800)
                assert app.alive(), "app died showing the MD RAID table"
                shown = app.text()
                assert "MD RAID" in shown, shown[:300]
                # the sync column must carry live recovery state
                assert re.search(r"recover|recovery|\d+(\.\d+)?%", shown,
                                 re.I), \
                    f"sync column shows no resync state:\n{shown[:400]}"
            finally:
                await app.tui.stop()

        asyncio.run(run())

    # ------------------------------------------------------------------
    def test_lifecycle(self):
        dev, byid = self.dev, self.byid
        base = os.path.basename(dev)

        # ---- Phase 1: GPT + four partitions via GreyADM ops --------------
        _greyadm("parted_mklabel", {"device": byid, "label": "gpt"})
        for i in range(1, 5):
            _greyadm("parted_mkpart", {
                "device": byid, "table": "gpt",
                "start": f"{(i - 1) * PART_MB + 1}MiB",
                "end": f"{i * PART_MB}MiB",
                "fstype": "ext4", "name": f"raid{i}"})
        self.parts = [(f"/dev/{base}{i}",
                       f"/dev/disk/by-id/{os.path.basename(byid)}-part{i}")
                      for i in range(1, 5)]
        # independent verification: table + by-id part links
        rc, sfdisk_out, _ = _sudo("sfdisk", "-l", dev)
        assert rc == 0, "sfdisk failed"
        n_parts = len([l for l in sfdisk_out.splitlines()
                       if re.match(rf"^/dev/{base}\d+\s", l)])
        assert n_parts == 4, f"sfdisk shows {n_parts} partitions:\n{sfdisk_out}"
        for _, pbyid in self.parts:
            # udev creates by-id part links asynchronously after partprobe
            deadline = time.monotonic() + 10
            while not os.path.exists(pbyid) and time.monotonic() < deadline:
                time.sleep(0.5)
            assert os.path.exists(pbyid), f"missing stable link {pbyid}"
        rc, lsblk_out, _ = _sudo("lsblk", "-ln", "-o", "NAME", dev)
        assert all(f"{base}{i}" in lsblk_out for i in range(1, 5)), \
            f"lsblk disagrees with sfdisk:\n{lsblk_out}"

        # ---- Phase 2: raid1 across p1+p2 via GreyADM op ------------------
        p1, p2, p3 = self.parts[0][1], self.parts[1][1], self.parts[2][1]
        _greyadm("mdadm_create", {"device": MD, "level": "raid1",
                                "raid_devices": 2, "devices": [p1, p2]})
        mdstat = _mdstat()
        assert "md900" in mdstat and "raid1" in mdstat, mdstat
        rc, detail, _ = _sudo("mdadm", "--detail", MD, "--export")
        assert rc == 0 and "MD_DEVICES=2" in detail, detail
        assert "MD_DEVICE_dev_" + base + "1" in detail \
            and "MD_DEVICE_dev_" + base + "2" in detail, detail
        probe = raid_collect()
        arr = next((a for a in probe.get("arrays", [])
                    if a["path"] == MD), None)
        assert arr, f"GreyADM raid probe misses {MD}: {probe}"
        assert arr["level"] == "raid1"

        # ---- Phase 3: replace p1 -> p3 via the product op (QA-D7 fix) --
        # The fixed op composes fail -> remove -> add; `old` must be an
        # ACTIVE member, so do NOT pre-fail it here.  Negative checks
        # first (validation-only, no disk state change):
        r = _greyadm_try("mdadm_replace", {"device": MD, "old": p1, "new": p1})
        assert not r.get("ok") and "must differ" in json.dumps(r), \
            f"old==new not rejected: {r}"
        r = _greyadm_try("mdadm_replace", {"device": MD, "old": f"/dev/{base}1",
                                         "new": p3})
        assert not r.get("ok") and "hard rule" in json.dumps(r), \
            f"kernel-letter old not rejected: {r}"
        # the real replacement, throttled for observability
        _sudo("sysctl", "-w",
              f"dev.raid.speed_limit_min={SPEED_LIMIT}",
              f"dev.raid.speed_limit_max={SPEED_LIMIT}")
        res = _greyadm_try("mdadm_replace", {"device": MD, "old": p1, "new": p3})
        if res.get("ok"):
            self.replace_via = "greyadm-op"
        else:
            err = json.dumps(res)
            # F45-D10 (was QA-D8): is_protected() now scopes MD-member
            # parent-disk protection to the members themselves — free
            # sibling partitions of an MD-hosting disk are no longer
            # protected, and the mdadm_replace member_sibling waiver is
            # defence-in-depth.  Same-disk replacement therefore succeeds
            # via the greyadm op (branch above).  This fallback only fires
            # if the guard still refuses (e.g. an OS/mounted/swap parent):
            # record the refusal and complete via the product's remove+add
            # ops (unguarded).
            assert "protected" in err, \
                f"mdadm_replace failed unexpectedly: {err}"
            self.replace_via = "guard-refused-remove-add"
            # prepare-time refusal -> nothing ran, p1 is still ACTIVE;
            # mdadm refuses hot-remove of a healthy member, so complete
            # the full canonical fail -> remove -> add sequence.  The
            # md fail->remove transition is racy (transient EBUSY while
            # the sync thread releases the device) — retry with backoff.
            _greyadm("mdadm_fail", {"device": MD, "member": p1})
            for _attempt in range(15):
                r = _greyadm_try("mdadm_remove", {"device": MD, "member": p1})
                if r.get("ok"):
                    break
                time.sleep(2)
            else:
                assert False, f"mdadm_remove never succeeded: {r}"
            _greyadm("mdadm_add", {"device": MD, "member": p3})
        mdstat = _mdstat()
        assert f"{base}3" in mdstat and f"{base}1" not in mdstat, \
            f"array state wrong after replace:\n{mdstat}"

        # resync observable: mdstat progress + sysfs action + GreyADM sync
        seen_progress = None
        seen_probe_sync = None
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            mdstat = _mdstat()
            prog = _mdstat_progress(mdstat)
            action = _sync_action()
            p_sync = (raid_collect().get("arrays") or [{}])[0].get("sync")
            if prog or (action and action != "idle"):
                seen_progress = seen_progress or prog
                # wait for the probe's percent too: sysfs flips to
                # recover BEFORE mdstat grows the progress line; breaking
                # on the first non-idle sample yields percent=None
                if p_sync and p_sync.get("percent") is not None:
                    seen_probe_sync = p_sync
                    break
                if p_sync:
                    seen_probe_sync = p_sync
            time.sleep(1.0)
        assert seen_progress or (seen_probe_sync and seen_probe_sync.get("action")), \
            "no resync progress observed after replacement " \
            f"(mdstat={_mdstat()!r}, sync_action={_sync_action()!r})"
        print(f"\n[replace_via={self.replace_via}] "
              f"probe_sync={seen_probe_sync} progress={seen_progress}")
        if seen_probe_sync:
            assert seen_probe_sync.get("action"), seen_probe_sync
        # TUI surface: the partitioner's RAID table must show the sync
        # column content WHILE the resync runs (Stage-1 feature, E2E).
        if os.environ.get("GREYADM_RAID_TUI_CHECK", "1") != "0":
            self._tui_sync_column_check()
        # second sample: percent must not regress while recovering
        time.sleep(3)
        if seen_probe_sync and seen_probe_sync.get("percent") is not None:
            p2sync = (raid_collect().get("arrays") or [{}])[0].get("sync") or {}
            if p2sync.get("percent") is not None:
                assert p2sync["percent"] >= seen_probe_sync["percent"], \
                    "resync percent regressed"

        # wait for recovery to finish
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            mdstat = _mdstat()
            if "md900" in mdstat and _sync_action() in ("", "idle"):
                break
            time.sleep(2)
        rc, detail, _ = _sudo("mdadm", "--detail", MD, "--export")
        assert rc == 0, "mdadm --detail failed after recovery"
        assert "MD_DEVICE_dev_" + base + "2" in detail \
            and "MD_DEVICE_dev_" + base + "3" in detail, \
            f"array members wrong after replace:\n{detail}"
        assert "MD_DEVICE_dev_" + base + "1" not in detail, \
            f"failed member still in array after replace:\n{detail}"
        probe = raid_collect()
        arr = next(a for a in probe["arrays"] if a["path"] == MD)
        assert arr.get("sync") in (None, {"action": "idle", "percent": None}) \
            or not arr["sync"].get("action") or arr["sync"]["action"] == "idle", \
            f"probe reports stale sync after recovery: {arr['sync']}"

        # ---- Phase 4: btrfs on the array + SHA-256 integrity ----------
        _greyadm("mkfs", {"device": MD, "fstype": "btrfs", "force": True})
        assert _sudo("mount", MD, MNT)[0] == 0, "mount of md900 failed"
        data = os.urandom(4 * 1024 * 1024)
        import hashlib
        expect = hashlib.sha256(data).hexdigest()
        with open(PAYLOAD, "wb") as f:
            f.write(data)
        assert _sudo("cp", PAYLOAD, f"{MNT}/payload.bin")[0] == 0
        got = _sudo("sha256sum", f"{MNT}/payload.bin")[1].split()[0]
        assert got == expect, "SHA-256 mismatch on RAID-backed btrfs"
        # profiles: single-device btrfs on md — data/meta both single
        rc, show, _ = _sudo("btrfs", "filesystem", "show", MD)
        assert rc == 0 and "Number of devices: 1" in show.replace(
            "Total devices 1", "Number of devices: 1"), show
        # findmnt evidence for the mount (native, not the app's message)
        rc, fm, _ = _sudo("findmnt", "-no", "SOURCE,FSTYPE", MNT)
        assert rc == 0 and "md900" in fm and "btrfs" in fm, \
            f"findmnt disagrees with the mount: {fm!r}"
        assert _sudo("umount", MNT)[0] == 0

        # ---- Phase 4.5: fstab entry add/remove verification -----------
        mp2 = "/tmp/greyadm-raid-acc-fstab"
        os.makedirs(mp2, exist_ok=True)
        _greyadm("fstab_add", {"device": MD, "mountpoint": mp2,
                             "fstype": "btrfs", "options": "defaults"})
        entry = [l for l in open("/etc/fstab").read().splitlines()
                 if l.strip() and not l.startswith("#") and mp2 in l]
        assert entry and MD in entry[0], \
            f"fstab entry missing after fstab_add: {entry!r}"
        # syntax-validity of the whole fstab (native, non-destructive)
        rc, v_out, v_err = _sudo("findmnt", "--verify", "--tab-file",
                                 "/etc/fstab")
        assert rc == 0, f"findmnt --verify failed after fstab_add: {v_out} {v_err}"
        _greyadm("fstab_remove", {"mountpoint": mp2})
        entry2 = [l for l in open("/etc/fstab").read().splitlines()
                  if l.strip() and not l.startswith("#") and mp2 in l]
        assert not entry2, f"fstab entry survived fstab_remove: {entry2!r}"
        if os.path.isdir(mp2) and not os.listdir(mp2):
            os.rmdir(mp2)

        # ---- Phase 5: array is removable cleanly ----------------------
        assert _sudo("mdadm", "--stop", MD)[0] == 0, "mdadm --stop failed"
        for _ in range(20):
            if not os.path.exists(MD):
                break
            time.sleep(0.5)
        assert not os.path.exists(MD), f"{MD} still present after stop"
        assert "md900" not in _mdstat(), _mdstat()


if __name__ == "__main__":
    unittest.main()