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


async def _open_storage_inspector(cols: int = 80, rows: int = 24) -> App:
    tui = TuiSession()
    app = App(tui, cols=cols, rows=rows)
    await app.open()
    cats, modmap = registry()
    await app.goto_category("Storage")
    await app.tui.press("enter")
    await app.wait_until(lambda: app.selected_index("mods") >= 0 or None,
                         timeout=5)
    want = modmap["Storage"].index("Storage Inspector")
    for _ in range(len(modmap["Storage"]) + 2):
        cur = app.selected_index("mods")
        if cur == want:
            break
        await app.tui.press("down" if (cur < 0 or want > cur) else "up")
        await app.settle(100)
    await app.tui.press("enter")
    await app._wait_left_centre()
    await asyncio.sleep(0.6)
    try:
        await app.tui.wait_for_stable(quiet_ms=400, timeout=8)
    except Exception:
        await asyncio.sleep(0.4)
    return app


async def _open_services_timers(cols: int = 120, rows: int = 40) -> App:
    """System -> Services -> Timers (search_menu view; host has timers)."""
    tui = TuiSession()
    app = App(tui, cols=cols, rows=rows)
    await app.open()
    cats, modmap = registry()
    await app.goto_category("System")
    await app.tui.press("enter")
    await app.wait_until(lambda: app.selected_index("mods") >= 0 or None,
                         timeout=5)
    want = modmap["System"].index("Services")
    for _ in range(len(modmap["System"]) + 2):
        cur = app.selected_index("mods")
        if cur == want:
            break
        await app.tui.press("down" if (cur < 0 or want > cur) else "up")
        await app.settle(100)
    await app.tui.press("enter")
    await app._wait_left_centre()
    await app.wait_until(lambda: app.menu_labels() or None, timeout=10)
    await app.choose("Timers")
    await asyncio.sleep(0.8)
    try:
        await app.tui.wait_for_stable(quiet_ms=400, timeout=10)
    except Exception:
        await asyncio.sleep(0.4)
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
        await asyncio.sleep(0.4)
        text = app.text()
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
        await asyncio.sleep(0.4)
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
        await asyncio.sleep(0.4)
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
        await asyncio.sleep(0.4)
        text = app.text()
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
        await asyncio.sleep(0.4)
        text = app.text()
        assert app.alive(), "app died on sort key"
        assert "/zzz" not in text, "sort key leaked into a query"
        m2 = re.search(r"\((\d+) rows\)", text)
        assert m2 and m2.group(1) == n_before, "sort changed the row count"
    finally:
        await app.tui.stop()