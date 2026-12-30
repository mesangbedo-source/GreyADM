"""Unit tests for greyadm.core.btrfs_snapshot (pure parsing/resolution).

Deterministic fixture text only; no btrfs, no root, no disk.
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import btrfs_snapshot as bs  # noqa: E402

SAMPLE = """\
ID 256 gen 607 top level 5 path @
ID 257 gen 607 top level 5 path @home
ID 258 gen 610 cgen 609 top level 256 path @/.snapshots/1/snapshot
ID 259 gen 620 top level 5 path timeshift
ID 260 gen 640 top level 259 path timeshift/snapshots/2024-01-01_00-00-00
ID 261 gen 650 top level 256 path var/lib/machinedir
"""


class ParseTests(unittest.TestCase):
    def test_parse_rows(self):
        rows = bs.parse_subvolume_list(SAMPLE)
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0], {"id": 256, "gen": 607, "cgen": None,
                                   "top_level": 5, "path": "@"})
        # cgen present on the snapshot row
        self.assertEqual(rows[2]["cgen"], 609)
        self.assertEqual(rows[2]["path"], "@/.snapshots/1/snapshot")

    def test_parse_skips_headers_and_errors(self):
        text = "ERROR: something\n\nID 5 gen 1 top level 5 path x\n"
        rows = bs.parse_subvolume_list(text)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], 5)

    def test_parse_empty(self):
        self.assertEqual(bs.parse_subvolume_list(""), [])
        self.assertEqual(bs.parse_subvolume_list(None), [])


class TimeshiftTests(unittest.TestCase):
    def test_detect_timeshift_tree(self):
        rows = bs.parse_subvolume_list(SAMPLE)
        ts = [r for r in rows if bs.is_timeshift(r)]
        paths = sorted(r["path"] for r in ts)
        self.assertEqual(paths, ["timeshift", "timeshift/snapshots/2024-01-01_00-00-00"])

    def test_nested_timeshift_under_root(self):
        self.assertTrue(bs.is_timeshift({"path": "@/timeshift/snapshots/1"}))

    def test_non_timeshift(self):
        self.assertFalse(bs.is_timeshift({"path": "@home"}))
        self.assertFalse(bs.is_timeshift({"path": "timeshifted"}))  # not a component
        self.assertFalse(bs.is_timeshift({"path": ""}))


class SnapshotHeuristicTests(unittest.TestCase):
    def test_snapshot_detection(self):
        rows = bs.parse_subvolume_list(SAMPLE)
        snap_paths = sorted(r["path"] for r in rows if bs.is_snapshot(r))
        self.assertIn("@/.snapshots/1/snapshot", snap_paths)
        self.assertIn("timeshift", snap_paths)
        self.assertIn("timeshift/snapshots/2024-01-01_00-00-00", snap_paths)
        # plain subvolumes are not snapshots
        self.assertNotIn("@", snap_paths)
        self.assertNotIn("@home", snap_paths)


class ResolveTests(unittest.TestCase):
    def setUp(self):
        self.rows = bs.parse_subvolume_list(SAMPLE)

    def test_resolve_home(self):
        sv = bs.resolve_subvolume(self.rows, "@home/alice/Documents")
        self.assertIsNotNone(sv)
        self.assertEqual(sv["path"], "@home")

    def test_resolve_root_subvol(self):
        sv = bs.resolve_subvolume(self.rows, "@/usr/bin")
        self.assertEqual(sv["path"], "@")

    def test_resolve_deepest_wins(self):
        # @/.snapshots/1/snapshot is deeper than @; a path under it resolves
        # to the deepest matching subvolume.
        sv = bs.resolve_subvolume(self.rows, "@/.snapshots/1/snapshot/etc/passwd")
        self.assertEqual(sv["path"], "@/.snapshots/1/snapshot")

    def test_resolve_no_match(self):
        self.assertIsNone(bs.resolve_subvolume(self.rows, "other/x"))
        self.assertIsNone(bs.resolve_subvolume(self.rows, ""))


class SummarizeTests(unittest.TestCase):
    def test_counts(self):
        rows = bs.parse_subvolume_list(SAMPLE)
        s = bs.summarize(rows)
        self.assertEqual(s["total"], 6)
        self.assertEqual(s["timeshift"], 2)
        # snapshots: .snapshots/1/snapshot + timeshift + timeshift/snapshots/...
        self.assertEqual(s["snapshots"], 3)


if __name__ == "__main__":
    unittest.main()
