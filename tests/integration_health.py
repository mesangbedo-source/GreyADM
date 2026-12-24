"""Disk-health integration test (opt-in, guest-local).

    GREYADM_INTEGRATION_HEALTH=1 pytest tests/integration_health.py

Two halves, both virtual (no real storage touched):
1. SMART via scsi_debug emulation — smart_info/smart_health ops must
   return the emulated device's data; self-test result must be
   consistent with smartctl invoked directly (the op never fabricates).
2. badblocks via a file-backed loop device — read-only scan and the
   destructive write test through the greyadm ops.

Requires sudo -n.  Skipped when the environment variable is unset.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core.execute import run_helper  # noqa: E402


def _sudo(*argv):
    p = subprocess.run(["sudo", "-n", *argv], capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def _greyadm(op, args):
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": op, "args": args}]})
    return run_helper(["--execute"], stdin=payload)


def _find_scsi_debug():
    """Locate the scsi_debug-emulated disk by model — never by name."""
    rc, out, _ = _sudo("lsblk", "-b", "-dn", "-o", "NAME,MODEL,VENDOR")
    if rc != 0:
        return None
    for line in out.splitlines():  # lsblk -dn prints no header
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[1].strip() == "scsi_debug":
            return "/dev/" + parts[0]
    return None


@unittest.skipUnless(os.environ.get("GREYADM_INTEGRATION_HEALTH"),
                     "set GREYADM_INTEGRATION_HEALTH=1 to run this test")
class HealthIntegration(unittest.TestCase):
    # ---- SMART via scsi_debug -------------------------------------------
    def test_smart_via_scsi_debug(self):
        if _find_scsi_debug():
            self.skipTest("a scsi_debug device already exists — "
                          "refusing to touch pre-existing devices")
        rc, _, err = _sudo("modprobe", "scsi_debug")
        if rc != 0:
            self.skipTest(f"cannot load scsi_debug: {err}")
        try:
            dev = None
            for _ in range(50):
                dev = _find_scsi_debug()
                if dev:
                    break
                time.sleep(0.2)
            self.assertIsNotNone(dev, "scsi_debug device did not appear")

            res = _greyadm("smart_info", {"device": dev})
            self.assertTrue(res.get("ok"), res)
            out = (res["results"][0].get("stdout") or "")
            self.assertIn("scsi_debug", out)

            res = _greyadm("smart_health", {"device": dev})
            self.assertTrue(res.get("ok"), res)
            out = (res["results"][0].get("stdout") or "")
            self.assertIn("SMART Health Status", out)

            # self-test: the op must agree with smartctl run directly
            res = _greyadm("smart_selftest", {"device": dev,
                                            "action": "short"})
            rc_direct, _, _ = _sudo("smartctl", "-t", "short", dev)
            self.assertEqual(bool(res.get("ok")), rc_direct == 0,
                             "op result disagrees with direct smartctl")
        finally:
            _sudo("rmmod", "scsi_debug")

    # ---- badblocks via file-backed loop ----------------------------------
    def test_badblocks_via_loop(self):
        img = "/tmp/greyadm-health-integration.img"
        loop = None
        try:
            rc, _, err = _sudo("dd", "if=/dev/zero", f"of={img}",
                               "bs=1M", "count=64", "status=none")
            self.assertEqual(rc, 0, err)
            rc, out, err = _sudo("losetup", "-f")
            self.assertEqual(rc, 0, err)
            loop = out.strip()
            self.assertTrue(loop.startswith("/dev/loop"))
            rc, _, err = _sudo("losetup", loop, img)
            self.assertEqual(rc, 0, err)

            res = _greyadm("badblocks_scan", {"device": loop})
            self.assertTrue(res.get("ok"), res)

            res = _greyadm("badblocks_write_test", {"device": loop})
            self.assertTrue(res.get("ok"), res)
        finally:
            if loop:
                _sudo("losetup", "-d", loop)
            _sudo("rm", "-f", img)


if __name__ == "__main__":
    unittest.main()
