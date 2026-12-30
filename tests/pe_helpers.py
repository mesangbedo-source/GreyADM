"""Round 2 — independent end-to-end driver built on **pexpect**.

Deliberately does *not* reuse `tw_helpers`: this is a second,
implementation-independent check of the same application, as required by
the two-round protocol.  Synchronisation uses `pexpect.expect()` on
visible text; content assertions run against the ANSI-stripped output
stream (what a real terminal renders), not the application's own
success messages.

`TERM=linux` is used for the same measured reason as Round 1: this host's
`xterm-256color` terminfo maps Down to `\\E[1;2B`, so ncurses never
assembles `\\E[B`.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pexpect
import pyte

SRC = str(Path(__file__).resolve().parent.parent / "src")

ANSI = re.compile(
    rb"\x1b\[[0-9;?]*[A-Za-z]|\x1b[()=>#]|\x1b\][^\x07]*\x07|\x0f|\x1b[78]")
DOWN = b"\x1b[B"
UP = b"\x1b[A"
ENTER = b"\r"
ESC = b"\x1b"
TAB = b"\t"
# ncurses ESCDELAY is 1000 ms; a key sooner is absorbed into the pending
# escape sequence and Esc+Enter degenerates to a single Esc (quit).
ESC_WAIT = 1.3


def sh(*cmd: str) -> str:
    return subprocess.run(cmd, capture_output=True, text=True).stdout


def clean(data: bytes) -> str:
    return ANSI.sub(b"", data).decode("utf-8", "replace")


class GreyADM:
    def __init__(self, cols: int = 140, rows: int = 40):
        # Phase-8b executable discipline: GREYADM_E2E_LAUNCH runs the
        # INSTALLED package (launcher sets its own PYTHONPATH); default is
        # the source checkout (venv python -m greyadm, cwd=SRC).
        env = {"TERM": "linux", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
               "LANG": "C.UTF-8", "HOME": str(Path.home())}
        launch = os.environ.get("GREYADM_E2E_LAUNCH")
        if launch:
            self.child = pexpect.spawn(launch, cwd="/",
                                       dimensions=(rows, cols),
                                       encoding=None, timeout=30, env=env)
        else:
            self.child = pexpect.spawn(sys.executable, ["-m", "greyadm"],
                                       cwd=SRC, dimensions=(rows, cols),
                                       encoding=None, timeout=30, env=env)
        # pexpect drives the PTY; pyte only renders it into a cell grid so
        # assertions read the screen a real terminal would show.  curses
        # repaints incrementally, so the raw byte stream alone is not enough.
        self._screen = pyte.Screen(cols, rows)
        self._stream = pyte.ByteStream(self._screen)
        self.buf = b""

        self.start()

    # -- io -------------------------------------------------------------
    def start(self):
        # Condition-based startup wait (QA-D9 class, test-side, 2026-12-26):
        # under CPU contention the first paint can exceed a fixed pump
        # window (observed: "control centre did not start" during a 4-suite
        # concurrent run). Poll for the branding byte string within a
        # bounded cap; the assert is kept — a genuinely dead app still
        # fails. Normal starts return after the first pump (faster than
        # the old fixed 2.0 s window).
        end = time.monotonic() + 20.0
        while (b"GreyADM Control Centre" not in self.buf
               and time.monotonic() < end):
            self._pump(0.5)
        assert b"GreyADM Control Centre" in self.buf, "control centre did not start"


    def _pump(self, seconds: float = 0.5) -> bytes:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                data = self.child.read_nonblocking(size=65536, timeout=0.15)
            except pexpect.TIMEOUT:
                continue
            except pexpect.EOF:
                break
            if not data:
                break
            self.buf += data
            try:
                self._stream.feed(data)
            except Exception:
                pass
        return self.buf

    @property
    def screen(self) -> str:
        return "\n".join(r.rstrip() for r in self._screen.display)

    def send(self, data: bytes, wait: float = 0.6):
        self.child.send(data)
        return self._pump(wait)

    def settle_flow(self, cap: float = 30.0, silence: float = 1.0) -> None:
        """Synchronise after a menu selection: wait for the flow's FIRST
        output burst, then a short quiet tail, so navigation keys are never
        queued behind a running flow.  Variable-duration host commands run
        silently first (measured on this host: dnf check + versionlock =
        ~9 s of zero output before the result burst; phase-4 pe key1
        finding — a fixed-wait Esc burst gets consumed as [Esc/q]quit)."""
        end = time.monotonic() + cap
        last = time.monotonic()
        got = False
        while time.monotonic() < end:
            try:
                data = self.child.read_nonblocking(size=65536, timeout=0.15)
            except pexpect.TIMEOUT:
                data = b""
            except pexpect.EOF:
                break
            if data:
                got = True
                last = time.monotonic()
                self.buf += data
                try:
                    self._stream.feed(data)
                except Exception:
                    pass
            elif got and time.monotonic() - last >= silence:
                break

    def expect_text(self, text: str, timeout: float = 20.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if text.encode() in self.buf:
                return True
            self._pump(0.2)
        return text.encode() in self.buf

    @property
    def text(self) -> str:
        return self.screen

    @property
    def alive(self) -> bool:
        return self.child.isalive()

    def close(self):
        try:
            self.child.send(b"q")
            self.child.close(force=True)
        except Exception:
            pass

    # -- navigation -----------------------------------------------------
    def esc(self):
        self.send(ESC, wait=ESC_WAIT)

    def in_centre(self) -> bool:
        return "GreyADM Control Centre" in self.text

    def in_categories_pane(self) -> bool:
        """The '[h]hosts' hint is only drawn while the categories pane is active."""
        return "[h]hosts" in self.text

    def to_categories_pane(self):
        if self.in_centre() and not self.in_categories_pane():
            self.esc()

    def selected_category(self, order: list[str]) -> int:
        """Index of the '>'-marked category on the rendered screen."""
        lw = min(30, max(18, 140 // 3))
        for i, row in enumerate(self._screen.display):
            if row[2:3] == ">":
                label = re.split(r"  +", row[3:].strip(),
                                 maxsplit=1)[0].strip()
                if label in order:
                    return order.index(label)
        return -1

    def stable_category(self, order: list[str]) -> int:
        """Two agreeing reads of the '>'-marked category index (UB-003
        idiom mirrored from tw_helpers.stable_index): a mid-render read
        desyncs arrow navigation from the app's real cursor under load."""
        prev = self.selected_category(order)
        for _ in range(8):
            self._pump(0.15)
            cur = self.selected_category(order)
            if cur == prev and cur >= 0:
                return cur
            prev = cur
        return prev

    def goto_category(self, name: str, order: list[str]):
        """Keyed one-step category navigation (QA-D9/UB-003 idiom mirrored
        from tw_helpers.move_to_index): every press is followed by a
        condition-based wait for the observed one-step marker move (no
        open-loop fixed-wait budget), and a convergence post-condition
        with cur/want diagnostics guards any subsequent action."""
        self.to_categories_pane()
        want = order.index(name)
        cur = self.stable_category(order)
        for _ in range(40):
            if cur == want:
                return
            down = (cur < 0) or (want > cur)
            self.send(DOWN if down else UP, wait=0.15)
            target = (cur + 1) if down else (cur - 1)
            # the marker must move one step (or reach the target via wrap);
            # if the frame lags, stable_category below re-reads the truth.
            end = time.monotonic() + 4.0
            while time.monotonic() < end:
                if self.selected_category(order) in (target, want):
                    break
                self._pump(0.15)
            cur = self.stable_category(order)
        raise AssertionError(
            f"could not reach category {name!r} "
            f"(cur={self.selected_category(order)} want={want})")

    def menu_labels(self) -> list[str]:
        """Labels of the base.menu rows ('>'/' ' marker at column 2)."""
        out = []
        for row in self._screen.display[1:-1]:
            row = row[:139]
            if len(row) < 4 or row[2] not in "> ":
                continue
            body = row[3:].strip()
            if not body:
                continue
            out.append(re.split(r"  +", body, maxsplit=1)[0].strip())
        return out

    def selected_label(self) -> str:
        for row in self._screen.display[1:-1]:
            row = row[:139]
            if len(row) > 3 and row[2] == ">":
                return re.split(r"  +", row[3:].strip(), maxsplit=1)[0].strip()
        return ""

    def open_module(self, title: str, order: list[str], cat: str, mods: list[str]):
        self.to_categories_pane()
        self.goto_category(cat, order)
        self.send(ENTER, wait=0.6)                     # categories -> modules
        want = mods.index(title)
        # QA-D9/UB-003 idiom mirrored from tw_helpers.move_to_index: keyed
        # one-step navigation — every press is followed by a condition-
        # based wait for the observed marker move — and a convergence
        # post-condition before Enter (never press Enter on an unconverged
        # selection; diagnostics carry the observed selection).
        for _ in range(40):
            # the selected module is the one immediately before its description
            if re.search(rf">\s+{re.escape(title)}\b", self.text):
                break
            prev_label = self.selected_label()
            self.send(DOWN, wait=0.15)
            end = time.monotonic() + 4.0
            while time.monotonic() < end:
                if self.selected_label() != prev_label:
                    break
                self._pump(0.15)
        else:
            raise AssertionError(
                f"module navigation to {title!r} did not converge "
                f"(selected={self.selected_label()!r} want_idx={want} "
                f"title={title!r} in {cat!r})")

        self.send(ENTER, wait=1.5)
        if title.encode() not in self.buf and not self.alive:
            raise AssertionError(f"{title}: app died on open")

    def back_to_centre(self, tries: int = 6):
        for _ in range(tries):
            if self.in_centre():
                return True
            self.esc()
        return self.in_centre()
