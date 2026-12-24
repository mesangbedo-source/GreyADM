"""Zoned/SMR integration test on a guest-local null_blk emulation (opt-in).

Creates a host-managed zoned RAM disk (null_blk, virtual only — no real
storage is touched), then exercises greyadm's zoned probe + ops against it:

    GREYADM_INTEGRATION_ZONED=1 pytest tests/integration_zoned.py

Requires root (sudo -n) and the null_blk module.  Skipped when the
environment variable is unset.  Runs ONLY inside the designated VM; the
emulated device is removed (rmmod) in teardown.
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

DEV = "/dev/nullb0"
ZONE_SECTORS = 131072  # 64 MiB / 512B


def _sudo(*argv):
    p = subprocess.run(["sudo", "-n", *argv], capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def _greyadm(op, args):
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": op, "args": args}]})
    res = run_helper(["--execute"], stdin=payload)
    assert res.get("ok"), f"op {op} failed: {res}"
    return res


@unittest.skipUnless(os.environ.get("GREYADM_INTEGRATION_ZONED"),
                     "set GREYADM_INTEGRATION_ZONED=1 to run this test")
class ZonedEmulationIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.path.exists(DEV):
            raise unittest.SkipTest(
                f"{DEV} already exists — refusing to touch a pre-existing device")
        rc, _, err = _sudo("modprobe", "null_blk", "nr_devices=1", "gb=1",
                           "zoned=1", "zone_size=64")
        if rc != 0:
            raise unittest.SkipTest(f"cannot load null_blk: {err}")
        for _ in range(50):
            if os.path.exists(DEV):
                break
            time.sleep(0.2)
        if not os.path.exists(DEV):
            _sudo("rmmod", "null_blk")
            raise unittest.SkipTest(f"{DEV} did not appear")

    @classmethod
    def tearDownClass(cls):
        _sudo("rmmod", "null_blk")

    def test_probe_sees_emulated_device(self):
        from greyadm.probes import zoned
        snap = zoned.collect()
        self.assertTrue(snap["available"])
        devs = {d["device"]: d["mode"] for d in snap["zoned"]}
        self.assertIn(DEV, devs)
        self.assertEqual(devs[DEV], "host-managed")

    def test_report_write_reset_cycle(self):
        from greyadm.core import zoned as zonedmod
        # 1. report via the read-only op: 16 zones (1 GiB / 64 MiB)
        _greyadm("zoned_report", {"device": DEV})  # op must succeed
        rc, out, _ = _sudo("blkzone", "report", DEV)
        self.assertEqual(rc, 0)
        zones = zonedmod.parse_report(out)
        self.assertEqual(len(zones), 16)
        self.assertEqual(zones[0]["zcond_name"], "em")
        self.assertEqual(zones[0]["wptr"], 0)

        # 2. sequential write of 32 MiB into zone 0 (virtual RAM disk)
        rc, _, err = _sudo("dd", "if=/dev/urandom", f"of={DEV}", "bs=1M",
                           "count=32", "status=none")
        self.assertEqual(rc, 0, err)
        rc, out, _ = _sudo("blkzone", "report", DEV)
        zones = zonedmod.parse_report(out)
        self.assertEqual(zones[0]["wptr"], 32 * 1024 * 1024 // 512)
        self.assertNotEqual(zones[0]["zcond_name"], "em")

        # 3. reset zone 0 via the greyadm op -> back to empty
        _greyadm("zoned_reset", {"device": DEV, "start": 0,
                               "length": ZONE_SECTORS})
        rc, out, _ = _sudo("blkzone", "report", DEV)
        zones = zonedmod.parse_report(out)
        self.assertEqual(zones[0]["wptr"], 0)
        self.assertEqual(zones[0]["zcond_name"], "em")


if __name__ == "__main__":
    unittest.main()
