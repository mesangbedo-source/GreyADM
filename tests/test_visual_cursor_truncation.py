"""PR-0014 visual regression — VIS-01 (input cursor placement) and
VIS-02 (truncation ellipsis), coordinate-based on tuiwright Screen cells.

VIS-01: text_input must show the hardware cursor inside the input field,
following edits; non-input screens must keep it hidden; hints still render;
cursor state restored when leaving the form.
VIS-02: control-centre category labels, module labels and module
descriptions must never clip mid-word silently: truncation is marked with
an ellipsis at the computed panel budget, and nothing is written beyond it.

Run: .venv/bin/python -m pytest tests/test_visual_cursor_truncation.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from tuiwright import TuiSession

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tw_helpers import App, registry, SRC  # noqa: E402

if SRC not in sys.path:
    sys.path.insert(0, SRC)

pytestmark = pytest.mark.asyncio


def _cc_geometry(cols: int, rows: int):
    """Mirror of the control-centre drawing geometry (same source of truth
    as the app: pane_layout + label-width formulas)."""
    from greyadm.ui.control_centre import pane_layout
    body_h, lw = pane_layout(cols, rows)
    labw = min(28, (cols - lw) // 2)
    return body_h, lw, labw


def _row_text(screen, y, x0, width):
    return "".join(c.char for c in screen.cells[y][x0:x0 + width])


async def _open_cc(cols: int, rows: int) -> App:
    app = App(TuiSession(), cols=cols, rows=rows)
    await app.open()
    await app.wait_until(lambda: "GreyADM Control Centre" in app.text(), timeout=15)
    return app


async def test_input_cursor_in_field_menu_cursor_hidden():
    """VIS-01: cursor inside the active field; hidden elsewhere."""
    app = await _open_cc(120, 40)
    ok = await app.wait_until(lambda: app.screen.cursor.hidden, timeout=8)
    assert ok, "hardware cursor visible on control-centre categories frame"
    await app.tui.press("h")
    await app.wait_until(lambda: "Administration hosts" in app.text(), timeout=8)
    assert app.screen.cursor.hidden, "cursor visible on host-manager menu"
    await app.tui.press("down")          # Add host... (index 1, no saved hosts)
    await app.tui.press("enter")
    await app.wait_until(lambda: "Connection name:" in app.text(), timeout=8)
    cur = app.screen.cursor
    assert not cur.hidden, "cursor hidden on text-input form"
    assert (cur.row, cur.col) == (2, 2), f"cursor not at input field: {cur}"
    for ch in "abc":
        await app.tui.press(ch)
    ok = await app.wait_until(
        lambda: (app.screen.cursor.row, app.screen.cursor.col) == (2, 5),
        timeout=5)
    cur = app.screen.cursor
    assert ok and (cur.row, cur.col) == (2, 5), \
        f"cursor not following edits: {cur}"
    assert "[Enter]ok" in app.text() and "[Esc]cancel" in app.text(), \
        "key hints missing on input form"
    await app.tui.press("escape")
    await app.wait_until(lambda: "Administration hosts" in app.text(), timeout=8)
    assert app.screen.cursor.hidden, "cursor not restored when leaving form"


async def _cc_module_row(app: App, cat: str, mod_index: int):
    await app.goto_category(cat)
    await app.tui.press("enter")
    await app.wait_until(
        lambda: f"Modules: {cat}" in app.text(), timeout=8)
    return app


@pytest.mark.parametrize("cat,cols,rows,mod_index", [
    ("Storage", 80, 24, 0),     # narrow: description truncated -> ellipsis
    ("System", 120, 40, 2),     # wide: long description truncated -> ellipsis
    ("Hardware", 120, 40, 0),   # fits: full description, no ellipsis
])
async def test_cc_description_ellipsis(cat, cols, rows, mod_index):
    """VIS-02: module descriptions ellipsized at the panel budget."""
    from greyadm.modules import load_all, MODULES
    load_all()
    mods = [m for m in MODULES if m["category"] == cat]
    desc = mods[mod_index]["description"]
    app = await _open_cc(cols, rows)
    await _cc_module_row(app, cat, mod_index)
    _body_h, lw, labw = _cc_geometry(cols, rows)
    dx = lw + 4 + labw
    budget = max(0, cols - dx - 1)
    expected = desc[:budget - 1] + "…" if len(desc) > budget else desc
    y = 2 + mod_index
    row = app.screen.cells[y]
    rendered = _row_text(app.screen, y, dx, budget)
    assert rendered[:len(expected)] == expected, (
        f"{cat} module desc at {cols}x{rows}: {rendered!r} != {expected!r}")
    tail = row[dx + len(expected):dx + budget]
    assert all(c.char == " " for c in tail), \
        "extra content after the description within its budget"
    if len(desc) > budget:
        assert row[dx + budget - 1].char == "…", "no ellipsis marker at cut"
        # beyond budget: inside the panel only (col cols-1 is the frame border)
        assert all(c.char == " " for c in row[dx + budget:cols - 1]), \
            "content written beyond the description budget"


async def test_cc_category_label_ellipsis_narrow():
    """VIS-02: category labels ellipsized inside the categories frame."""
    app = await _open_cc(80, 24)
    cats, _ = registry()
    last = cats[-1]                      # "Artificial Intelligence"
    await app.wait_until(lambda: last in app.text(), timeout=8)
    _body_h, lw, _labw = _cc_geometry(80, 24)
    bw = lw - 3
    y = 2 + cats.index(last)
    row = app.screen.cells[y]
    bw = lw - 3
    rendered = _row_text(app.screen, y, 2, bw)
    sel = (cats.index(last) == 0)  # pane 0 opens with cat_idx 0
    full = ("> " if sel else "  ") + last
    expected = full[:bw - 1] + "…" if len(full) > bw else full
    assert rendered[:len(expected)] == expected, \
        f"category label not as expected: {rendered!r} != {expected!r}"
    tail = row[2 + len(expected):2 + bw]
    assert all(c.char == " " for c in tail), "extra content after label"
    if len(full) > bw:
        assert row[1 + bw].char == "…", "no ellipsis marker at cut"
    # inside the categories frame only (col lw-1 is the frame border)
    assert all(c.char == " " for c in row[2 + bw:lw - 1]), \
        "content written beyond the categories frame budget"

async def test_box_title_ellipsis_narrow():
    """VIS-04: framed-dialog titles ellipsized at the frame budget."""
    app = await _open_cc(80, 24)
    await app.tui.press("enter")            # pane 1 (Storage)
    for _ in range(5):
        await app.tui.press("down")         # Storage Inspector = idx 5
    await app.tui.press("enter")
    await app.wait_until(lambda: "Storage Inspector" in app.text(), timeout=8)
    await app.tui.type("/zzz-no-match-long-query")
    await app.wait_until(lambda: "zzz" in app.text(), timeout=6)
    row0 = app.screen.cells[0]
    # title budget = width-4 starting at col 2; border at cols 0 and 79
    assert row0[77].char == "…", \
        f"box title not ellipsized: {''.join(c.char for c in row0[70:79])!r}"
