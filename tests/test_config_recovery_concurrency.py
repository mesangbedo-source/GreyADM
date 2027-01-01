"""PR-0015 recovery/resilience + concurrency coverage (categories 21, 22).

Host-registry contract under synthetic temporary homes: save/load round
trip, corrupted-registry fallback, 0600 permissions, and independence of
two concurrent "sessions" (separate tmp homes). No real config touched.
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import remote  # noqa: E402


def _patch_home(root: str):
    """Point the registry at a synthetic home; returns restore callable."""
    old = (remote.HOSTS_DIR, remote.HOSTS_PATH,
           remote.LEGACY_HOSTS_DIR, remote.LEGACY_HOSTS_PATH)
    remote.HOSTS_DIR = os.path.join(root, ".config", "greyadm")
    remote.HOSTS_PATH = os.path.join(remote.HOSTS_DIR, "hosts.json")
    remote.LEGACY_HOSTS_DIR = os.path.join(root, ".config", "stadmin")
    remote.LEGACY_HOSTS_PATH = os.path.join(remote.LEGACY_HOSTS_DIR, "hosts.json")

    def restore():
        (remote.HOSTS_DIR, remote.HOSTS_PATH,
         remote.LEGACY_HOSTS_DIR, remote.LEGACY_HOSTS_PATH) = old
    return restore


class RegistryTests(unittest.TestCase):
    def test_round_trip_and_permissions(self):
        with tempfile.TemporaryDirectory() as root:
            restore = _patch_home(root)
            try:
                cfg = {"active": "h1", "hosts": [{"name": "h1", "hostname": "x"}]}
                remote.save_hosts(cfg)
                self.assertEqual(remote.load_hosts(), cfg)
                mode = stat.S_IMODE(os.stat(remote.HOSTS_PATH).st_mode)
                self.assertEqual(mode, 0o600)
            finally:
                restore()

    def test_corrupted_registry_falls_back_to_default(self):
        with tempfile.TemporaryDirectory() as root:
            restore = _patch_home(root)
            try:
                os.makedirs(remote.HOSTS_DIR, exist_ok=True)
                with open(remote.HOSTS_PATH, "w") as f:
                    f.write("{not json")
                self.assertEqual(remote.load_hosts(),
                                 {"active": None, "hosts": []})
            finally:
                restore()

    def test_missing_registry_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as root:
            restore = _patch_home(root)
            try:
                self.assertEqual(remote.load_hosts(),
                                 {"active": None, "hosts": []})
            finally:
                restore()

    def test_sessions_isolated(self):
        """Two independent homes never see each other's writes."""
        with tempfile.TemporaryDirectory() as ra, \
                tempfile.TemporaryDirectory() as rb:
            restore_a = _patch_home(ra)
            try:
                remote.save_hosts({"active": None,
                                   "hosts": [{"name": "only-a"}]})
            finally:
                restore_a()
            restore_b = _patch_home(rb)
            try:
                self.assertEqual(remote.load_hosts(),
                                 {"active": None, "hosts": []})
                remote.save_hosts({"active": None,
                                   "hosts": [{"name": "only-b"}]})
            finally:
                restore_b()
            restore_a = _patch_home(ra)
            try:
                self.assertEqual([h["name"] for h in remote.load_hosts()["hosts"]],
                                 ["only-a"])
            finally:
                restore_a()

    def test_unsaved_mutation_does_not_persist(self):
        """Cancel path: mutating a loaded copy never touches the registry."""
        with tempfile.TemporaryDirectory() as root:
            restore = _patch_home(root)
            try:
                remote.save_hosts({"active": None, "hosts": []})
                cfg = remote.load_hosts()
                cfg["hosts"].append({"name": "cancelled"})  # never saved
                self.assertEqual(remote.load_hosts()["hosts"], [])
            finally:
                restore()


if __name__ == "__main__":
    unittest.main()