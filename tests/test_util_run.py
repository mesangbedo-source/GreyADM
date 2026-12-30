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
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core.util import run  # noqa: E402
from greyadm.core import util as utilmod  # noqa: E402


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


class HaveTest(unittest.TestCase):
    """have(): session PATH first, then standard sbin dirs; cached (OE-1/D1).

    Unique fake binary names per test: results are cached per name.
    """

    def test_falls_back_to_sbin_dirs_when_not_on_path(self):
        # /usr/sbin hit: probing stops there (any() short-circuits)
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(utilmod.os, "access", return_value=True) as acc:
            self.assertTrue(utilmod.have("greyadm-fake-sbin-tool"))
        probed = [c.args[0] for c in acc.call_args_list]
        self.assertEqual(probed, ["/usr/sbin/greyadm-fake-sbin-tool"])

    def test_sbin_fallback_reaches_sbin_dir(self):
        # /usr/sbin miss -> /sbin probe happens (openSUSE btrfs case, OE-1)
        def acc(path, mode):
            return path == "/sbin/greyadm-fake-sbin2-tool"
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(utilmod.os, "access", side_effect=acc):
            self.assertTrue(utilmod.have("greyadm-fake-sbin2-tool"))

    def test_path_hit_short_circuits_sbin_probe(self):
        with mock.patch.object(utilmod.shutil, "which",
                               return_value="/usr/bin/greyadm-fake-path-tool"), \
             mock.patch.object(utilmod.os, "access") as acc:
            self.assertTrue(utilmod.have("greyadm-fake-path-tool"))
        acc.assert_not_called()  # no sbin probing once PATH yields the tool

    def test_absent_everywhere_is_false(self):
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(utilmod.os, "access", return_value=False):
            self.assertFalse(utilmod.have("greyadm-fake-missing-tool"))

    def test_results_are_cached(self):
        with mock.patch.object(utilmod.shutil, "which",
                               return_value=None) as w, \
             mock.patch.object(utilmod.os, "access", return_value=False):
            utilmod.have("greyadm-fake-cached-tool")
            utilmod.have("greyadm-fake-cached-tool")
        self.assertEqual(w.call_count, 1)

    def test_module_and_probe_base_delegate_to_util(self):
        from greyadm.modules.base import have as base_have
        from greyadm.probes.base import have as probe_have
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(utilmod.os, "access", return_value=True):
            self.assertTrue(base_have("greyadm-fake-delegate-tool"))
            self.assertTrue(probe_have("greyadm-fake-delegate-tool2"))


class HaveAnyTest(unittest.TestCase):
    """have_any(): first available name among candidates, '' when none
    (TW-002 resolver; sbin-aware via have()). Unique fake names per test:
    have() results are cached per name."""

    def _which(self, present):
        return lambda b: "/usr/bin/" + b if b in present else None

    def test_first_available_wins_preference_order(self):
        with mock.patch.object(utilmod.shutil, "which",
                               side_effect=self._which({"greyadm-any1-b"})), \
             mock.patch.object(utilmod.os, "access", return_value=False):
            self.assertEqual(
                utilmod.have_any("greyadm-any1-a", "greyadm-any1-b"),
                "greyadm-any1-b")

    def test_earlier_name_short_circuits(self):
        with mock.patch.object(utilmod.shutil, "which",
                               side_effect=self._which({"greyadm-any2-a",
                                                        "greyadm-any2-b"})), \
             mock.patch.object(utilmod.os, "access", return_value=False):
            self.assertEqual(
                utilmod.have_any("greyadm-any2-a", "greyadm-any2-b"),
                "greyadm-any2-a")

    def test_sbin_hit_counts_as_available(self):
        # /usr/sbin hit — the openSUSE grub2-* case (TW-002): which misses,
        # the sbin probe yields the tool.
        def acc(path, mode):
            return path == "/usr/sbin/greyadm-any3-s"
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(utilmod.os, "access", side_effect=acc):
            self.assertEqual(
                utilmod.have_any("greyadm-any3-m", "greyadm-any3-s"),
                "greyadm-any3-s")

    def test_none_available_returns_empty_string(self):
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(utilmod.os, "access", return_value=False):
            self.assertEqual(
                utilmod.have_any("greyadm-any4-x", "greyadm-any4-y"), "")


class ResolveTest(unittest.TestCase):
    """resolve_binary(): PATH first, then sbin dirs; absolute passthrough;
    bare name when unresolvable (OE-5). Unique fake names per test."""

    def test_usrsbin_hit(self):
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(utilmod.os, "access", return_value=True) as acc:
            self.assertEqual(utilmod.resolve_binary("greyadm-res-a"),
                             "/usr/sbin/greyadm-res-a")
        self.assertEqual(acc.call_count, 1)  # first hit wins

    def test_sbin_hit_after_usrsbin_miss(self):
        def acc(path, mode):
            return path == "/sbin/greyadm-res-b"
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(utilmod.os, "access", side_effect=acc):
            self.assertEqual(utilmod.resolve_binary("greyadm-res-b"),
                             "/sbin/greyadm-res-b")

    def test_path_hit_short_circuits_sbin(self):
        with mock.patch.object(utilmod.shutil, "which",
                               return_value="/usr/bin/greyadm-res-p"), \
             mock.patch.object(utilmod.os, "access") as acc:
            self.assertEqual(utilmod.resolve_binary("greyadm-res-p"),
                             "/usr/bin/greyadm-res-p")
        acc.assert_not_called()

    def test_absolute_path_passthrough(self):
        with mock.patch.object(utilmod.shutil, "which") as w, \
             mock.patch.object(utilmod.os, "access") as acc:
            self.assertEqual(utilmod.resolve_binary("/usr/bin/greyadm-abs"),
                             "/usr/bin/greyadm-abs")
        w.assert_not_called()
        acc.assert_not_called()

    def test_unresolvable_returns_bare_name(self):
        with mock.patch.object(utilmod.shutil, "which", return_value=None), \
             mock.patch.object(utilmod.os, "access", return_value=False):
            self.assertEqual(utilmod.resolve_binary("greyadm-res-missing"),
                             "greyadm-res-missing")


class RunResolutionTest(unittest.TestCase):
    """run() resolves argv[0] like have()/resolve_binary (OE-5); child env
    untouched; unresolvable stays graceful (127 / False + reason)."""

    def test_util_run_executes_resolved_binary(self):
        with mock.patch.object(utilmod.shutil, "which", return_value="/bin/echo"):
            rc, out, _err = run(["greyadm-res-exec", "hi"])
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "hi")

    def test_util_run_absolute_passthrough(self):
        rc, out, _err = run(["/bin/echo", "abs"])
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "abs")

    def test_util_run_unresolvable_graceful_127(self):
        rc, _out, err = run(["greyadm-res-no-such-tool-xyz"])
        self.assertEqual(rc, 127)
        self.assertIn("binary not found", err)

    def test_probe_run_resolves_and_is_graceful(self):
        from greyadm.probes import base as pbase
        with mock.patch.object(utilmod.shutil, "which", return_value="/bin/echo"):
            ok, out, _err = pbase.run(["greyadm-probe-res-exec", "x"])
        self.assertTrue(ok)
        self.assertEqual(out.strip(), "x")
        ok, _out, err = pbase.run(["greyadm-probe-res-no-such-tool-xyz"])
        self.assertFalse(ok)
        self.assertIn("binary not found", err)


if __name__ == "__main__":
    unittest.main()