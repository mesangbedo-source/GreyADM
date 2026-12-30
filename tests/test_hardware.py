"""Hardware module menu regression tests (0.2.7: nvtop/htop/iotop)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.modules import categories, get, load_all  # noqa: E402
from greyadm.modules.hardware import MENU_ITEMS  # noqa: E402


class HardwareMenuTest(unittest.TestCase):
    def test_menu_entries_in_order(self):
        labels = [label for label, _ in MENU_ITEMS]
        self.assertEqual(labels, [
            "Hardware Information", "GPU Information", "GPU Monitor",
            "CPU and Memory Monitor", "Disk I/O Monitor", "Disks", "Back",
        ])

    def test_monitor_descriptions(self):
        d = dict(MENU_ITEMS)
        self.assertEqual(d["GPU Monitor"], "nvtop")
        self.assertEqual(d["CPU and Memory Monitor"], "htop")
        self.assertEqual(d["Disk I/O Monitor"], "iotop")

    def test_back_is_last(self):
        self.assertEqual(MENU_ITEMS[-1][0], "Back")

    def test_hardware_registered(self):
        load_all()
        mod = get("hardware")
        self.assertIsNotNone(mod)
        self.assertEqual(mod["category"], "Hardware")
        self.assertIn("Hardware", categories())


if __name__ == "__main__":
    unittest.main()