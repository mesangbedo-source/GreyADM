"""Regression test for text_input cursor positioning.

Bug (0.2.7): text_input called curses.move(...), which does not exist as a
module-level function (AttributeError). Entering a kernel parameter in the
GRUB bootloader module crashed the application. Fix: stdscr.move(...).

Drives the widget through a pty: insertion, backspace deletion, Enter
accept and Esc cancel. Set STADMIN_SRC to point at a source tree; the test
fails against the pre-fix code with AttributeError.
"""
from __future__ import annotations

import os
import pty
import sys
import tempfile
import time
import unittest

SCRIPT = r"""
import os, sys, curses
sys.path.insert(0, os.environ["STADMIN_SRC"])
from stadmin.modules.base import text_input

def main(s):
    r1 = text_input(s, "Prompt1:", False)
    r2 = text_input(s, "Prompt2:", True, "secret-default")
    with open(os.environ["RESULT_FILE"], "w") as f:
        f.write(repr((r1, r2)))

curses.wrapper(main)
"""


class TextInputTest(unittest.TestCase):
    def test_insert_delete_accept_cancel(self):
        src = os.environ.get("STADMIN_SRC",
                             os.path.join(os.path.dirname(__file__), "..", "src"))
        with tempfile.TemporaryDirectory() as td:
            result_file = os.path.join(td, "r.txt")
            env = dict(os.environ, STADMIN_SRC=src, RESULT_FILE=result_file,
                       TERM="xterm")
            pid, fd = pty.fork()
            if pid == 0:
                os.execvpe(sys.executable, [sys.executable, "-c", SCRIPT], env)
                os._exit(127)
            time.sleep(1.2)          # let curses start and draw prompt 1
            os.write(fd, b"ab")      # insert
            time.sleep(0.25)
            os.write(fd, b"\x7f")    # backspace: delete 'b'
            time.sleep(0.25)
            os.write(fd, b"c\r")     # insert 'c' + Enter -> accept "ac"
            time.sleep(0.6)
            os.write(fd, b"\x1b")    # Esc on prompt 2 -> cancel
            time.sleep(1.0)
            buf = b""
            deadline = time.time() + 5
            while time.time() < deadline:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                buf += chunk
            os.waitpid(pid, 0)
            os.close(fd)
            self.assertTrue(os.path.exists(result_file),
                            f"app did not finish; output: {buf[:200]!r}")
            with open(result_file) as f:
                val = eval(f.read())  # noqa: S307 - test fixture repr
            self.assertEqual(val, ("ac", None))


if __name__ == "__main__":
    unittest.main()