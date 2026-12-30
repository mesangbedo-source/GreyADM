"""UB-004 regression: module registration order must be canonical
regardless of which modules were imported before load_all()."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


class ModuleOrderTest(unittest.TestCase):
    def test_preimported_modules_do_not_reorder(self):
        # import a System-category module BEFORE load_all (the exact
        # pattern that triggered UB-004 via test_mx_adoption)
        from greyadm.modules import rescuescan  # noqa: F401
        from greyadm.modules import load_all, MODULES
        load_all()
        titles = [m["title"] for m in MODULES if m["category"] == "System"]
        self.assertEqual(
            titles,
            ["Services", "Bootloader", "System", "Quick System Info",
             "Rescue Scan"])

    def test_load_all_idempotent_order(self):
        from greyadm.modules import load_all, MODULES
        load_all()
        first = [m["key"] for m in MODULES]
        load_all()
        self.assertEqual([m["key"] for m in MODULES], first)

    def test_bootloader_index_matches_fresh_process_view(self):
        from greyadm.modules import load_all, MODULES
        load_all()
        sys_mods = [m["title"] for m in MODULES
                    if m["category"] == "System"]
        self.assertEqual(sys_mods.index("Bootloader"), 1)


if __name__ == "__main__":
    unittest.main()
