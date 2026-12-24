"""Regression tests for greyadm.core.util.run.

Bug (2026-12): run() passed capture_output=True together with stdout=PIPE,
which raises ValueError("stdout and stderr arguments may not be used with
capture_output") on Python >= 3.10.1. Every interactive module listing
(apps/virtualisation, hardware, network, services, ...) crashed because
modules.base.run delegates to this function.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core.util import run  # noqa: E402


class UtilRunTest(unittest.TestCase):
    def test_plain_command_does_not_raise_and_captures(self):
        # Regression: previously ValueError due to capture_output + stdout.
        rc, out, err = run(["echo", "hi"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, "hi\n")
        self.assertEqual(err, "")

    def test_stderr_is_captured(self):
        rc, out, err = run(["sh", "-c", "echo oops 1>&2"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")
        self.assertIn("oops", err)

    def test_nonzero_exit_preserved(self):
        rc, _out, _err = run(["sh", "-c", "exit 3"])
        self.assertEqual(rc, 3)

    def test_missing_binary_returns_127(self):
        rc, out, err = run(["greyadm-no-such-binary-xyz"])
        self.assertEqual(rc, 127)
        self.assertEqual(out, "")
        self.assertIn("binary not found", err)

    def test_timeout_returns_124(self):
        rc, out, err = run(["sleep", "5"], timeout=1)
        self.assertEqual(rc, 124)
        self.assertEqual(out, "")
        self.assertIn("timeout", err)

    def test_input_text_is_passed_to_stdin(self):
        rc, out, _err = run(["cat"], input_text="hello\n")
        self.assertEqual(rc, 0)
        self.assertEqual(out, "hello\n")

    def test_stdout_file_receives_output(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "out.txt")
            rc, out, _err = run(["echo", "tofile"], stdout_file=path)
            self.assertEqual(rc, 0)
            self.assertEqual(out, "")
            with open(path) as f:
                self.assertEqual(f.read(), "tofile\n")

    def test_module_base_run_path(self):
        # Exact traceback path: modules/apps.py -> modules/base.py -> core/util.py
        from greyadm.modules.base import run as mod_run
        rc, out, _err = mod_run(["echo", "via-module"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, "via-module\n")


if __name__ == "__main__":
    unittest.main()