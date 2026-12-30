"""F45-R05 acceptance pin — search input activation (list_view + search_menu).

Pre-fix: `/` resets the query to "" and the char-append/backspace branches
are gated on a TRUTHY query, so no character can ever start a query —
search is dead in both widgets. Pre-existing since 81b0a4f (0.4.0 naming
unification); identical logic verified at 847da28/fb83664 — NOT an
R01..R04 regression.

Pins:
  test_listview_search_activates        — FAILS pre-fix
  test_listview_esc_exits_search        — FAILS pre-fix (post-fix contract:
                                          first Esc exits search, 2nd closes)
  test_searchmenu_search_activates      — FAILS pre-fix
  test_searchmenu_status_border_intact  — FAILS pre-fix (F45-R06)
  test_listview_sort_key_not_searching  — regression (passes pre/post)

Run: .venv/bin/python -m pytest tests/test_search_input.py -q   (PTY)
"""
from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path

import pytest

from tuiwright import TuiSession

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tw_helpers import App, registry  # noqa: E402

pytestmark = pytest.mark.asyncio


# QA-D9-class synchronisation fix (2026-12-26, Agent A): condition-based
# navigation/render waits replace fixed sleeps + silence-based stability
# (see test_rendering.py for the full rationale — B-baseline failure
# signature was "menu item X not reachable": navigation misfire under
# contention, not a product defect). Helpers duplicated here to keep each
# test file self-contained (tw_helpers.py is owned by Agent B).

async def _wait_settled(app: App, ready, timeout: float = 30.0,
                        quiet_ms: int = 350, polls: int = 3) -> bool:
    import time
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if ready():
            prev, same = None, 0
            while same < polls:
                cur = app.text()
                same = same + 1 if cur == prev else 0
                prev = cur
                await asyncio.sleep(quiet_ms / 1000)
                if time.monotonic() - t0 > timeout + 15:
                    return False
            return True
        await asyncio.sleep(0.15)
    return False


async def _select_module(app: App, cat: str, title: str) -> None:
    cats, modmap = registry()
    await app.goto_category(cat)
    await app.tui.press("enter")
    await app.wait_until(lambda: app.selected_index("mods") >= 0 or None,
                         timeout=8)
    want = modmap[cat].index(title)
    if not await app.move_to_index("mods", want):
        raise AssertionError(
            f"module navigation to {title!r} did not converge "
            f"(cur={app.selected_index('mods')} want={want} in {cat!r})")
    await app.tui.press("enter")


async def _open_storage_inspector(cols: int = 80, rows: int = 24) -> App:
    tui = TuiSession()
    app = App(tui, cols=cols, rows=rows)
    await app.open()
    await _select_module(app, "Storage", "Storage Inspector")
    await app._wait_left_centre()
    ok = await _wait_settled(
        app,
        lambda: re.search(r"\(\d+ rows\)", app.text()) and "sort" in app.text())
    if not ok:
        raise AssertionError(
            f"Storage Inspector list_view did not render at {cols}x{rows}")
    return app


async def _open_services_timers(cols: int = 120, rows: int = 40) -> App:
    """System -> Services -> Timers (search_menu view; host has timers)."""
    tui = TuiSession()
    app = App(tui, cols=cols, rows=rows)
    await app.open()
    await _select_module(app, "System", "Services")
    await app._wait_left_centre()
    labels = await app.menu_labels_stable(polls=12)
    if "Timers" not in labels:
        raise AssertionError(
            f"Services menu not rendered as expected: {labels}")
    await app.choose("Timers")
    ok = await _wait_settled(
        app, lambda: ".timer" in app.text() and "select" in app.text())
    if not ok:
        raise AssertionError("Timers view did not render to completion")
    return app


async def test_listview_search_activates():
    """list_view: `/` + type populates the query (title indicator /zzz9)
    and filters rows; no matches -> (0 rows). 'zzz9' avoids the
    h/l/s/q shadowed keys."""
    app = await _open_storage_inspector()
    try:
        await app.tui.type("/")
        await asyncio.sleep(0.2)
        await app.tui.type("zzz9")
        ok = await _wait_settled(app, lambda: "/zzz9" in app.text(),
                                 timeout=10)
        text = app.text()
        assert ok, f"query not activated within timeout: {text[:200]!r}"
        assert "/zzz9" in text, f"query not activated: {text[:200]!r}"
        assert "(0 rows)" in text, f"filter not applied: {text[:200]!r}"
    finally:
        await app.tui.stop()


async def test_listview_esc_exits_search():
    """list_view escape contract (post-fix): first Esc exits search mode,
    second Esc closes the view back to the control centre."""
    app = await _open_storage_inspector()
    try:
        await app.tui.type("/")
        await app.tui.type("zzz9")
        ok = await _wait_settled(app, lambda: "/zzz9" in app.text(),
                                 timeout=10)
        assert ok, "query not activated within timeout"
        assert "/zzz9" in app.text(), "query not activated"
        await app.esc()          # exits search mode (query cleared)
        await app.esc()          # closes the view
        await app.wait_until(lambda: app.in_centre or None, timeout=5)
        assert app.in_centre, "Esc x2 did not return to the control centre"
    finally:
        await app.tui.stop()


async def test_searchmenu_search_activates():
    """search_menu: `/` + type populates the query (status indicator)."""
    app = await _open_services_timers()
    try:
        await app.tui.type("/")
        await asyncio.sleep(0.2)
        await app.tui.type("zzz9")
        ok = await _wait_settled(app, lambda: "/zzz9" in app.text(),
                                 timeout=10)
        assert ok, "search_menu query not activated within timeout"
        assert "/zzz9" in app.text(), f"search_menu query not activated"
    finally:
        await app.tui.stop()


async def test_searchmenu_status_border_intact():
    """F45-R06: the status row keeps its left border column while a query
    is active (status_line used to write at x=0, same class as R02)."""
    app = await _open_services_timers()
    try:
        await app.tui.type("/")
        await asyncio.sleep(0.2)
        await app.tui.type("zzz9")
        ok = await _wait_settled(app, lambda: "/zzz9" in app.text(),
                                 timeout=10)
        text = app.text()
        assert ok, "query not activated within timeout"
        assert "/zzz9" in text, "query not activated"
        status_row = next(r for r in app.rows() if "/zzz9" in r)
        assert status_row[0] in "│┌┐└┘├┤┬┴┼", (
            f"status row left border overwritten: {status_row[:24]!r}")
    finally:
        await app.tui.stop()


async def test_listview_sort_key_not_searching():
    """Regression: `s` still sorts when not searching — no query starts,
    row count unchanged."""
    app = await _open_storage_inspector()
    try:
        m = re.search(r"\((\d+) rows\)", app.text())
        assert m, "row-count indicator missing"
        n_before = m.group(1)
        await app.tui.type("s")
        ok = await _wait_settled(app, lambda: re.search(r"\(\d+ rows\)",
                                                        app.text()),
                                 timeout=10)
        text = app.text()
        assert ok, "sort did not re-render within timeout"
        assert app.alive(), "app died on sort key"
        assert "/zzz" not in text, "sort key leaked into a query"
        m2 = re.search(r"\((\d+) rows\)", text)
        assert m2 and m2.group(1) == n_before, "sort changed the row count"
    finally:
        await app.tui.stop()