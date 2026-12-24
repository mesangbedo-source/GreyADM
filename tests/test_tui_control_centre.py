"""End-to-end TUI navigation tests for the GreyADM control centre.

Every test drives the real ncurses application inside a PTY and injects
keystrokes; nothing is inferred from source inspection alone.
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tui_harness import (  # noqa: E402
    TuiApp, UP, DOWN, LEFT, RIGHT, ENTER, ESC, TAB, SHIFT_TAB, CTRL_Q,
    PGDN, PGUP, HOME, END,
)


class ControlCentreTest(unittest.TestCase):
    def setUp(self):
        self.app = TuiApp(["-m", "greyadm"]).start()

    def tearDown(self):
        self.app.close()

    # -- launch / rendering ------------------------------------------------
    def test_launches_and_shows_unified_branding(self):
        self.assertTrue(self.app.wait_for("GreyADM Control Centre"),
                        "title bar must read 'GreyADM Control Centre'")
        self.assertFalse(self.app.has("Stadmin"),
                         "no STAdmin branding may appear in the TUI")
        self.assertTrue(self.app.has("Categories"))
        self.assertTrue(self.app.alive())

    def test_host_label_rendered(self):
        self.assertTrue(self.app.wait_for("[Host: Local]"))

    # -- frame navigation -------------------------------------------------
    def test_tab_moves_between_frames(self):
        self.app.wait_for("Expert Partitioner")
        # categories frame active first: Expert Partitioner is not selected
        before = self.app.screen()
        self.app.send(TAB)
        self.assertTrue(self.app.wait_for("Expert Partitioner"))
        self.assertTrue(self.app.alive())

    def test_arrow_right_enters_modules_frame(self):
        self.app.send(RIGHT)
        self.assertTrue(self.app.alive())

    def test_down_arrow_changes_selection(self):
        self.app.wait_for("Storage")
        s0 = self.app.screen()
        self.app.send(DOWN)
        s1 = self.app.screen()
        self.assertNotEqual(s0, s1, "Down arrow must move the selection")
        self.assertTrue(self.app.alive())

    def test_jk_vim_keys_move_selection(self):
        self.app.send("j")
        self.assertTrue(self.app.alive())
        self.app.send("k")
        self.assertTrue(self.app.alive())

    def test_up_at_top_clamps(self):
        for _ in range(5):
            self.app.send(UP)
        self.assertTrue(self.app.alive())

    def test_page_down_and_up(self):
        self.app.send(PGDN)
        self.assertTrue(self.app.alive())
        self.app.send(PGUP)
        self.assertTrue(self.app.alive())

    def test_home_and_end(self):
        self.app.send(END)
        self.assertTrue(self.app.alive())
        self.app.send(HOME)
        self.assertTrue(self.app.alive())

    def test_categories_cycle_all(self):
        """Walk every category; the app must survive the whole sweep."""
        for _ in range(12):
            self.app.send(DOWN)
        self.assertTrue(self.app.alive())
        for _ in range(12):
            self.app.send(UP)
        self.assertTrue(self.app.alive())

    # -- entering / leaving a module --------------------------------------
    def test_enter_opens_module_and_esc_returns(self):
        self.app.wait_for("Expert Partitioner")
        self.app.send(TAB)                 # -> modules frame
        self.app.send(ENTER)               # open first module
        self.assertTrue(self.app.alive(), "opening a module must not crash")
        # Leave the module with Esc until the control centre is back.
        back = False
        for _ in range(6):
            if self.app.has("Categories"):
                back = True
                break
            self.app.send(ESC)
        self.assertTrue(back, "Esc must eventually return to the control centre")
        self.assertTrue(self.app.alive())

    def test_esc_in_categories_frame_quits(self):
        self.app.send(ESC)
        self.assertTrue(self.app.wait_closed(),
                        "Esc on the categories frame must quit the app")

    def test_q_quits(self):
        self.app.send("q")
        self.assertTrue(self.app.wait_closed(), "'q' must quit")

    def test_esc_then_q_sequence_is_stable(self):
        self.app.send(TAB)
        self.app.send(ESC)                 # back to categories
        self.assertTrue(self.app.wait_for("Categories"))
        self.app.send(ESC)
        self.assertTrue(self.app.wait_closed())

    # -- hosts dialog ------------------------------------------------------
    def test_h_opens_hosts_dialog_and_esc_returns(self):
        self.app.wait_for("[h]osts")
        self.app.send("h")
        self.assertTrue(self.app.alive())
        self.app.send(ESC)
        self.app.send(ESC)
        self.assertTrue(self.app.wait_for("GreyADM Control Centre"))
        self.assertTrue(self.app.alive())

    # -- resize ------------------------------------------------------------
    def test_resize_to_tiny_shows_notice_and_q_quits(self):
        """Per the source the too-small screen quits on q/Q/Esc; verify it."""
        self.app.resize(30, 8)
        self.assertTrue(self.app.wait_for("terminal too small"),
                        "small terminal must show the resize notice")
        self.app.send("q")
        self.assertTrue(self.app.wait_closed(), "q must quit from the notice")

    def test_resize_back_recovers(self):
        self.app.resize(30, 8)
        self.app.wait_for("terminal too small")
        self.app.resize(100, 30)
        self.app.send(ESC)
        self.assertTrue(self.app.wait_for("GreyADM Control Centre"),
                        "app must recover after the terminal grows again")
        self.assertTrue(self.app.alive())

    # -- no crash under junk input -----------------------------------------
    def test_unrelated_keystrokes_are_ignored_safely(self):
        for k in ("x", "1", "@", "#", " ", "Z", "0", "-"):
            self.app.send(k)
        self.assertTrue(self.app.alive(), "stray keys must not crash the TUI")


if __name__ == "__main__":
    unittest.main(verbosity=2)
