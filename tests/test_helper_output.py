"""Unit tests for helper stdout capture (read-only ops can return data).

Uses only trivial local commands (echo/tr) and hand-built Prepared objects —
no registry mutation, no root, no disk.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from yaist.core import helper  # noqa: E402
from yaist.core.ops import Cmd, FileEdit, Pipeline, Prepared  # noqa: E402


class RunCmdTests(unittest.TestCase):
    def test_stdout_captured(self):
        ok, err, out = helper._run_cmd(Cmd(["echo", "hi"]))
        self.assertTrue(ok)
        self.assertEqual(err, "")
        self.assertEqual(out.strip(), "hi")

    def test_stderr_and_exit_code(self):
        ok, err, out = helper._run_cmd(
            Cmd(["sh", "-c", "echo oops >&2; exit 3"]))
        self.assertFalse(ok)
        self.assertIn("exit 3", err)
        self.assertIn("oops", err)

    def test_stdout_file_means_no_captured_stdout(self):
        with tempfile.NamedTemporaryFile("r+", suffix=".txt", delete=False) as f:
            path = f.name
        try:
            ok, err, out = helper._run_cmd(Cmd(["echo", "tofile"],
                                               stdout_file=path))
            self.assertTrue(ok)
            self.assertEqual(out, "")
            with open(path) as fh:
                self.assertEqual(fh.read().strip(), "tofile")
        finally:
            os.unlink(path)

    def test_missing_binary(self):
        ok, err, out = helper._run_cmd(Cmd(["yaist-definitely-not-a-binary"]))
        self.assertFalse(ok)
        self.assertIn("not found", err)
        self.assertEqual(out, "")

    def test_stdin_string_is_fed_as_input(self):
        # Cmd.stdin carries literal data (e.g. a passphrase for
        # cryptsetup --key-file -); it must reach the child's stdin.
        ok, err, out = helper._run_cmd(Cmd(["cat"], stdin="passphrase-123"))
        self.assertTrue(ok)
        self.assertEqual(out, "passphrase-123")

    def test_stdin_file_takes_precedence(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".key", delete=False) as f:
            f.write("from-file")
            path = f.name
        try:
            ok, err, out = helper._run_cmd(
                Cmd(["cat"], stdin="ignored", stdin_file=path))
            self.assertTrue(ok)
            self.assertEqual(out, "from-file")
        finally:
            os.unlink(path)


class RunPipelineTests(unittest.TestCase):
    def test_last_stage_stdout(self):
        pl = Pipeline(cmds=[Cmd(["echo", "ab"]), Cmd(["tr", "a-z", "A-Z"])])
        ok, err, out = helper._run_pipeline(pl)
        self.assertTrue(ok)
        self.assertEqual(out.strip(), "AB")

    def test_failure_reports_stage(self):
        pl = Pipeline(cmds=[Cmd(["sh", "-c", "exit 7"])])
        ok, err, out = helper._run_pipeline(pl)
        self.assertFalse(ok)
        self.assertIn("exit 7", err)
        self.assertEqual(out, "")


class ExecuteStepStdoutTests(unittest.TestCase):
    def test_result_carries_stdout(self):
        prep = Prepared("test_op", {}, "test", [Cmd(["echo", "payload"])])
        results = helper._execute_step(0, prep)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["ok"])
        self.assertIn("payload", results[0].get("stdout", ""))

    def test_no_stdout_key_when_empty(self):
        # FileEdit-only step: nothing to capture, key must be absent.
        with tempfile.TemporaryDirectory() as d:
            target = os.path.join(d, "f.txt")
            prep = Prepared("test_op", {}, "test",
                            [FileEdit(path=target, content=b"x", mode=0o600,
                                      backup=False)])
            results = helper._execute_step(0, prep)
            self.assertTrue(results[0]["ok"])
            self.assertNotIn("stdout", results[0])


if __name__ == "__main__":
    unittest.main()
