"""Destructive LUKS lifecycle integration test (opt-in).

Runs the full encryption flow through greyadm's OWN ops via the privileged
helper: luks_format -> luks_open -> mkfs/mount/SHA-256 -> addkey ->
removekey -> changekey -> header backup -> audit-log secret check.

Requires an explicitly provided, pre-verified test disk:

    GREYADM_INTEGRATION_DISK=/dev/vdb pytest tests/integration_luks.py

Skipped when the variable is unset.  The disk is additionally checked by
greyadm.core.storage_safety (OS/boot disk, mounted, swap, MD/dm sources are
refused).  Run ONLY inside the designated VM; never against the host.

Notes (verified against cryptsetup 2.7.5 / Debian 13):
- keyslot verification is strict (a wrong passphrase is rejected without
  state change), but slot identity after luksAddKey does not follow the
  dump order naively, so the test discovers the (slot, passphrase) pairs
  empirically instead of assuming them.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core.execute import run_helper  # noqa: E402

DISK = os.environ.get("GREYADM_INTEGRATION_DISK", "")
MAPNAME = "yaitest-luks"
MAPPER = f"/dev/mapper/{MAPNAME}"
MNT = "/tmp/greyadm-luks-integration-mount"
HDR = "/tmp/greyadm-luks-integration-header.img"
WORK = "/tmp/greyadm-luks-integration-work"
PW_ALPHA = "T3st-LUKS-Alpha-9f2!"
PW_BETA = "T3st-LUKS-Beta-7c1?"
PW_GAMMA = "T3st-LUKS-Gamma-5d8$"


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


def _sh(argv):
    p = subprocess.run(argv, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def _sudo(*argv):
    return _sh(["sudo", "-n", *argv])


def _greyadm(op, args):
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": op, "args": args}]})
    res = run_helper(["--execute"], stdin=payload)
    assert res.get("ok"), f"op {op} failed: {res}"
    return res


def _greyadm_try(op, args):
    """Non-fatal variant: returns the helper result."""
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": op, "args": args}]})
    return run_helper(["--execute"], stdin=payload)


def _slots(dump: str):
    return [int(s) for s in re.findall(r"^\s+(\d+):\s+luks", dump, re.M)]


@unittest.skipUnless(DISK, "set GREYADM_INTEGRATION_DISK to run this test")
class LuksLifecycleIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global DISK
        from greyadm.core import storage_safety
        DISK = _stable(DISK)
        # refuse OS/boot disks, mounted, swap, MD/dm sources
        storage_safety.assert_destructive_safe(DISK, "luks integration test")
        if _sudo("blkid", DISK)[0] != 2:
            raise unittest.SkipTest(f"{DISK} carries filesystem signatures")
        if _sudo("lsblk", "-ln", "-o", "NAME", DISK)[1].strip().count("\n"):
            raise unittest.SkipTest(f"{DISK} has partitions")
        for d in (MNT, WORK):
            os.makedirs(d, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        _sudo("umount", MNT)
        _sudo("cryptsetup", "close", MAPNAME)
        _sudo("wipefs", "-a", DISK)
        _sudo("rm", "-f", HDR)  # root-owned (written by the helper)
        _sh(["rm", "-rf", WORK])

    def test_full_lifecycle(self):
        # 1. format via greyadm op
        _greyadm("luks_format", {"device": DISK, "passphrase": PW_ALPHA})
        self.assertIn("crypto_LUKS", _sudo("blkid", DISK)[1])
        rc, dump, _ = _sudo("cryptsetup", "luksDump", DISK)
        self.assertEqual(rc, 0)
        self.assertTrue(re.search(r"^Version:\s+2\b", dump, re.M),
                        f"luksDump does not show LUKS2: {dump[:120]!r}")

        # 2. open, mkfs, mount, SHA-256 across remount
        _greyadm("luks_open", {"device": DISK, "name": MAPNAME,
                             "passphrase": PW_ALPHA})
        self.assertTrue(os.path.exists(MAPPER))
        self.assertIn("crypt", _sh(["lsblk", "-o", "NAME,TYPE", MAPPER])[1])
        self.assertEqual(_sudo("mkfs.ext4", "-F", MAPPER)[0], 0)
        self.assertEqual(_sudo("mount", MAPPER, MNT)[0], 0)
        src = os.path.join(WORK, "payload.bin")
        self.assertEqual(_sh(["dd", "if=/dev/urandom", f"of={src}",
                              "bs=1M", "count=32", "status=none"])[0], 0)
        self.assertEqual(_sudo("cp", src, f"{MNT}/payload.bin")[0], 0)
        expect = hashlib.sha256(open(src, "rb").read()).hexdigest()
        self.assertEqual(_sudo("umount", MNT)[0], 0)
        self.assertEqual(_sudo("mount", MAPPER, MNT)[0], 0)
        got = _sudo("sha256sum", f"{MNT}/payload.bin")[1].split()[0]
        self.assertEqual(got, expect)
        self.assertEqual(_sudo("umount", MNT)[0], 0)

        # 3. close, addkey, ephemeral cleanup, open with new passphrase
        _greyadm("luks_close", {"name": MAPNAME})
        self.assertFalse(os.path.exists(MAPPER))
        _greyadm("luks_addkey", {"device": DISK, "passphrase": PW_ALPHA,
                               "new_passphrase": PW_BETA})
        rc, dump, _ = _sudo("cryptsetup", "luksDump", DISK)
        self.assertGreaterEqual(len(_slots(dump)), 2)
        kdir = "/run/greyadm-keys"
        if os.path.isdir(kdir):
            self.assertEqual(os.listdir(kdir), [],
                             "ephemeral key files must be wiped")
        _greyadm("luks_open", {"device": DISK, "name": MAPNAME,
                             "passphrase": PW_BETA})
        self.assertTrue(os.path.exists(MAPPER))
        _greyadm("luks_close", {"name": MAPNAME})

        # 4. removekey (empirical slot discovery; strict verification makes
        #    wrong candidates harmless)
        rc, dump, _ = _sudo("cryptsetup", "luksDump", DISK)
        removed = None
        for s in _slots(dump):
            for pw in (PW_ALPHA, PW_BETA):
                if _greyadm_try("luks_removekey",
                              {"device": DISK, "keyslot": s,
                               "passphrase": pw}).get("ok"):
                    removed = (s, pw)
                    break
            if removed:
                break
        self.assertIsNotNone(removed, "no keyslot accepted removekey")

        # 5. changekey on the remaining slot, then open with the new key
        rc, dump, _ = _sudo("cryptsetup", "luksDump", DISK)
        changed = None
        for s in _slots(dump):
            for pw in (PW_ALPHA, PW_BETA, PW_GAMMA):
                if _greyadm_try("luks_changekey",
                              {"device": DISK, "keyslot": s,
                               "passphrase": pw,
                               "new_passphrase": PW_GAMMA}).get("ok"):
                    changed = (s, pw)
                    break
            if changed:
                break
        self.assertIsNotNone(changed, "no keyslot accepted changekey")
        _greyadm("luks_open", {"device": DISK, "name": MAPNAME,
                             "passphrase": PW_GAMMA})
        self.assertTrue(os.path.exists(MAPPER))
        _greyadm("luks_close", {"name": MAPNAME})

        # 6. header backup
        _greyadm("luks_header_backup", {"device": DISK, "destination": HDR})
        self.assertTrue(os.path.exists(HDR))
        self.assertGreater(os.path.getsize(HDR), 0)

        # 7. no passphrase material in the audit log
        pat = "|".join(re.escape(p) for p in (PW_ALPHA, PW_BETA, PW_GAMMA))
        rc, out, _ = _sudo("grep", "-c", "-E", pat, "/var/log/greyadm.log")
        self.assertTrue(rc != 0 or out.strip() in ("0", ""),
                        "passphrases leaked into the audit log")


if __name__ == "__main__":
    unittest.main()
