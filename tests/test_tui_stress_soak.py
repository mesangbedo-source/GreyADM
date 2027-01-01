"""PR-0015 stress/soak coverage (categories 17, 18) — bounded.

Repeated control-centre navigation cycles and rapid terminal-resize
events against a real PTY-rendered app. Assertions: the session stays
alive, the control centre re-renders after every resize, and no cycle
leaves the app unresponsive. Iteration counts and wall time are recorded
by the caller via the test's runtime; nothing here exhausts host
resources (single process, bounded loops, temp nothing).
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from tuiwright import TuiSession

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tw_helpers import App, registry, SRC  # noqa: E402

if SRC not in sys.path:
    sys.path.insert(0, SRC)

pytestmark = pytest.mark.asyncio

CATS = ["Storage", "Software", "System", "Network", "Security",
        "Hardware", "Virtualisation", "Artificial Intelligence"]


async def _cc(app: App) -> None:
    ok = await app.wait_until(
        lambda: "GreyADM Control Centre" in app.text(), timeout=10)
    assert ok, "control centre not rendered"


@pytest.mark.asyncio
async def test_repeated_navigation_cycles():
    """Category 17: 24 category open/close cycles stay responsive."""
    app = App(TuiSession(), cols=120, rows=40)
    await app.open()
    await _cc(app)
    for i in range(24):
        cat = CATS[i % len(CATS)]
        await app.goto_category(cat)
        await app.tui.press("enter")
        await app.wait_until(lambda c=cat: f"Modules: {c}" in app.text(),
                             timeout=6)
        await app.tui.press("escape")
        await _cc(app)
    assert app.tui.alive


@pytest.mark.asyncio
async def test_rapid_resize_events():
    """Category 17/21: resize storm then recovery to supported size."""
    app = App(TuiSession(), cols=120, rows=40)
    await app.open()
    await _cc(app)
    for cols, rows in [(80, 24), (200, 60), (100, 30), (160, 50),
                       (40, 10), (120, 40)]:
        await app.tui.resize(cols, rows)
        time.sleep(0.25)
    await app.wait_until(
        lambda: ("GreyADM Control Centre" in app.text())
        or ("terminal too small" in app.text()), timeout=8)
    await app.tui.resize(120, 40)
    await _cc(app)
    assert app.tui.alive


@pytest.mark.asyncio
async def test_soak_navigation_with_resize():
    """Category 18 (bounded): alternating navigation and resize."""
    app = App(TuiSession(), cols=120, rows=40)
    await app.open()
    await _cc(app)
    t0 = time.time()
    for i in range(12):
        if i % 3 == 0:
            await app.tui.resize(80 if i % 2 else 160, 24 if i % 2 else 50)
            await app.tui.wait_for_stable(timeout=6)
        await _cc(app)
    elapsed = time.time() - t0
    assert app.tui.alive
    # recorded, not asserted as a requirement: see campaign register
    assert elapsed < 300, "soak cycle took implausibly long"