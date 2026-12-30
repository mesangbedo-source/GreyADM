"""Round-1 E2E helpers built on top of tuiwright (Playwright-style PTY driver).

tuiwright runs the app under a real PTY with a *pyte* terminal emulator.
Two emulator limitations were measured and are worked around here rather
than being reported as GreyADM defects:

1. pyte 0.8.2 does not implement DEC Special Graphics translation, so
   curses' ``win.box()`` border (emitted as the standard ``ESC ( 0``
   sequence) is displayed as the raw ACS letters ``l k m j q x``.  Real
   terminals render these as box-drawing glyphs.  Verified by capturing
   the raw PTY stream.  Therefore assertions below never depend on box
   glyphs; pane titles (plain ASCII text) are used as anchors instead.
2. ``Screen.text`` only contains what the emulator currently holds, so
   helpers below scan the whole grid rather than trusting one row.

Navigation is driven purely by keyboard injection (``press``/``type``).
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
import time
from pathlib import Path

SRC = str(Path(__file__).resolve().parent.parent / "src")


def registry():
    """Ground-truth module registry (labels only; used to *verify* the TUI).

    TW-004 fix: derived in a FRESH subprocess (cached) so collection-time
    imports in other test modules (e.g. test_mx_adoption importing
    `rescuescan` before load_all) can never shift the canonical MODULES
    order in this process. The TUI subprocess always imports via load_all,
    so the ground truth must be measured the same way.
    """
    global _REGISTRY_CACHE
    if _REGISTRY_CACHE is not None:
        return _REGISTRY_CACHE
    import json
    import subprocess
    script = (
        "import json, sys\n"
        f"sys.path.insert(0, {SRC!r})\n"
        "from greyadm.modules import categories, load_all, MODULES\n"
        "load_all()\n"
        "out = {}\n"
        "for m in MODULES:\n"
        "    out.setdefault(m['category'], []).append(m['title'])\n"
        "print(json.dumps([categories(), out]))\n"
    )
    p = subprocess.run([sys.executable, "-c", script],
                       capture_output=True, text=True)
    assert p.returncode == 0, f"registry subprocess failed: {p.stderr[:300]}"
    cats, out = json.loads(p.stdout)
    _REGISTRY_CACHE = (cats, out)
    return _REGISTRY_CACHE


_REGISTRY_CACHE = None


def _pane_layout(w: int, h: int):
    if SRC not in sys.path:
        sys.path.insert(0, SRC)
    from greyadm.ui.control_centre import pane_layout  # noqa: PLC0415
    return pane_layout(w, h)


class App:
    """Thin keyboard-driven wrapper around a tuiwright TuiSession."""

    def __init__(self, tui, cols: int = 140, rows: int = 40):
        self.tui = tui
        self.cols = cols
        self.nrows = rows

    # -- basics ---------------------------------------------------------
    async def open(self, **kw):
        env = {"TERM": "linux"}          # see module docstring: host xterm-256color
        env.update(kw.pop("env", None) or {})   # terminfo maps Down to \E[1;2B
        # Phase-8b executable discipline: GREYADM_E2E_LAUNCH runs the
        # INSTALLED package (launcher sets its own PYTHONPATH).
        launch = os.environ.get("GREYADM_E2E_LAUNCH")
        cmd = [launch] if launch else [sys.executable, "-m", "greyadm"]
        cwd = "/" if launch else SRC
        await self.tui.start(cmd, cwd=cwd,
                             cols=self.cols, rows=self.nrows, env=env, **kw)
        await self.tui.wait_for_text("GreyADM Control Centre", timeout=15)
        # the title is painted before both panes; wait for the category list
        await self.wait_until(lambda: self.pane_labels("cats") or None, timeout=10)

    @property
    def screen(self):
        return self.tui.screen

    def text(self) -> str:
        return self.tui.screen.text

    def rows(self) -> list[str]:
        return self.tui.screen.text.split("\n")

    async def settle(self, ms: int = 120):
        """Wait for the frame to stop changing; slow views may never settle."""
        try:
            await self.tui.wait_for_stable(quiet_ms=ms, timeout=6.0)
        except Exception:            # TuiTimeoutError: view still working
            await asyncio.sleep(0.2)

    def alive(self) -> bool:
        return bool(self.tui.alive)

    #: ncurses ESCDELAY is 1000 ms; a key sent sooner is swallowed into the
    #: pending escape sequence, so Esc+Enter degenerates to a single Esc (which
    #: quits the categories pane).  Wait it out after every Esc.
    ESC_DELAY = 1.6

    async def esc(self) -> None:
        await self.tui.press("escape")
        await asyncio.sleep(self.ESC_DELAY)

    # -- control centre navigation --------------------------------------
    def _lw(self) -> int:
        return _pane_layout(self.cols, self.nrows)[1]

    def _slice(self, pane: str) -> tuple[int, int]:
        """(start_col, end_col) of a pane's text area, borders excluded."""
        lw = self._lw()
        return (2, lw - 1) if pane == "cats" else (lw + 2, self.cols - 1)

    def pane_labels(self, pane: str) -> list[str]:
        """Labels of the categories (pane='cats') or modules (pane='mods') frame."""
        lo, _ = self._slice(pane)
        width = (self._lw() - 3) if pane == "cats" else 30   # label field width
        out = []
        for r in range(2, self.nrows - 2):
            row = self.screen.row_padded(r)[lo:lo + width]
            if len(row) < 2 or row[0] not in "> ":
                continue
            label = row[1:].strip()
            if label:
                out.append(label)
        return out

    def selected_index(self, pane: str) -> int:
        lo, _ = self._slice(pane)
        hits = [r for r in range(2, self.nrows - 2)
                if self.screen.row_padded(r)[lo:lo + 1] == ">"]
        return hits[0] - 2 if hits else -1

    async def goto_category(self, name: str) -> None:
        cats, _ = registry()
        want = cats.index(name)
        if not await self.move_to_index("cats", want):
            await asyncio.sleep(0.2)
            raise AssertionError(
                f"could not reach category {name!r} "
                f"(cur={self.selected_index('cats')} want={want})")

    async def move_to_index(self, pane: str, want: int,
                            max_steps: int = 40) -> bool:
        """Navigate a pane's selection to `want`, keying every press on an
        observed marker change.

        UB-003: open-loop presses desync from the app's real cursor when
        frame updates lag (full-suite load): the harness breaks on a stale
        marker and Enter opens the neighbouring module.  Each press here is
        only issued when the previous one has not yet produced its one-step
        marker move, and the loop re-reads after every press.
        """
        cur = await self.stable_index(pane)
        for _ in range(max_steps):
            if cur == want:
                return True
            down = (cur < 0) or (want > cur)
            await self.tui.press("down" if down else "up")
            target = (cur + 1) if down else (cur - 1)
            # the marker must move one step (or reach the target via wrap);
            # if the frame lags, stable_index below re-reads the truth.
            await self.wait_until(
                lambda: self.selected_index(pane) in (target, want) or None,
                timeout=4.0)
            cur = await self.stable_index(pane)
        return cur == want

    async def stable_index(self, pane: str, polls: int = 8,
                           interval: float = 0.15) -> int:
        """Selection index that agrees across two consecutive reads."""
        prev = self.selected_index(pane)
        for _ in range(polls):
            await asyncio.sleep(interval)
            cur = self.selected_index(pane)
            if cur == prev and cur >= 0:
                return cur
            prev = cur
        return prev

    async def stable_label(self, polls: int = 8, interval: float = 0.15) -> str:
        prev = self.selected_label()
        for _ in range(polls):
            await asyncio.sleep(interval)
            cur = self.selected_label()
            if cur == prev and cur:
                return cur
            prev = cur
        return prev

    async def open_module(self, title: str) -> None:
        # UB-003: verify the frame that actually opened carries the module
        # title; a mid-render marker read can desync the arrow navigation
        # and open the neighbouring module (observed under full-suite
        # load).  Retry the whole sequence once on mismatch.
        for attempt in (1, 2):
            opened = await self._open_module_once(title)
            if opened:
                return
            if attempt == 2:
                raise AssertionError(
                    f"{title}: opened frame is wrong module | "
                    f"r0={self.rows()[0][:60]!r}")
            await self.back_to_centre()
            await self.settle(120)

    async def _open_module_once(self, title: str) -> bool:
        cats, mods = registry()
        cat = next(c for c, v in mods.items() if title in v)
        # only the *active* pane carries the '>' marker, so use it to detect
        # that we are already inside the modules frame after leaving a module.
        if self.selected_index("cats") < 0:
            await self.esc()
            # must not read the frame again until the categories marker is back,
            # otherwise goto_category acts on a stale pane and over-scrolls.
            await self.wait_until(lambda: self.selected_index("cats") >= 0 or None,
                                  timeout=5)
        await self.goto_category(cat)
        await self.tui.press("enter")   # pane 0 -> pane 1 (Tab is unreliable here)
        # wait for the frame to actually move into the modules pane; acting on
        # a stale frame here sends the arrow keys to the category list.
        await self.wait_until(lambda: self.selected_index("mods") >= 0 or None,
                              timeout=12)
        want = mods[cat].index(title)
        # QA-D9 post-condition: never press Enter on an unconverged
        # selection; UB-003: navigation is keyed on the observed
        # one-step marker move (stable reads).
        if not await self.move_to_index("mods", want):
            raise AssertionError(
                f"module navigation to {title!r} did not converge "
                f"(cur={self.selected_index('mods')} want={want} in {cat!r})")
        await self.tui.press("enter")
        if not await self._wait_left_centre():
            return False
        await asyncio.sleep(0.25)          # let the first frame settle
        # UB-003: reject only when the frame's own title (exact, extracted
        # from the '┌─ Title ─' border) is a DIFFERENT known module title
        # (neighbouring-module desync).  Substring matching is unsafe:
        # "Quick System Info" contains "System".  Modules that open custom
        # sub-views (e.g. Rescue Scan -> "Detected Linux installations")
        # have no module title in r0 and must pass.
        r0 = self.rows()[0]
        m = re.search(r"┌─ (.+?) ─", r0)
        if m:
            frame_title = m.group(1).strip()
            for cat_mods in mods.values():
                for other in cat_mods:
                    if other != title and other == frame_title:
                        return False
        return True

    async def _wait_left_centre(self, timeout: float = 45.0) -> bool:
        """Poll until the view left the control centre (some modules scan first)."""
        import time
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if not self.in_centre:
                await self.settle(80)
                return True
            await asyncio.sleep(0.1)
        return False

    @property
    def in_centre(self) -> bool:
        return "GreyADM Control Centre" in self.rows()[0]

    async def back_to_centre(self) -> None:
        for _ in range(8):
            if self.in_centre:
                return True
            await self.esc()
        return False

    # -- module menus ---------------------------------------------------
    def menu_items(self) -> list[tuple[str, str]]:
        """(label, description) pairs rendered by the base.menu primitive."""
        out = []
        for r in range(1, self.nrows - 2):
            row = self.screen.row_padded(r)[:self.cols - 1]   # drop right border
            if len(row) < 4 or row[2] not in "> ":
                continue
            body = row[3:].rstrip()
            if not body.strip():
                continue
            parts = re.split(r"  +", body.strip(), maxsplit=1)
            label = parts[0].strip()
            desc = parts[1].strip() if len(parts) > 1 else ""
            if label and not label.startswith("GreyADM"):
                out.append((label, desc))
        return out

    async def wait_until(self, fn, timeout: float = 6.0, interval: float = 0.2):
        import time
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            val = fn()
            if val:
                return val
            await asyncio.sleep(interval)
        return fn()

    async def menu_labels_stable(self, polls: int = 6) -> list[str]:
        """Poll until two consecutive reads agree (modules scan before drawing)."""
        prev = None
        for _ in range(polls):
            cur = self.menu_labels()
            if cur and cur == prev:
                return cur
            prev = cur
            await asyncio.sleep(0.25)
        return prev or []

    def menu_labels(self) -> list[str]:
        return [l for l, _ in self.menu_items()]

    def selected_label(self) -> str:
        for r in range(1, self.nrows - 2):
            row = self.screen.row_padded(r)[:self.cols - 1]
            if len(row) > 3 and row[2] == ">":
                body = row[3:].strip()
                return re.split(r"  +", body, maxsplit=1)[0].strip()
        return ""

    async def _selection_settled(self, timeout: float = 4.0) -> str:
        """QA-D9: poll until the selected menu label is stable across two
        consecutive reads (stale pyte/PTY reads under contention made the
        open-loop navigation decide on outdated state)."""
        prev = None
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            cur = self.selected_label()
            if cur and cur == prev:
                return cur
            prev = cur
            await asyncio.sleep(0.12)
        return prev or ""

    async def move_menu(self, to: str) -> None:
        for _ in range(60):
            cur = await self._selection_settled()
            if cur == to:
                return
            items = self.menu_items()
            down = items.index(cur) < len(items) - 1 if cur in items else True
            await self.tui.press("down" if down else "up")
            await self.settle(50)
        # UB-002: capture state evidence — a stale frame (still in control
        # centre, or a partially painted menu) under full-suite load is the
        # observed failure mode; dump it instead of an opaque AssertionError.
        raise AssertionError(
            f"menu item {to!r} not reachable | in_centre={self.in_centre} "
            f"sel={self.selected_label()!r} items={self.menu_labels()[:12]} "
            f"r0={self.rows()[0][:60]!r}")

    async def choose(self, label: str | None = None) -> None:
        if label:
            await self.move_menu(label)
        await self.tui.press("enter")
        await self.settle(200)

    async def back_to_menu(self, labels: list[str], tries: int = 5) -> bool:
        """Escape out of a sub-view until the module menu is on screen again."""
        for _ in range(tries):
            if not self.in_centre and self.selected_label() in labels:
                return True
            await self.esc()
        return not self.in_centre

    async def cancel(self) -> None:
        await self.tui.press("escape")
        await self.settle(120)
