"""VIS-06 regression: virtual-screen geometry must contain the xterm window.

The historical defect was a harness (not application) defect: Xvfb was fixed
at 1920x1200 while the xterm window grows with cols*charW + padding, so at
>= ~159 columns the right-most terminal columns fell outside the captured
root and screenshots showed clipped status text while the terminal buffer
was correct. xvfb_screen_size() must keep the window inside the screen for
every capture dimension.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from visual.harness import xvfb_screen_size  # noqa: E402

DIMS = [(80, 24), (100, 30), (120, 40), (159, 50), (160, 50), (161, 50),
        (200, 60)]


class CaptureGeometryTest(unittest.TestCase):
    def test_screen_contains_window_with_margin(self):
        for cols, rows in DIMS:
            for fs in (14, 20):
                sw, sh = xvfb_screen_size(cols, rows, fs)
                char_w = max(1, round(fs * 6 / 7))
                char_h = max(1, round(fs * 12 / 7))
                with self.subTest(cols=cols, rows=rows, fs=fs):
                    self.assertGreaterEqual(sw, cols * char_w + 48)
                    self.assertGreaterEqual(sh, rows * char_h + 48)

    def test_floor_and_monotonicity(self):
        for cols, rows in DIMS:
            sw, sh = xvfb_screen_size(cols, rows, 14)
            self.assertGreaterEqual(sw, 1920)
            self.assertGreaterEqual(sh, 1200)
        widths = [xvfb_screen_size(c, 50, 14)[0] for c in (80, 120, 160, 200)]
        self.assertEqual(widths, sorted(widths))


if __name__ == "__main__":
    unittest.main()