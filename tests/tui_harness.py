"""Reusable PTY driver for testing the GreyADM NCurses TUI.

Spawns the real application inside a pseudo-terminal and injects keystrokes
exactly as a user would, so behaviour is verified through the actual terminal
interface rather than by inspecting source code.

Usage:
    from tui_harness import TuiApp
    with TuiApp(["-m", "greyadm"]) as app:
        app.wait_for("GreyADM Control Centre")
        app.send("j")                      # move down
        app.wait_for("Storage")
"""
from __future__ import annotations

import os
import pty
import re
import select
import sys
import time

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")

# C0/C1 and escape sequences we never expect to see verbatim in assertions.
_ANSI = re.compile(
    r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"   # OSC
    r"|\x1b[\[\(][0-9;?]*[ -/]*[@-~]"       # CSI / charset
    r"|\x1b[>=78MDc]"                       # other escapes
    r"|\x1b"
)


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text).replace("\r\n", "\n")


_CSI = re.compile(r"\x1b\[([0-9;?]*)([@-~])")
_OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_OTHER = re.compile(r"\x1b[>=78MDc(B0]|\x1b")


class Screen:
    """Minimal VT100 screen buffer: tracks cursor placement so that
    cursor-positioned curses output becomes a readable text grid."""

    def __init__(self, rows=30, cols=100):
        self.rows, self.cols = rows, cols
        self.buf = [[" "] * cols for _ in range(rows)]
        self.cy = self.cx = 0

    def resize(self, rows, cols):
        self.rows, self.cols = rows, cols
        self.buf = [[" "] * cols for _ in range(rows)]
        self.cy = self.cx = 0

    def feed(self, data: str):
        i = 0
        n = len(data)
        while i < n:
            ch = data[i]
            if ch == "\x1b":
                m = _OSC.match(data, i)
                if m:
                    i = m.end()
                    continue
                m = _CSI.match(data, i)
                if m:
                    self._csi(m.group(1), m.group(2))
                    i = m.end()
                    continue
                m = _OTHER.match(data, i)
                if m:
                    i = m.end()
                    continue
                i += 1
                continue
            if ch == "\r":
                self.cx = 0
                i += 1
                continue
            if ch == "\n":
                self.cy += 1
                if self.cy >= self.rows:
                    self.cy = self.rows - 1
                i += 1
                continue
            if ch == "\b":
                self.cx = max(0, self.cx - 1)
                i += 1
                continue
            if " " <= ch <= "~" or ord(ch) > 127:
                if 0 <= self.cy < self.rows and 0 <= self.cx < self.cols:
                    self.buf[self.cy][self.cx] = ch
                self.cx += 1
                if self.cx >= self.cols:
                    self.cx = self.cols - 1
            i += 1

    def _csi(self, params: str, final: str):
        nums = [int(p) for p in params.split(";") if p.isdigit()]
        if final == "H" or final == "f":
            r = (nums[0] - 1) if len(nums) >= 1 and nums[0] > 0 else 0
            c = (nums[1] - 1) if len(nums) >= 2 and nums[1] > 0 else 0
            self.cy = max(0, min(self.rows - 1, r))
            self.cx = max(0, min(self.cols - 1, c))
        elif final == "J":
            mode = nums[0] if nums else 0
            if mode == 2 or mode == 3:
                self.buf = [[" "] * self.cols for _ in range(self.rows)]
            elif mode == 0:
                for c in range(self.cx, self.cols):
                    self.buf[self.cy][c] = " "
                for r in range(self.cy + 1, self.rows):
                    self.buf[r] = [" "] * self.cols
        elif final == "K":
            for c in range(self.cx, self.cols):
                self.buf[self.cy][c] = " "
        elif final == "A":
            self.cy = max(0, self.cy - (nums[0] if nums else 1))
        elif final == "B":
            self.cy = min(self.rows - 1, self.cy + (nums[0] if nums else 1))
        elif final == "C":
            self.cx = min(self.cols - 1, self.cx + (nums[0] if nums else 1))
        elif final == "D":
            self.cx = max(0, self.cx - (nums[0] if nums else 1))
        # SGR (m), scroll regions, mode set/reset: ignored for text capture

    def text(self) -> str:
        return "\n".join("".join(row).rstrip() for row in self.buf)

    def lines(self) -> list[str]:
        return [l for l in self.text().split("\n") if l.strip()]


class TuiApp:
    """A GreyADM instance running in its own PTY."""

    def __init__(self, argv=None, cols=100, rows=30, env_extra=None, term="linux"):
        self.argv = argv or ["-m", "greyadm"]
        self.cols, self.rows = cols, rows
        self.term = term
        self.env_extra = env_extra or {}
        self.log = []
        self.pid = None
        self.fd = None
        self.buf = ""
        self.scr = Screen(rows, cols)

    # -- lifecycle ------------------------------------------------------
    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def start(self):
        env = dict(os.environ)
        env.update({"PYTHONPATH": SRC, "TERM": self.term,
                    "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"})
        env.update(self.env_extra)
        # Phase-8b executable discipline: GREYADM_E2E_LAUNCH (e.g.
        # /usr/bin/greyadm) runs the INSTALLED package instead of the source
        # checkout; the launcher sets its own PYTHONPATH.
        launch = os.environ.get("GREYADM_E2E_LAUNCH")
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                if launch:
                    env.pop("PYTHONPATH", None)
                    os.execvpe(launch, [launch], env)
                os.execvpe(sys.executable, [sys.executable] + self.argv, env)
            except Exception:
                os._exit(127)
        self._winsize()
        time.sleep(0.6)
        self.drain()
        return self

    def _winsize(self):
        import fcntl
        import struct
        import termios
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ,
                    struct.pack("HHHH", self.rows, self.cols, 0, 0))

    def resize(self, cols, rows):
        import fcntl
        import struct
        import termios
        self.cols, self.rows = cols, rows
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ,
                    struct.pack("HHHH", rows, cols, 0, 0))
        self.scr.resize(rows, cols)
        self.drain()

    # -- I/O --------------------------------------------------------------
    def read(self, timeout=0.4) -> str:
        out = ""
        deadline = time.time() + timeout
        while time.time() < deadline:
            r, _, _ = select.select([self.fd], [], [], 0.1)
            if not r:
                continue
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                break
            if not data:
                break
            out += data.decode("utf-8", "replace")
        self.log.append(out)
        if out:
            self.scr.feed(out)
        return out

    def drain(self, timeout=0.6) -> str:
        """Consume pending output and return the whole screen so far."""
        self.read(timeout)
        return self.screen()

    def screen(self) -> str:
        """Render accumulated output as a plain-text screen."""
        return self.scr.text()

    def visible_lines(self) -> list[str]:
        return self.scr.lines()

    # -- menu helpers ------------------------------------------------------
    def menu_items(self) -> list[str]:
        """Labels of the menu rows currently on screen."""
        out = []
        for ln in self.scr.lines():
            if not ln.startswith("│"):
                continue
            row = ln[1:].strip()
            if not row or row == "│" or "move" in row:
                continue
            row = re.sub(r"^[>]\s*", "", row).strip()
            row = re.sub(r"\s*│\s*$", "", row).strip()
            if row:
                out.append(row)
        return out

    def menu_title(self) -> str:
        m = re.search(r"┌─\s*(.+?)\s*─+┐", self.screen())
        if m:
            return m.group(1).strip()
        m = re.search(r"┌─\s*(.+?)┐", self.screen())
        return m.group(1).strip() if m else ""

    def selected_label(self) -> str:
        """The menu row currently marked with '>'."""
        for ln in self.scr.lines():
            if ln.startswith("│ >") or ln.startswith("│>"):
                row = re.sub(r"^│\s*>\s*", "", ln).strip()
                return re.sub(r"\s*│\s*$", "", row).strip()
        return ""

    def goto_item(self, label: str, max_steps=60) -> bool:
        """Move the cursor onto the row whose text starts with `label`."""
        # Wait for the menu to be rendered before matching anything.
        deadline = time.time() + 8
        while not self.menu_items() and time.time() < deadline:
            self.read(0.2)
        for _ in range(max_steps):
            if self.selected_label().startswith(label):
                return True
            cur = self.selected_label()
            labels = self.menu_items()
            try:
                ci = next(i for i, l in enumerate(labels) if l == cur)
                ti = next(i for i, l in enumerate(labels) if l.startswith(label))
            except StopIteration:
                return False
            self.send(DOWN if ti > ci else UP)
        return self.selected_label().startswith(label)

    def choose(self, label: str) -> bool:
        """Navigate to a menu row and press Enter."""
        if not self.goto_item(label):
            return False
        self.send(ENTER)
        return True

    def escape_to(self, needle: str, tries=8) -> bool:
        """Press Esc until `needle` reappears on screen."""
        for _ in range(tries):
            if self.has(needle):
                return True
            self.send(ESC)
        return self.has(needle)

    def send(self, keys: str):
        """Inject a keystroke string (e.g. '\\x1b[B' for Down)."""
        os.write(self.fd, keys.encode("utf-8"))
        return self.drain()

    def send_keys(self, *keys):
        for k in keys:
            self.send(k)

    # -- assertions -------------------------------------------------------
    def wait_for(self, needle: str, timeout=5.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.has(needle):
                return True
            self.read(0.2)
        return self.has(needle)

    def has(self, needle: str) -> bool:
        """Presence check over the rendered screen AND the raw transcript.

        ncurses repaints incrementally, so a cell drawn on an earlier frame may
        not be re-sent; the raw transcript is the reliable source for whether
        something was ever displayed.
        """
        if needle in self.screen():
            return True
        return needle in strip_ansi("".join(self.log))

    def alive(self) -> bool:
        try:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid == 0:
                return True
            self._exit_status = os.waitstatus_to_exitcode(status)
            return False
        except (ChildProcessError, OSError):
            return False

    def wait_closed(self, timeout=5.0) -> bool:
        """True once the child has exited cleanly."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self.alive():
                return True
            self.read(0.1)
        return False

    @property
    def exit_status(self):
        return getattr(self, "_exit_status", None)

    def close(self):
        if self.fd is None:
            return
        try:
            os.write(self.fd, b"\x11")          # Ctrl-Q: hard quit fallback
        except OSError:
            pass
        time.sleep(0.2)
        try:
            os.close(self.fd)
        except OSError:
            pass
        try:
            os.kill(self.pid, 9)
            os.waitpid(self.pid, 0)
        except (OSError, ChildProcessError):
            pass
        self.fd = None


# Key constants
UP, DOWN, LEFT, RIGHT = "\x1b[A", "\x1b[B", "\x1b[D", "\x1b[C"
ENTER, ESC, TAB, SHIFT_TAB = "\r", "\x1b", "\t", "\x1b[Z"
CTRL_Q = "\x11"
PGDN, PGUP = "\x1b[6~", "\x1b[5~"
HOME, END = "\x1b[1~", "\x1b[4~"
