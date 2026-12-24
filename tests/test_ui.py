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

from greyadm.modules import base, categories, load_all  # noqa: E402
from greyadm.ui import control_centre  # noqa: E402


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


class RunOperationOutputTest(unittest.TestCase):
    """QA-D1/QA-D4: run_operation must surface helper stdout in the result
    box (read-only ops carry their data there) and show op warnings before
    confirming."""

    def _run(self, op, prepared, helper_result, events):
        from unittest import mock

        class Ctx:
            def invalidate(self):
                events.append("invalidate")

        def fake_message_box(scr, title, lines, colors_ok=True):
            events.append(("box", title, list(lines)))

        def fake_confirm(scr, question, colors_ok=True):
            events.append(("confirm", question))
            return True

        with mock.patch.object(base, "prepare_local",
                               lambda o, a: {"ok": True, "prepared": prepared}), \
                mock.patch.object(base, "run_helper",
                                  lambda argv, stdin=None, timeout=120: helper_result), \
                mock.patch.object(base, "message_box", fake_message_box), \
                mock.patch.object(base, "confirm", fake_confirm):
            return base.run_operation(None, Ctx(), op, {}, True)

    def test_stdout_shown_in_result_box(self):
        events = []
        ok = self._run(
            "btrfs_device_stats",
            {"preview": "p", "description": "d", "irreversible": False,
             "warnings": []},
            {"ok": True, "results": [
                {"op": "btrfs_device_stats", "ok": True, "error": "",
                 "verify": "",
                 "stdout": "[/dev/vda2].write_io_errs 0\n"
                           "[/dev/vda2].read_io_errs 0"}]},
            events)
        self.assertTrue(ok)
        box = next(e for e in events
                   if isinstance(e, tuple) and e[0] == "box")
        title, lines = box[1], box[2]
        self.assertEqual(title, "btrfs_device_stats result")
        self.assertIn("OK: operation completed.", lines)
        self.assertTrue(any("write_io_errs" in l for l in lines),
                        "helper stdout must reach the result box (QA-D1)")
        self.assertTrue(any("read_io_errs" in l for l in lines))

    def test_warnings_shown_before_confirm(self):
        events = []
        self._run(
            "mdadm_replace",
            {"preview": "p", "description": "Replace member",
             "irreversible": False,
             "warnings": ["Removes a member from the array"]},
            {"ok": True, "results": [
                {"op": "mdadm_replace", "ok": True, "error": "",
                 "verify": ""}]},
            events)
        warn_at = next(i for i, e in enumerate(events)
                       if isinstance(e, tuple) and e[1] == "Warning")
        conf_at = next(i for i, e in enumerate(events)
                       if isinstance(e, tuple) and e[0] == "confirm")
        self.assertLess(warn_at, conf_at,
                        "warnings must be shown before confirmation (QA-D4)")


if __name__ == "__main__":
    unittest.main()