"""Tests for SSH host registry, remote command construction and the
host-aware run() wrapper."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import remote  # noqa: E402
from greyadm.modules import base  # noqa: E402

REAL_HOSTS_DIR = remote.HOSTS_DIR
REAL_HOSTS_PATH = remote.HOSTS_PATH


def _isolate(td):
    remote.HOSTS_DIR = os.path.join(td, "cfg")
    remote.HOSTS_PATH = os.path.join(remote.HOSTS_DIR, "hosts.json")
    remote.LEGACY_HOSTS_DIR = os.path.join(td, "legacy-cfg")
    remote.LEGACY_HOSTS_PATH = os.path.join(remote.LEGACY_HOSTS_DIR, "hosts.json")


def _restore():
    remote.HOSTS_DIR = REAL_HOSTS_DIR
    remote.HOSTS_PATH = REAL_HOSTS_PATH


class HostsRegistryTest(unittest.TestCase):
    def test_roundtrip_and_permissions(self):
        with tempfile.TemporaryDirectory() as td:
            _isolate(td)
            try:
                remote.save_hosts({"active": "contabo", "hosts": [
                    {"name": "contabo", "hostname": "203.0.113.10", "port": 2222,
                     "username": "admin", "key": "~/.ssh/id_ed25519"}]})
                self.assertEqual(os.stat(remote.HOSTS_PATH).st_mode & 0o777, 0o600)
                cfg = remote.load_hosts()
                h = remote.active_host(cfg)
                self.assertEqual(h["hostname"], "203.0.113.10")
                self.assertEqual(remote.host_label(h), "contabo (admin@203.0.113.10:2222)")
            finally:
                _restore()

    def test_missing_file_empty(self):
        with tempfile.TemporaryDirectory() as td:
            _isolate(td)
            try:
                cfg = remote.load_hosts()
                self.assertEqual(cfg, {"active": None, "hosts": []})
                self.assertIsNone(remote.active_host(cfg))
                self.assertEqual(remote.host_label(None), "Local")
            finally:
                _restore()

    def test_no_host_hardcoded(self):
        with tempfile.TemporaryDirectory() as td:
            _isolate(td)
            try:
                self.assertEqual(remote.load_hosts(), {"active": None, "hosts": []})
            finally:
                _restore()


class SshArgvTest(unittest.TestCase):
    HOST = {"name": "h", "hostname": "example.org", "port": 2222,
            "username": "admin", "key": "~/.ssh/id_ed25519"}

    def test_construction(self):
        argv = remote.ssh_argv(self.HOST, ["lscpu"])
        self.assertEqual(argv[0], "ssh")
        self.assertIn("-p", argv)
        self.assertEqual(argv[argv.index("-p") + 1], "2222")
        self.assertIn("-i", argv)
        self.assertIn("IdentitiesOnly=yes", argv)
        self.assertIn("admin@example.org", argv)
        self.assertEqual(argv[argv.index("--") + 1:], ["lscpu"])

    def test_verification_not_disabled(self):
        argv = remote.ssh_argv(self.HOST, ["true"])
        self.assertFalse(any("StrictHostKeyChecking" in a for a in argv))

    def test_batch_flag(self):
        argv = remote.ssh_argv(self.HOST, ["true"], batch=True)
        self.assertIn("BatchMode=yes", argv)
        argv2 = remote.ssh_argv(self.HOST, ["true"], batch=False)
        self.assertNotIn("BatchMode=yes", argv2)

    def test_no_key_no_username(self):
        argv = remote.ssh_argv({"hostname": "host.example", "port": 22},
                               ["uname", "-r"])
        self.assertNotIn("-i", argv)
        self.assertIn("host.example", argv)


class HostAwareRunTest(unittest.TestCase):
    def test_run_wraps_in_ssh_when_host_active(self):
        captured = {}

        def fake_run(argv, timeout=20, input_text=None, **kw):
            captured["argv"] = argv
            return 0, "out", ""

        import greyadm.core.util as util
        real = util.run
        util.run = fake_run
        try:
            base.set_active_host({"name": "h", "hostname": "example.org",
                                  "port": 22, "username": "u"})
            rc, out, err = base.run(["lscpu"])
            self.assertEqual(rc, 0)
            self.assertEqual(captured["argv"][0], "ssh")
            self.assertIn("u@example.org", captured["argv"])
            self.assertEqual(captured["argv"][-1], "lscpu")
        finally:
            util.run = real
            base.set_active_host(None)

    def test_run_local_when_no_host(self):
        captured = {}

        def fake_run(argv, timeout=20, input_text=None, **kw):
            captured["argv"] = argv
            return 0, "out", ""

        import greyadm.core.util as util
        real = util.run
        util.run = fake_run
        try:
            base.set_active_host(None)
            base.run(["hostnamectl"])
            self.assertEqual(captured["argv"], ["hostnamectl"])
        finally:
            util.run = real


class TestConnectionTest(unittest.TestCase):
    def test_unreachable_host_reports_error(self):
        host = {"name": "dead", "hostname": "127.0.0.1", "port": 1,
                "username": "nobody", "key": ""}
        ok, lines = remote.test_connection(host)
        self.assertFalse(ok)
        self.assertTrue(any("ERROR" in ln for ln in lines))


if __name__ == "__main__":
    unittest.main()