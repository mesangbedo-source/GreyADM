"""Committed pixel-capture harness for visual regression (PR-0014 §5.6/§12).

Renders the real GreyADM TUI in xterm on Xvfb (genuine terminal pixels:
colours, box-drawing glyphs, focus/cursor state), injects keys via GNU
screen, captures with ImageMagick and crops to the terminal window.

Process-lifecycle rules (THD-02): the harness ONLY ever terminates
processes it created itself (tracked PIDs / process groups) on an
instance-allocated Xvfb display. It never uses global process kills
(e.g. `pkill -x xterm`), so unrelated terminal sessions survive.
Capture acceptance (THD-03): `stuff_verify()` waits condition-based for
an expected screen marker and raises CaptureAcceptanceError on timeout,
so a screenshot of the wrong screen fails instead of being captured.
"""
from __future__ import annotations

import itertools
import os
import shutil
import subprocess
import time
from pathlib import Path

_DISPLAY_COUNTER = itertools.count(900)


class CaptureAcceptanceError(RuntimeError):
    """Raised when the expected screen marker never appears (THD-03)."""


def tools_present() -> bool:
    return all(shutil.which(t) for t in ("Xvfb", "xterm", "screen", "import"))


def _sh(cmd: str, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, shell=True, capture_output=True,
                          text=True, timeout=timeout)


def _q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def xvfb_screen_size(cols: int, rows: int, fs: int) -> tuple[int, int]:
    """VIS-06 capture-geometry fix: size the virtual screen so the xterm
    WINDOW (cols*charW + xterm padding) always fits inside it.

    A fixed 1920x1200 root let wide terminals (>= ~159 cols at fs 14) place
    their right-most columns outside the captured screen, clipping e.g. the
    control-centre top-right status in the PNG while the terminal buffer was
    correct. charW/charH follow DejaVu Sans Mono metrics at the requested
    point size; the margin covers xterm internal padding/borders.
    """
    char_w = max(1, round(fs * 6 / 7))
    char_h = max(1, round(fs * 12 / 7))
    return max(1920, cols * char_w + 64), max(1200, rows * char_h + 64)


class VisualSession:
    def __init__(self, cols: int, rows: int, name: str, fs: int = 14):
        self.cols, self.rows, self.name, self.fs = cols, rows, name, fs
        # Per-instance display isolation: concurrent captures never share a
        # root window, and stale viewers of OTHER sessions cannot union in.
        self.display = f":{next(_DISPLAY_COUNTER)}"
        self.xterm = None
        self.owned_xterm_pids: list[int] = []
        sw, sh = xvfb_screen_size(cols, rows, fs)
        self.screen_wh = (sw, sh)
        if not _sh(f"pgrep -f 'Xvfb {self.display}'").stdout.strip():
            _sh(f"Xvfb {self.display} -screen 0 {sw}x{sh}x24 "
                f">/dev/null 2>&1 &")
            time.sleep(1.0)

    def launch(self, src: Path):
        _sh(f"screen -S {self.name} -X quit 2>/dev/null; true")
        inner = (f"export PYTHONPATH={src} TERM=screen-256color LC_ALL=C.UTF-8;"
                 f" {sys_exec()} -m greyadm")
        _sh(f"screen -dmS {self.name} sh -c {_q(inner)}")
        time.sleep(0.5)
        self._attach()

    def _attach(self):
        # THD-02: terminate ONLY xterm processes this instance owns.
        for pid in self.owned_xterm_pids:
            try:
                os.killpg(os.getpgid(pid), 15)
            except Exception:
                pass
        self.owned_xterm_pids.clear()
        time.sleep(0.3)
        self.xterm = subprocess.Popen(
            f"xterm -display {self.display} -fa 'DejaVu Sans Mono' -fs {self.fs} "
            f"-geometry {self.cols}x{self.rows} -sl 0 -e screen -x {self.name}",
            shell=True, preexec_fn=os.setsid,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.owned_xterm_pids.append(self.xterm.pid)
        time.sleep(1.0)

    def stuff(self, keys: str, settle: float = 0.6):
        _sh(f"screen -S {self.name} -X stuff {_q(keys)}")
        time.sleep(settle)

    def stuff_verify(self, keys: str, marker: str, timeout: float = 8.0,
                     settle: float = 0.3) -> None:
        """Send keys, then wait condition-based for `marker` in the session's
        screen buffer. Raise CaptureAcceptanceError if it never appears
        (THD-03: never capture the wrong screen)."""
        self.stuff(keys, settle)
        deadline = time.time() + timeout
        while time.time() < deadline:
            _sh(f"screen -S {self.name} -X hardcopy /tmp/_hv_{self.name}.txt")
            try:
                text = Path(f"/tmp/_hv_{self.name}.txt").read_text(
                    encoding="utf-8", errors="ignore")
            except OSError:
                text = ""
            if marker in text:
                return
            time.sleep(0.4)
        raise CaptureAcceptanceError(
            f"marker {marker!r} not reached within {timeout}s")

    def capture(self, path: Path, stable_rounds: int = 2,
                timeout: float = 10.0) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        prev, same = None, 0
        deadline = time.time() + timeout
        while time.time() < deadline:
            _sh(f"import -window root -display {self.display} {path}")
            data = path.read_bytes()
            if data == prev:
                same += 1
                if same >= stable_rounds:
                    break
            else:
                same = 0
            prev = data
            time.sleep(0.5)
        _crop(path)
        return path

    def resize(self, cols: int, rows: int):
        if self.xterm:
            try:
                os.killpg(os.getpgid(self.xterm.pid), 15)
            except Exception:
                pass
            time.sleep(0.6)
        self.cols, self.rows = cols, rows
        sw, sh = xvfb_screen_size(cols, rows, self.fs)
        if (sw, sh) != self.screen_wh:
            # VIS-06: the virtual screen must grow with the terminal, else
            # the re-attached window again overflows the captured root.
            _sh(f"pkill -f 'Xvfb {self.display}' 2>/dev/null; true")
            time.sleep(0.4)
            _sh(f"Xvfb {self.display} -screen 0 {sw}x{sh}x24 "
                f">/dev/null 2>&1 &")
            time.sleep(0.8)
            self.screen_wh = (sw, sh)
        self._attach()
        time.sleep(0.8)

    def stop(self):
        _sh(f"screen -S {self.name} -X quit 2>/dev/null; true")
        for pid in self.owned_xterm_pids:
            try:
                os.killpg(os.getpgid(pid), 15)
            except Exception:
                pass
        self.owned_xterm_pids.clear()
        self.xterm = None


def sys_exec() -> str:
    import sys
    return sys.executable


def diff_ratio(a: Path, b: Path, tol: int = 16) -> float:
    """Fraction of pixels differing by more than `tol` per channel."""
    from PIL import Image
    ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    if ia.size != ib.size:
        return 1.0
    pa, pb, w, h = ia.load(), ib.load(), *ia.size
    diff = 0
    for y in range(h):
        for x in range(w):
            ca, cb = pa[x, y], pb[x, y]
            if max(abs(ca[i] - cb[i]) for i in range(3)) > tol:
                diff += 1
    return diff / float(w * h)


def _crop(path: Path):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    px, w, h = im.load(), *im.size
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            if px[x, y] != (0, 0, 0):
                minx, miny = min(minx, x), min(miny, y)
                maxx, maxy = max(maxx, x), max(maxy, y)
    if maxx >= 0:
        im.crop((minx, miny, maxx + 1, maxy + 1)).save(path)