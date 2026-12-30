"""Zoned module blkzone guidance regression test (MINT-003).

On Debian/Ubuntu-based systems (incl. Linux Mint) blkzone is not
packaged; the module must show actionable guidance instead of a bare
'binary not found' op error when zoned devices are present.
"""
from __future__ import annotations

import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, __import__("os").path.join(
    __import__("os").path.dirname(__file__), "..", "src"))

from greyadm.modules import storage_zoned as mz  # noqa: E402


class BlkzoneGuidanceTest(unittest.TestCase):
    def test_guidance_text_is_actionable(self):
        lines = mz.blkzone_guidance()
        text = " ".join(lines)
        self.assertIn("blkzone", text)
        self.assertIn("util-linux", text)
        # Honest about the Debian/Ubuntu packaging gap.
        self.assertIn("not packaged", text)

    def test_run_zoned_shows_guidance_when_blkzone_missing(self):
        shown: list = []
        ctx = types.SimpleNamespace(stdscr=None, _colors=True)
        with mock.patch.object(mz, "have", lambda b: False), \
                mock.patch.object(
                    mz, "message_box",
                    lambda scr, title, lines, colors: shown.extend(lines)), \
                mock.patch.object(
                    mz, "_zoned_snapshot",
                    lambda c: {"available": True,
                               "zoned": [{"device": "/dev/nullb0",
                                          "mode": "host-managed"}]}):
            mz.run_zoned(ctx)
        self.assertTrue(any("blkzone" in l for l in shown),
                        f"guidance not shown: {shown}")

    def test_run_zoned_proceeds_when_blkzone_present(self):
        # With blkzone present the module must NOT show the guidance; it
        # proceeds to the device menu (menu is mocked -> Back index).
        called: list = []
        ctx = types.SimpleNamespace(stdscr=None, _colors=True)
        with mock.patch.object(mz, "have", lambda b: True), \
                mock.patch.object(
                    mz, "menu",
                    lambda scr, title, items, colors: (
                        called.append(items), 1)[1]), \
                mock.patch.object(
                    mz, "_zoned_snapshot",
                    lambda c: {"available": True,
                               "zoned": [{"device": "/dev/nullb0",
                                          "mode": "host-managed"}]}):
            mz.run_zoned(ctx)
        self.assertFalse(any("blkzone is required" in str(i) for i in called))
        # The device menu was reached (items carried the device).
        self.assertTrue(called and any(
            "/dev/nullb0" in str(i[0]) for i in called), called)


if __name__ == "__main__":
    unittest.main()