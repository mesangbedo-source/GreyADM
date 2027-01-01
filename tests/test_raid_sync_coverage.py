"""Synthetic coverage for MD RAID sync-state rendering (PR-0015 §7.2).

Permanent, non-destructive: exercises _sync_text() and the RAID table
row construction with synthetic probe records. No real storage
operations. Complements the live-host stage-1 test, which is
environment-gated (requires mdadm + an md device).
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.modules.partitioner import _sync_text  # noqa: E402


class SyncTextTests(unittest.TestCase):
    def test_resync_with_percent(self):
        self.assertEqual(_sync_text({"action": "resync", "percent": 42.5}),
                         "resync 42.5%")

    def test_check_without_percent(self):
        self.assertEqual(_sync_text({"action": "check", "percent": None}),
                         "check")

    def test_idle_record(self):
        self.assertEqual(_sync_text({"action": "idle"}), "idle")

    def test_empty_and_missing(self):
        self.assertEqual(_sync_text(None), "")
        self.assertEqual(_sync_text({}), "")

    def test_zero_percent_renders(self):
        self.assertEqual(_sync_text({"action": "resync", "percent": 0}),
                         "resync 0%")

    def test_table_columns_include_sync(self):
        # The RAID inventory table must carry a sync column whenever the
        # table is rendered (list_view header contract).
        src = open(os.path.join(os.path.dirname(__file__), "..", "src",
                                "greyadm", "modules", "partitioner.py"),
                   encoding="utf-8").read()
        self.assertIn('("sync", 20)', src)


if __name__ == "__main__":
    unittest.main()