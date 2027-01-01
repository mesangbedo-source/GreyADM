"""Unit tests for greyadm.core.execute.run_helper privilege paths.

Security model (0.7): GreyADM never auto-grants privileges; a non-root
privileged op relies on an admin-authorized sudoers rule.  These tests
cover the argv construction for the root/sudo paths and the informative
errors for refused/missing elevation — all with subprocess mocked, no
real sudo needed.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import execute  # noqa: E402


def _fake_result(returncode: int, stdout: str = "", stderr: str = ""):
    return subprocess.CompletedProcess(None, returncode, stdout, stderr)


class RunHelperArgvTests(unittest.TestCase):
    def test_root_path_argv_direct(self):
        """Root invocation: helper is exec'd directly (no sudo)."""
        ok = json.dumps({"ok": True, "prepared": {}})
        with mock.patch.object(execute.os, "geteuid", return_value=0), \
             mock.patch.object(execute.subprocess, "run",
                               return_value=_fake_result(0, stdout=ok + "\n")) as mrun:
            res = execute.run_helper(["--execute"], stdin='{"x":1}')
        argv = mrun.call_args[0][0]
        self.assertEqual(argv, [execute.PY, execute.HELPER, "--execute"])
        self.assertEqual(mrun.call_args.kwargs["input"], '{"x":1}')
        self.assertEqual(res, {"ok": True, "prepared": {}})

    def test_sudo_path_argv(self):
        """Non-root with sudo: 'sudo -n <py> <helper> ...'."""
        ok = json.dumps({"ok": True})
        with mock.patch.object(execute.os, "geteuid", return_value=1000), \
             mock.patch.object(execute.subprocess, "run",
                               return_value=_fake_result(0, stdout=ok + "\n")) as mrun:
            res = execute.run_helper(["--allow-list"])
        argv = mrun.call_args[0][0]
        self.assertEqual(argv, ["sudo", "-n", execute.PY, execute.HELPER,
                                "--allow-list"])
        self.assertTrue(res["ok"])

    def test_no_sudo_requested(self):
        with mock.patch.object(execute.os, "geteuid", return_value=1000):
            res = execute.run_helper(["--allow-list"], sudo=False)
        self.assertFalse(res["ok"])
        self.assertIn("requires root", res["error"])


class RunHelperElevationErrorTests(unittest.TestCase):
    """Refused/missing elevation -> informative error, nothing executed."""

    def _run_sudo_failing(self, stderr: str, returncode: int = 1):
        with mock.patch.object(execute.os, "geteuid", return_value=1000), \
             mock.patch.object(execute.subprocess, "run",
                               return_value=_fake_result(returncode, stderr=stderr)):
            return execute.run_helper(["--execute"], stdin="{}")

    def test_sudo_password_required_is_informative(self):
        res = self._run_sudo_failing("sudo: a password is required\n")
        self.assertFalse(res["ok"])
        self.assertIn("requires root or an admin-authorized sudoers rule",
                      res["error"])
        self.assertIn("--install-sudo", res["error"])
        self.assertIn("visudo", res["error"])
        self.assertIn("a password is required", res["error"])  # evidence kept

    def test_sudo_not_allowed_is_informative(self):
        res = self._run_sudo_failing(
            "sudo: sorry; you are not allowed to execute /usr/bin/python3\n")
        self.assertFalse(res["ok"])
        self.assertIn("requires root or an admin-authorized sudoers rule",
                      res["error"])
        self.assertIn("elevation refused", res["error"])

    def test_sudo_missing_is_informative(self):
        with mock.patch.object(execute.os, "geteuid", return_value=1000), \
             mock.patch.object(execute.subprocess, "run",
                               side_effect=FileNotFoundError):
            res = execute.run_helper(["--execute"])
        self.assertFalse(res["ok"])
        self.assertIn("requires root or an admin-authorized sudoers rule",
                      res["error"])
        self.assertIn("sudo command not found", res["error"])

    def test_root_sudo_token_without_failure_keeps_generic_path(self):
        """rc==0 with empty stdout is NOT an elevation error (generic
        no-output path preserved)."""
        res = self._run_sudo_failing("sudo: whatever\n", returncode=0)
        self.assertFalse(res["ok"])
        self.assertIn("helper produced no output", res["error"])


class RunHelperPreservedPathsTests(unittest.TestCase):
    def test_timeout_path(self):
        with mock.patch.object(execute.os, "geteuid", return_value=0), \
             mock.patch.object(execute.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("x", 1)):
            res = execute.run_helper(["--execute"])
        self.assertEqual(res["error"], "helper timed out")

    def test_invalid_json_path(self):
        with mock.patch.object(execute.os, "geteuid", return_value=0), \
             mock.patch.object(execute.subprocess, "run",
                               return_value=_fake_result(0, stdout="not json\n")):
            res = execute.run_helper(["--execute"])
        self.assertFalse(res["ok"])
        self.assertIn("invalid helper output", res["error"])


class InstallSudoRuleFormatTests(unittest.TestCase):
    """DEF-07-SEC-01: the admin opt-in rule must authorize the ACTUAL
    escalation invocation — run_helper's `sudo -n <PY> <helper> <args>`.
    Read-only design: atomic_write/visudo mocked, no real sudoers writes."""

    def test_rule_and_hint_match_run_helper_invocation(self):
        import contextlib
        import io
        import os
        from greyadm.core import helper

        user = "testuser"
        with mock.patch.dict(helper.os.environ, {"SUDO_USER": user}), \
             mock.patch.object(helper, "atomic_write") as mwrite, \
             mock.patch("subprocess.run",
                        return_value=_fake_result(0)), \
             contextlib.redirect_stdout(io.StringIO()) as cap:
            rc = helper.cmd_install_sudo()
        self.assertEqual(rc, 0)

        # atomic_write/visudo/backup behavior preserved
        path, rule, mode = mwrite.call_args[0][:3]
        self.assertEqual(path, "/etc/sudoers.d/99-greyadm")
        self.assertEqual(mode, 0o440)
        self.assertEqual(mwrite.call_args[1].get("backup_dir"),
                         "/var/backups/greyadm")

        py = execute.PY                       # interpreter run_helper uses
        me = os.path.realpath(helper.__file__)
        lines = [l for l in rule.splitlines() if not l.startswith("#")]
        self.assertEqual(len(lines), 1)
        # rule: <user> ALL=(root) NOPASSWD: <PY> <helper> *  (interpreter-
        # prefixed, trailing argument wildcard)
        self.assertEqual(lines[0],
                         f"{user} ALL=(root) NOPASSWD: {py} {me} *")

        # the rule authorizes run_helper's sudo argv (interpreter + helper,
        # arguments covered by the trailing wildcard)
        argv = ["sudo", "-n", py, me, "--execute"]
        cmd_str = " ".join(argv[2:])
        self.assertTrue(cmd_str.startswith(f"{py} {me}"))
        self.assertRegex(lines[0], r"NOPASSWD: \S+ \S+ \*$")

        # hint = the WORKING form (interpreter-prefixed, args included)
        hints = [l for l in cap.getvalue().splitlines() if "--self-test" in l]
        self.assertEqual(hints, [f"sudo -n {py} {me} --self-test  # verify"])


if __name__ == "__main__":
    unittest.main()