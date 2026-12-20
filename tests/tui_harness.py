"""Reusable PTY driver for testing the YaiST NCurses TUI.

Spawns the real application inside a pseudo-terminal and injects keystrokes
exactly as a user would, so behaviour is verified through the actual terminal
interface rather than by inspecting source code.

Usage:
    from tui_harness import TuiApp
    with TuiApp(["-m", "yaist"]) as app:
        app.wait_for("YaiST Control Centre")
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


class TuiApp:
    """A YaiST instance running in its own PTY."""

    def __init__(self, argv=None, cols=100, rows=30, env_extra=None, term="linux"):
        self.argv = argv or ["-m", "yaist"]
        self.cols, self.rows = cols, rows
        self.term = term
        self.env_extra = env_extra or {}
        self.log = []
        self.pid = None
        self.fd = None
        self.buf = ""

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
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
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
        return out

    def drain(self, timeout=0.6) -> str:
        """Consume pending output and return the whole screen so far."""
        self.read(timeout)
        return self.screen()

    def screen(self) -> str:
        """Render accumulated output as a plain-text screen."""
        text = strip_ansi("".join(self.log))
        lines = [ln.rstrip() for ln in text.split("\n")]
        return "\n".join(ln for ln in lines if ln.strip())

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
            if needle in self.screen():
                return True
            self.read(0.2)
        return False

    def has(self, needle: str) -> bool:
        return needle in self.screen()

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
