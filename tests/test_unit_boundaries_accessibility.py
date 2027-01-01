"""PR-0015 unit/boundary/accessibility coverage (categories 01, 12, 15).

Pure-function boundary and negative coverage for the display primitives
(_ell, _cell, _fit_columns, section_lines, redact, _distro_ids) plus the
colour-disabled fallback contract of attr_color. No TUI, no I/O, no host
state: deterministic synthetic fixtures only.
"""
from __future__ import annotations

import os
import random
import sys
import unicodedata
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import curses  # noqa: E402
from greyadm.modules.base import (  # noqa: E402
    _dw as _dw_of,
    _ell, _cell, _fit_columns, section_lines, redact, _distro_ids, attr_color,
)


class EllTests(unittest.TestCase):
    def test_empty_and_small_budgets(self):
        self.assertEqual(_ell("abc", 0), "")
        self.assertEqual(_ell("abc", -5), "")
        self.assertEqual(_ell("", 10), "")

    def test_no_truncation_when_fits(self):
        self.assertEqual(_ell("exact", 5), "exact")
        self.assertEqual(_ell("exact", 6), "exact")

    def test_truncation_marks_ellipsis_and_respects_budget(self):
        out = _ell("abcdefghij", 6)
        self.assertEqual(len(out), 6)
        self.assertTrue(out.endswith("…"))
        self.assertEqual(out, "abcde…")

    def test_budget_one_truncates_without_overflow(self):
        self.assertEqual(len(_ell("abc", 1)), 1)

    def test_property_random(self):
        rnd = random.Random(20261231)
        for _ in range(200):
            n = rnd.randint(0, 60)
            s = "".join(rnd.choice("ab…漢字xy") for _ in range(n))
            b = rnd.randint(0, 70)
            out = _ell(s, b)
            dw = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
                     for c in out)
            self.assertLessEqual(dw, max(b, 1))
            self.assertLessEqual(len(out), max(b, 1))
            if _dw_of(s) > b and b >= 2:
                self.assertTrue(out.endswith("…"))
                self.assertLessEqual(dw, b)


class CellTests(unittest.TestCase):
    def test_pad_and_truncate(self):
        self.assertEqual(_cell("ab", 5), "ab")
        self.assertEqual(_cell("abcdef", 5), "abcd…")
        self.assertEqual(_cell("abcdef", 2), "a…")
        self.assertEqual(_cell("abcdef", 1), "a")
        self.assertEqual(_cell("abcdef", 0), "")

    def test_non_string_coerced(self):
        self.assertEqual(_cell(12345, 3), "12…")
        self.assertEqual(_cell(123, 3), "123")


class FitColumnsTests(unittest.TestCase):
    def test_fits_unchanged(self):
        self.assertEqual(_fit_columns([("a", 10), ("b", 10)], 25), [10, 10])

    def test_overflow_shrinks_within_budget(self):
        cols = [("a", 30), ("b", 30), ("c", 30)]
        out = _fit_columns(cols, 40)
        self.assertLessEqual(sum(out), 40)
        self.assertTrue(all(w >= 3 for w in out))

    def test_minimum_column_width_respected_when_budget_allows(self):
        # proportional share (2) falls BELOW the documented minimum: the
        # min-3 contract must win over the proportional shrink
        cols = [("a", 10), ("b", 10), ("c", 10)]
        out = _fit_columns(cols, 6)
        self.assertTrue(all(w >= 3 for w in out),
                        f"min-3 column contract violated: {out}")

    def test_single_huge_column(self):
        out = _fit_columns([("a", 500)], 50)
        self.assertLessEqual(sum(out), 50)


class SectionLinesTests(unittest.TestCase):
    def test_empty_output(self):
        self.assertEqual(section_lines(""), [])

    def test_cap_counts_lines_not_chars(self):
        out = "\n".join(f"line{i}" for i in range(100))
        lines = section_lines(out, max_lines=40)
        self.assertLessEqual(len(lines), 40)
        self.assertTrue(any("truncated" in l for l in lines))

    def test_heading_precedes_content(self):
        lines = section_lines("a\nb", heading="H")
        self.assertEqual(lines[0], "H")

    def test_exactly_at_cap_untouched(self):
        out = "\n".join("x" for _ in range(40))
        self.assertNotIn("truncated", "\n".join(section_lines(out, max_lines=40)))


class RedactTests(unittest.TestCase):
    def test_replaces_secrets(self):
        self.assertEqual(redact("user pw123 end", ["pw123"]),
                         "user <redacted> end")

    def test_empty_secret_noop(self):
        self.assertEqual(redact("abc", ["", ""]), "abc")

    def test_overlapping_secrets(self):
        self.assertEqual(redact("aaa", ["aa"]), "<redacted>a")

    def test_absent_secret_identity(self):
        self.assertEqual(redact("abc", ["zzz"]), "abc")


class DistroIdsTests(unittest.TestCase):
    def test_parses_id_and_like(self):
        text = 'NAME="x"\nID=OpenSUSE-Leap\nID_LIKE="SUSE opensuse"\n'
        self.assertEqual(_distro_ids(text),
                         ["opensuse-leap", "suse", "opensuse"])

    def test_malformed_no_ids(self):
        self.assertEqual(_distro_ids("garbage\nlines\n"), [])

    def test_quoted_and_unquoted(self):
        self.assertEqual(_distro_ids('ID="fedora"\n'), ["fedora"])


class WideUnicodeTests(unittest.TestCase):
    """VIS-05: truncation budgets are terminal display widths, not char
    counts (CJK wide chars occupy 2 cells)."""

    def _dw(self, s):
        import unicodedata
        return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
                   for c in s)

    def test_ell_wide_within_budget(self):
        out = _ell("漢字漢字", 5)
        self.assertLessEqual(self._dw(out), 5)
        self.assertTrue(out.endswith("…"))

    def test_cell_wide_within_budget(self):
        out = _cell("漢字", 3)
        self.assertLessEqual(self._dw(out), 3)
        self.assertTrue(out.endswith("…"))

    def test_ascii_unchanged(self):
        self.assertEqual(_ell("abcdef", 4), "abc…")
        self.assertEqual(_cell("abcdef", 4), "abc…")
        self.assertEqual(_ell("abc", 10), "abc")

    def test_mixed_width(self):
        out = _ell("a漢b漢c", 6)   # a(1)漢(2)b(1) = 4, +漢 would exceed 5 limit
        self.assertLessEqual(self._dw(out), 6)


class ColourDisabledFallbackTests(unittest.TestCase):
    """Category 15: readable indicators when the terminal has no colours."""

    def test_reverse_used_for_normal_and_selected(self):
        a5 = attr_color(None, False, 5)
        a6 = attr_color(None, False, 6)
        self.assertTrue(a5 & curses.A_REVERSE)
        self.assertTrue(a6 & curses.A_REVERSE)

    def test_no_reverse_for_warn_colors(self):
        self.assertFalse(attr_color(None, False, 3) & curses.A_REVERSE)
        self.assertFalse(attr_color(None, False, 4) & curses.A_REVERSE)


if __name__ == "__main__":
    unittest.main()