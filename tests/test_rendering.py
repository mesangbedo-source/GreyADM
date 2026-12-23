"""Phase-A rendering regression tests — F45-R01/R02/R03 (coordinate-based).

These tests FAIL on the current product (4980605..fb83664) by design: they
encode the reported System-Information rendering defects so the fixes are
pinned.  Assertions are coordinate-based (tuiwright Screen cell access),
not "string present somewhere".

Defect classes covered:
  R01  multi-line command output passed to message_box as ONE list element
       -> curses addnstr embedded-newline spill: sections merge/overlap,
       frame columns overwritten (Bootloader "System information":
       CPU/Memory/Block devices/Kernel sections; Quick-System-Info
       fallback path latent).
  R02  draw_keyhints writes at (h-1, 0) — overwrites the bottom border
       (└ corner) of every message_box dialog.
  R03  content truncation at the w-4 window / fixed caps ("avail" cut,
       lscpu out[:2000]).

Dimension matrix: 80x24, 100x30, 120x40, 160x50, 200x60 + resize scenario.
Control test: Quick System Info (inxi path) frame integrity PASSES —
isolates the defect to the raw-output path.

Run: .venv/bin/python -m pytest tests/test_rendering.py -q
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from tuiwright import TuiSession

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tw_helpers import App, registry  # noqa: E402

pytestmark = pytest.mark.asyncio

DIMS = [(80, 24), (100, 30), (120, 40), (160, 50), (200, 60)]
BOX = set("─│┌┐└┘├┤┬┴┼")
HEADINGS = ["CPU:", "Memory:", "Block devices:", "Kernel:"]


async def _open_sysinfo(cols: int, rows: int) -> App:
    """Bootloader -> System information dialog at cols x rows."""
    tui = TuiSession()
    app = App(tui, cols=cols, rows=rows)
    await app.open()
    cats, modmap = registry()
    await app.goto_category("System")
    await app.tui.press("enter")
    await app.wait_until(lambda: app.selected_index("mods") >= 0 or None,
                         timeout=5)
    want = modmap["System"].index("Bootloader")
    for _ in range(len(modmap["System"]) + 2):
        cur = app.selected_index("mods")
        if cur == want:
            break
        await app.tui.press("down" if (cur < 0 or want > cur) else "up")
        await app.settle(100)
    await app.tui.press("enter")
    await app._wait_left_centre()
    await app.wait_until(lambda: app.menu_labels() or None, timeout=10)
    await app.choose("System information")
    await asyncio.sleep(0.6)
    try:
        await app.tui.wait_for_stable(quiet_ms=400, timeout=10)
    except Exception:
        await asyncio.sleep(0.4)
    return app


def _heading_rows(app: App) -> dict[str, int]:
    out = {}
    for h in HEADINGS:
        pos = app.screen.find(h)
        out[h] = pos[0].row if pos else -1
    return out


@pytest.mark.parametrize("cols,rows", DIMS, ids=[f"{c}x{r}" for c, r in DIMS])
async def test_sysinfo_headings_intact(cols, rows):
    """R01: each section heading must sit alone on its row (frame +
    ' ' + heading), not merged with spilled command output."""
    app = await _open_sysinfo(cols, rows)
    try:
        s = app.screen
        for h in HEADINGS:
            pos = s.find(h)
            assert pos, f"{h!r} heading not rendered at {cols}x{rows}"
            r, c = pos[0].row, pos[0].col
            line = s.row_padded(r)[: cols - 1]
            # heading must be the first token after the frame: "│ CPU:"
            prefix = line[:c]
            assert prefix.strip(" ") == "│" or (c == 2 and prefix == "│ "), \
                (f"{h!r} at r{r} c{c} merged with content: {line[:60]!r} "
                 f"({cols}x{rows})")
            after = line[c + len(h):].strip()
            assert after == "" or all(ch == " " for ch in after[:1]), \
                f"{h!r} row continues with content: {line[:60]!r}"
    finally:
        await app.tui.stop()


@pytest.mark.parametrize("cols,rows", DIMS, ids=[f"{c}x{r}" for c, r in DIMS])
async def test_sysinfo_frame_columns_intact(cols, rows):
    """R01: content rows must not overwrite the left/right frame columns."""
    app = await _open_sysinfo(cols, rows)
    try:
        s = app.screen
        bad = []
        for r in range(1, rows - 1):
            line = s.row_padded(r)[:cols]
            if line[0] not in BOX and line[0] != " ":
                bad.append((r, 0, line[0], line[:40]))
            if line[-1] not in BOX and line[-1] != " ":
                bad.append((r, cols - 1, line[-1], line[-40:]))
        assert not bad, f"frame overwritten at {cols}x{rows}: {bad[:6]}"
    finally:
        await app.tui.stop()


@pytest.mark.parametrize("cols,rows", DIMS, ids=[f"{c}x{r}" for c, r in DIMS])
async def test_sysinfo_no_boundary_truncation(cols, rows):
    """R03: no content line may reach the truncation edge — message_box
    cuts at line[:w-4] from col 2, so content ending at/after col w-4 is
    mid-token truncation (e.g. 'available' -> 'avail' at 80x24)."""
    app = await _open_sysinfo(cols, rows)
    try:
        s = app.screen
        cut = []
        for r in range(1, rows - 1):
            line = s.row_padded(r)[:cols]
            content = line[1:cols - 1]          # between frame columns
            stripped = content.rstrip()
            if not stripped:
                continue
            last_col = len(stripped)            # 1-based col of last char
            # message_box writes line[:w-4] from col 2 -> content can
            # reach col w-3; text at/after col w-4 sits at the cut edge
            if last_col >= cols - 4:
                cut.append((r, last_col, stripped[-24:]))
        assert not cut, f"truncation-edge lines at {cols}x{rows}: {cut[:4]}"
    finally:
        await app.tui.stop()


@pytest.mark.parametrize("cols,rows", DIMS, ids=[f"{c}x{r}" for c, r in DIMS])
async def test_message_box_bottom_border_corner(cols, rows):
    """R02: the bottom border └ corner must survive; draw_keyhints writes
    at (h-1, 0) and overwrites it in every message_box dialog."""
    app = await _open_sysinfo(cols, rows)
    try:
        bottom = app.screen.row_padded(rows - 1)[:cols]
        assert bottom[0] in BOX, \
            f"bottom-left corner overwritten by keyhints at {cols}x{rows}: " \
            f"{bottom[:24]!r}"
    finally:
        await app.tui.stop()


@pytest.mark.parametrize("dims", DIMS, ids=[f"{c}x{r}" for c, r in DIMS])
async def test_sysinfo_resize_matrix(dims):
    """R01 across the resize scenario: open 140x40, resize to each matrix
    dimension, re-check heading integrity + frame columns at each size."""
    cols, rows = dims
    tui = TuiSession()
    app = App(tui, cols=140, rows=40)
    await app.open()
    cats, modmap = registry()
    await app.goto_category("System")
    await app.tui.press("enter")
    await app.wait_until(lambda: app.selected_index("mods") >= 0 or None,
                         timeout=5)
    want = modmap["System"].index("Bootloader")
    for _ in range(len(modmap["System"]) + 2):
        cur = app.selected_index("mods")
        if cur == want:
            break
        await app.tui.press("down" if (cur < 0 or want > cur) else "up")
        await app.settle(100)
    await app.tui.press("enter")
    await app._wait_left_centre()
    await app.wait_until(lambda: app.menu_labels() or None, timeout=10)
    await app.choose("System information")
    await asyncio.sleep(0.5)
    try:
        await app.tui.resize(cols, rows)
        await asyncio.sleep(0.6)
        try:
            await app.tui.wait_for_stable(quiet_ms=400, timeout=8)
        except Exception:
            await asyncio.sleep(0.4)
        s = app.screen
        # frame columns intact after resize
        bad = []
        for r in range(1, rows - 1):
            line = s.row_padded(r)[:cols]
            if line[0] not in BOX and line[0] != " ":
                bad.append((r, 0, line[0]))
        # heading merge check
        merged = []
        for h in HEADINGS:
            pos = s.find(h)
            if pos:
                line = s.row_padded(pos[0].row)[:cols - 1]
                prefix = line[:pos[0].col]
                if prefix.strip(" ") != "│":
                    merged.append((h, pos[0].row, line[:50]))
        assert not bad and not merged, \
            f"resize {cols}x{rows}: frame={bad[:4]} merged={merged[:4]}"
    finally:
        await app.tui.stop()


async def test_quickinfo_inxi_control_frame_intact():
    """Control (R01 isolation): Quick System Info 'Full report' (inxi
    path — output split into lines) must keep frame columns intact."""
    tui = TuiSession()
    app = App(tui, cols=120, rows=40)
    await app.open()
    cats, modmap = registry()
    await app.goto_category("System")
    await app.tui.press("enter")
    await app.wait_until(lambda: app.selected_index("mods") >= 0 or None,
                         timeout=5)
    want = modmap["System"].index("Quick System Info")
    for _ in range(len(modmap["System"]) + 2):
        cur = app.selected_index("mods")
        if cur == want:
            break
        await app.tui.press("down" if (cur < 0 or want > cur) else "up")
        await app.settle(100)
    await app.tui.press("enter")
    await app._wait_left_centre()
    await app.wait_until(lambda: app.menu_labels() or None, timeout=10)
    await app.choose("Full report")
    await asyncio.sleep(0.6)
    try:
        await app.tui.wait_for_stable(quiet_ms=400, timeout=10)
    except Exception:
        await asyncio.sleep(0.4)
    s = app.screen
    bad = []
    for r in range(1, 39):
        line = s.row_padded(r)[:120]
        if line[0] not in BOX and line[0] != " ":
            bad.append((r, 0, line[0]))
    assert not bad, f"inxi-path frame overwritten: {bad[:6]}"
    await app.tui.stop()


# --------------------------------------------------------------------------
# F45-R04: list_view ignores terminal width — fixed column sums overflow:
# Storage Inspector (Σ=112) CRASHES at 80x24 (_curses.error traceback) and
# wrap-corrupts rows at 100x30; Partitioner Mounts (Σ=90) crashes at 80x24.
# --------------------------------------------------------------------------
CRASH_MARKERS = ("Traceback", "_curses.error", "curses.error")


async def _open_storage_inspector(cols, rows) -> App:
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


async def test_storage_inspector_no_crash_80x24():
    """R04: Storage Inspector list_view (Σ cols 112 > 78 usable) must not
    crash at 80x24."""
    app = await _open_storage_inspector(80, 24)
    try:
        text = app.text()
        hits = [m for m in CRASH_MARKERS if m in text]
        assert not hits, f"Storage Inspector crashed at 80x24: {hits}"
    finally:
        await app.tui.stop()


async def test_storage_inspector_no_wrap_100x30():
    """R04: at 100x30 the Σ=112 table must not wrap-corrupt rows (no
    stray fragment chars at row starts outside the frame)."""
    app = await _open_storage_inspector(100, 30)
    try:
        s = app.screen
        text = app.text()
        hits = [m for m in CRASH_MARKERS if m in text]
        assert not hits, f"Storage Inspector crashed at 100x30: {hits}"
        # wrap signature: a content row whose first char is a digit/fragment
        # where the frame '│' belongs
        bad = []
        for r in range(1, 29):
            line = s.row_padded(r)[:100]
            if line[0] not in BOX and line[0] != " ":
                bad.append((r, line[0], line[:30]))
        assert not bad, f"wrap corruption at 100x30: {bad[:4]}"
    finally:
        await app.tui.stop()


async def test_partitioner_mounts_no_crash_80x24():
    """R04: Partitioner Mounts list_view (Σ cols 90 > 78 usable) must not
    crash at 80x24."""
    tui = TuiSession()
    app = App(tui, cols=80, rows=24)
    await app.open()
    cats, modmap = registry()
    await app.goto_category("Storage")
    await app.tui.press("enter")
    await app.wait_until(lambda: app.selected_index("mods") >= 0 or None,
                         timeout=5)
    want = modmap["Storage"].index("Expert Partitioner")
    for _ in range(len(modmap["Storage"]) + 2):
        cur = app.selected_index("mods")
        if cur == want:
            break
        await app.tui.press("down" if (cur < 0 or want > cur) else "up")
        await app.settle(100)
    await app.tui.press("enter")
    await app._wait_left_centre()
    await app.wait_until(lambda: app.menu_labels() or None, timeout=10)
    await app.choose("Mounts")
    await asyncio.sleep(0.8)
    try:
        await app.tui.wait_for_stable(quiet_ms=400, timeout=8)
    except Exception:
        await asyncio.sleep(0.4)
    text = app.text()
    hits = [m for m in CRASH_MARKERS if m in text]
    assert not hits, f"Partitioner Mounts crashed at 80x24: {hits}"
    await app.tui.stop()
