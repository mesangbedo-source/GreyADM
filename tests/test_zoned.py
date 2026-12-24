"""Tests for zoned/SMR support: pure report parsing + op preparation.

No disks, no root, no kernel modules — fixture text and argv checks only.
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import ops as opsmod  # noqa: E402
from greyadm.core import zoned as zonedmod  # noqa: E402
from greyadm.core.util import ValidationError  # noqa: E402

# Real `blkzone report` lines (null_blk host-managed emulation, 64 MiB zones)
EMPTY_SEQ = ("  start: 0x000000000, len 0x020000, cap 0x020000, "
             "wptr 0x000000 reset:0 non-seq:0, zcond: 1(em) "
             "[type: 2(SEQ_WRITE_REQUIRED)]")
WRITTEN_SEQ = ("  start: 0x000020000, len 0x020000, cap 0x020000, "
               "wptr 0x00010000 reset:0 non-seq:0, zcond: 3(op) "
               "[type: 2(SEQ_WRITE_REQUIRED)]")
FULL_SEQ = ("  start: 0x000040000, len 0x020000, cap 0x020000, "
            "wptr 0x00020000 reset:0 non-seq:0, zcond: 18(fu) "
            "[type: 2(SEQ_WRITE_REQUIRED)]")
CONV = ("  start: 0x004000000, len 0x00020000, cap 0x00020000, "
        "wptr 0x000000 reset:0 non-seq:0, zcond: 1(em) "
        "[type: 1(CONVENTIONAL)]")
REPORT = "\n".join(["blkzone report /dev/nullb0:", EMPTY_SEQ, WRITTEN_SEQ,
                    FULL_SEQ, CONV])


class ParseTests(unittest.TestCase):
    def test_parse_rows(self):
        zones = zonedmod.parse_report(REPORT)
        self.assertEqual(len(zones), 4)
        z0 = zones[0]
        self.assertEqual(z0["start"], 0)
        self.assertEqual(z0["len"], 0x20000)
        self.assertEqual(z0["cap"], 0x20000)
        self.assertEqual(z0["wptr"], 0)
        self.assertFalse(z0["reset"])
        self.assertFalse(z0["non_seq"])
        self.assertEqual(z0["zcond"], 1)
        self.assertEqual(z0["zcond_name"], "em")
        self.assertEqual(z0["type_name"], "SEQ_WRITE_REQUIRED")

    def test_written_zone(self):
        zones = zonedmod.parse_report(REPORT)
        self.assertEqual(zones[1]["wptr"], 0x10000)
        self.assertEqual(zones[1]["zcond_name"], "op")
        self.assertEqual(zones[1]["start"], 0x20000)

    def test_parse_skips_header_and_garbage(self):
        zones = zonedmod.parse_report("blkzone report /dev/x:\n\nERROR: nope\n")
        self.assertEqual(zones, [])

    def test_parse_empty(self):
        self.assertEqual(zonedmod.parse_report(""), [])
        self.assertEqual(zonedmod.parse_report(None), [])


class SummarizeTests(unittest.TestCase):
    def test_counts(self):
        s = zonedmod.summarize(zonedmod.parse_report(REPORT))
        self.assertEqual(s["zones"], 4)
        self.assertEqual(s["conventional"], 1)
        self.assertEqual(s["sequential"], 3)
        self.assertEqual(s["by_condition"], {"em": 2, "op": 1, "fu": 1})
        self.assertEqual(s["capacity_sectors"], 4 * 0x20000)

    def test_sectors_to_bytes(self):
        self.assertEqual(zonedmod.sectors_to_bytes(2), 1024)


class ZonedOpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_report_argv(self):
        p = opsmod.prepare("zoned_report", {"device": "/dev/nullb0"})
        self.assertEqual(list(p.actions[0].argv),
                         ["blkzone", "report", "/dev/nullb0"])
        self.assertFalse(p.irreversible)

    def test_reset_argv_with_offset(self):
        p = opsmod.prepare("zoned_reset", {"device": "/dev/nullb0",
                                           "start": 131072,
                                           "length": 131072})
        self.assertEqual(list(p.actions[0].argv),
                         ["blkzone", "reset", "--offset", "131072",
                          "--length", "131072", "/dev/nullb0"])
        self.assertTrue(p.irreversible)

    def test_reset_zero_start_has_no_offset_flag(self):
        p = opsmod.prepare("zoned_reset", {"device": "/dev/nullb0",
                                           "start": 0, "length": 512})
        self.assertEqual(list(p.actions[0].argv),
                         ["blkzone", "reset", "--length", "512", "/dev/nullb0"])

    def test_reset_length_required(self):
        with self.assertRaises(ValidationError):
            opsmod.prepare("zoned_reset", {"device": "/dev/nullb0"})

    def test_reset_negative_start_rejected(self):
        with self.assertRaises(ValidationError):
            opsmod.prepare("zoned_reset", {"device": "/dev/nullb0",
                                           "start": -1, "length": 512})

    def test_reset_os_disk_guarded(self):
        with self.assertRaises(ValidationError):
            opsmod.prepare("zoned_reset", {"device": "/dev/vda",
                                           "length": 512})


if __name__ == "__main__":
    unittest.main()
