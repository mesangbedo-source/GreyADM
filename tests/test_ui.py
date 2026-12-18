"""UI regression tests for the blue YaST-style interface.

Covers:
- menu() signature: 4th positional parameter must be colors_ok, not start
  (the old signature made every positional caller start at index 1).
- Control centre category order is preserved (Storage..Virtualisation).
- Two-frame geometry helper.
"""
from __future__ import annotations

import inspect
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from stadmin.modules import base, categories, load_all  # noqa: E402
from stadmin.ui import control_centre  # noqa: E402


class MenuSignatureTest(unittest.TestCase):
    def test_menu_fourth_param_is_colors_ok(self):
        params = list(inspect.signature(base.menu).parameters)
        self.assertEqual(params[:4], ["stdscr", "title", "items", "colors_ok"])

    def test_search_menu_fourth_param_is_colors_ok(self):
        params = list(inspect.signature(base.search_menu).parameters)
        self.assertEqual(params[:4], ["stdscr", "title", "items", "colors_ok"])

    def test_list_view_signature(self):
        params = list(inspect.signature(base.list_view).parameters)
        self.assertEqual(params[:5],
                         ["stdscr", "title", "columns", "rows", "colors_ok"])


class CategoriesTest(unittest.TestCase):
    def test_all_categories_preserved_in_order(self):
        load_all()
        self.assertEqual(categories(),
                         ["Storage", "Software", "System", "Network", "Security",
                          "Hardware", "Virtualisation", "Artificial Intelligence"])


class PaneLayoutTest(unittest.TestCase):
    def test_body_height_is_screen_minus_two(self):
        bh, lw = control_centre.pane_layout(120, 35)
        self.assertEqual(bh, 33)
        self.assertEqual(lw, 30)  # min(30, max(18, 40))

    def test_narrow_screen(self):
        bh, lw = control_centre.pane_layout(60, 12)
        self.assertEqual(bh, 10)
        self.assertEqual(lw, 20)  # max(18, 20)

    def test_minimum_body_height(self):
        bh, _ = control_centre.pane_layout(60, 3)
        self.assertGreaterEqual(bh, 4)


if __name__ == "__main__":
    unittest.main()