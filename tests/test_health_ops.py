"""Prepare-only tests for the disk-health ops (SMART / badblocks).

No devices, no root — argv and guard checks only.
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import ops as opsmod  # noqa: E402
from greyadm.core.util import ValidationError  # noqa: E402


def _prep(op, args):
    return opsmod.prepare(op, args)


def _argv(p):
    return list(p.actions[0].argv)


class SmartOpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_info(self):
        p = _prep("smart_info", {"device": "/dev/disk/by-id/ata-YAISTEST1"})
        self.assertEqual(_argv(p), ["smartctl", "-i", "/dev/disk/by-id/ata-YAISTEST1"])
        self.assertFalse(p.irreversible)

    def test_health(self):
        p = _prep("smart_health", {"device": "/dev/disk/by-id/ata-YAISTEST1"})
        self.assertEqual(_argv(p), ["smartctl", "-H", "/dev/disk/by-id/ata-YAISTEST1"])

    def test_selftest_types(self):
        for t in ("short", "long", "conveyance"):
            p = _prep("smart_selftest", {"device": "/dev/disk/by-id/ata-YAISTEST1", "action": t})
            self.assertEqual(_argv(p), ["smartctl", "-t", t, "/dev/disk/by-id/ata-YAISTEST1"])

    def test_selftest_abort(self):
        p = _prep("smart_selftest", {"device": "/dev/disk/by-id/ata-YAISTEST1", "action": "abort"})
        self.assertEqual(_argv(p), ["smartctl", "-X", "/dev/disk/by-id/ata-YAISTEST1"])

    def test_selftest_bad_action(self):
        with self.assertRaises(ValidationError):
            _prep("smart_selftest", {"device": "/dev/disk/by-id/ata-YAISTEST1", "action": "bogus"})


class BadblocksOpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_scan_argv(self):
        p = _prep("badblocks_scan", {"device": "/dev/disk/by-id/ata-YAISTEST1"})
        self.assertEqual(_argv(p), ["badblocks", "-v", "/dev/disk/by-id/ata-YAISTEST1"])
        self.assertFalse(p.irreversible)

    def test_write_test_argv_and_flag(self):
        p = _prep("badblocks_write_test", {"device": "/dev/disk/by-id/ata-YAISTEST1"})
        self.assertEqual(_argv(p), ["badblocks", "-w", "-v", "/dev/disk/by-id/ata-YAISTEST1"])
        self.assertTrue(p.irreversible)

    def test_os_disk_guarded(self):
        for op in ("badblocks_scan", "badblocks_write_test"):
            with self.assertRaises(ValidationError):
                _prep(op, {"device": "/dev/vda"})

    def test_mounted_guarded(self):
        # /dev/vda2 carries the root subvolume on this VM
        with self.assertRaises(ValidationError):
            _prep("badblocks_write_test", {"device": "/dev/vda2"})


if __name__ == "__main__":
    unittest.main()
