"""Btrfs replication/recovery integration test (opt-in, guest-local).

Exercises greyadm's own ops via the privileged helper on two pre-verified
test disks:

    GREYADM_INTEGRATION_DISK=/dev/vdb GREYADM_INTEGRATION_DISK2=/dev/vdh \
        pytest tests/integration_btrfs_replication.py

Covers: full send -> receive (sha256 verified), incremental send/receive
(read-only parent requirement), and btrfs_restore recovery.  Both disks
are wiped clean in teardown.  Requires sudo -n; skipped when the env
vars are unset.  Run ONLY inside the designated VM.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core.execute import run_helper  # noqa: E402

SRC = os.environ.get("GREYADM_INTEGRATION_DISK", "")
DST = os.environ.get("GREYADM_INTEGRATION_DISK2", "")
MNT_SRC = "/tmp/greyadm-btr-int-src"
MNT_DST = "/tmp/greyadm-btr-int-dst"
RESTORE = "/tmp/greyadm-btr-int-restore"
STREAM = "/tmp/greyadm-btr-int-send.img"
STREAM2 = "/tmp/greyadm-btr-int-send2.img"
PAYLOAD = "/tmp/greyadm-btr-int-payload.bin"


def _stable(dev: str) -> str:
    """Resolve a kernel letter to its udev by-id stable reference.

    Hard rule: disk manipulation targets stable disk IDs, never kernel
    letters.  Skips the test when the target has no by-id link.
    """
    if not dev or dev.startswith("/dev/disk/by-"):
        return dev
    from greyadm.core import storage_ids
    real = os.path.realpath(dev)
    links = storage_ids.link_map()
    if real in links:
        return storage_ids.byid_link_path(links[real])
    raise unittest.SkipTest(
        f"{dev}: no by-id stable link — hard rule requires stable IDs")


def _sudo(*argv):
    p = subprocess.run(["sudo", "-n", *argv], capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def _greyadm(op, args):
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": op, "args": args}]})
    res = run_helper(["--execute"], stdin=payload)
    assert res.get("ok"), f"op {op} failed: {res}"
    return res


@unittest.skipUnless(SRC and DST,
                     "set GREYADM_INTEGRATION_DISK and _DISK2 to run")
class BtrfsReplicationIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global SRC, DST
        from greyadm.core import storage_safety
        SRC, DST = _stable(SRC), _stable(DST)
        for dev in (SRC, DST):
            storage_safety.assert_destructive_safe(dev, "btrfs replication test")
            rc, out, _ = _sudo("blkid", dev)
            if rc != 2:
                raise unittest.SkipTest(f"{dev} carries signatures")
        # Distinct-device proof (phase-4 fix, B): equal sizes do NOT imply
        # the same device — on Fedora the sdc/sdd pair are both 10737418240 B
        # and the old identical-size skip made this test unrunnable there.
        # Require distinct stable IDs (realpath + udev serial) instead;
        # FS-UUID distinctness is asserted in the test body once both
        # filesystems exist.
        if os.path.realpath(SRC) == os.path.realpath(DST):
            raise unittest.SkipTest(
                "source and destination resolve to the same device")

        def _serial(txt):
            for line in txt.splitlines():
                if line.startswith("ID_SERIAL_SHORT="):
                    return line.split("=", 1)[1]
            return ""

        s_ser = _serial(_sudo("udevadm", "info", "--query=property",
                              "--name=" + os.path.realpath(SRC))[1])
        d_ser = _serial(_sudo("udevadm", "info", "--query=property",
                              "--name=" + os.path.realpath(DST))[1])
        if not s_ser or not d_ser or s_ser == d_ser:
            raise unittest.SkipTest(
                "source and destination lack distinct udev serials "
                f"({s_ser!r} vs {d_ser!r})")
        for d in (MNT_SRC, MNT_DST):
            os.makedirs(d, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        _sudo("umount", MNT_SRC)
        _sudo("umount", MNT_DST)
        _sudo("wipefs", "-a", SRC)
        _sudo("wipefs", "-a", DST)
        for p in (STREAM, STREAM2, PAYLOAD):
            _sudo("rm", "-f", p)
        _sudo("rm", "-rf", RESTORE)

    def test_full_incremental_and_restore(self):
        # 1. source filesystem + subvolume with payload
        self.assertEqual(_sudo("mkfs.btrfs", "-f", SRC)[0], 0)
        self.assertEqual(_sudo("mount", SRC, MNT_SRC)[0], 0)
        _greyadm("btrfs_subvolume_create", {"path": f"{MNT_SRC}/@data"})
        payload = os.urandom(1024 * 1024)
        with open(PAYLOAD, "wb") as f:
            f.write(payload)
        self.assertEqual(_sudo("cp", PAYLOAD,
                               f"{MNT_SRC}/@data/payload.bin")[0], 0)
        expect = hashlib.sha256(payload).hexdigest()
        _greyadm("btrfs_subvolume_snapshot",
               {"source": f"{MNT_SRC}/@data",
                "destination": f"{MNT_SRC}/@snap", "readonly": True})

        # 2. full send + receive
        _sudo("rm", "-f", STREAM)
        _greyadm("btrfs_send", {"subvolume": f"{MNT_SRC}/@snap",
                              "destination": STREAM})
        self.assertGreater(os.path.getsize(STREAM), 0)
        self.assertEqual(_sudo("mkfs.btrfs", "-f", DST)[0], 0)
        self.assertEqual(_sudo("mount", DST, MNT_DST)[0], 0)
        # Distinct FS UUIDs (phase-4 fix): the two filesystems are
        # independent — guards against device aliasing the stable-ID
        # check cannot see.
        u_src = _sudo("blkid", "-s", "UUID", "-o", "value", SRC)[1].strip()
        u_dst = _sudo("blkid", "-s", "UUID", "-o", "value", DST)[1].strip()
        self.assertTrue(u_src and u_dst and u_src != u_dst,
                        f"FS UUIDs not distinct: src={u_src} dst={u_dst}")
        _greyadm("btrfs_receive", {"source": STREAM, "destination": MNT_DST})
        got = _sudo("sha256sum", f"{MNT_DST}/@snap/payload.bin")[1].split()[0]
        self.assertEqual(got, expect)

        # 3. incremental send/receive (btrfs requires a read-only parent)
        self.assertEqual(_sudo("sh", "-c",
                               f"echo more >> {MNT_SRC}/@data/payload.bin")[0],
                         0)
        _greyadm("btrfs_subvolume_snapshot",
               {"source": f"{MNT_SRC}/@data",
                "destination": f"{MNT_SRC}/@snap2", "readonly": True})
        _sudo("rm", "-f", STREAM2)
        _greyadm("btrfs_send", {"subvolume": f"{MNT_SRC}/@snap2",
                              "destination": STREAM2,
                              "parent": f"{MNT_SRC}/@snap"})
        self.assertLess(os.path.getsize(STREAM2), os.path.getsize(STREAM))
        _greyadm("btrfs_receive", {"source": STREAM2, "destination": MNT_DST})
        _sudo("rm", "-f", STREAM2)
        expect2 = _sudo("sha256sum",
                        f"{MNT_SRC}/@data/payload.bin")[1].split()[0]
        got2 = _sudo("sha256sum",
                     f"{MNT_DST}/@snap2/payload.bin")[1].split()[0]
        self.assertEqual(got2, expect2)

        # 4. recovery: btrfs restore refuses mounted devices — umount first
        self.assertEqual(_sudo("umount", MNT_SRC)[0], 0)
        _greyadm("btrfs_restore", {"device": SRC, "destination": RESTORE})
        found = _sudo("find", RESTORE, "-name", "payload.bin")[1].split()
        self.assertTrue(found, "restored tree has no payload.bin")
        got3 = _sudo("sha256sum", found[0])[1].split()[0]
        self.assertEqual(got3, expect2)


if __name__ == "__main__":
    unittest.main()