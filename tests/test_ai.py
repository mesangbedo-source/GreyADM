"""Tests for the AI-assisted administration layer (0.2.8).

Pure-logic coverage: config round-trip, ops allow-list extraction,
kernel releases parsing, module registration.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from stadmin.core import ai  # noqa: E402
from stadmin.modules import categories, get, load_all  # noqa: E402
from stadmin.modules.ai_kernel import latest_per_series, parse_releases  # noqa: E402


class ConfigTest(unittest.TestCase):
    def test_roundtrip_and_permissions(self):
        with tempfile.TemporaryDirectory() as td:
            ai.CONFIG_DIR = os.path.join(td, "cfg")
            ai.CONFIG_PATH = os.path.join(ai.CONFIG_DIR, "ai.json")
            try:
                ai.save_config({"base_url": "http://example:1/v1",
                                "model": "m1", "api_key": "secret"})
                self.assertEqual(os.stat(ai.CONFIG_PATH).st_mode & 0o777, 0o600)
                cfg = ai.load_config()
                self.assertEqual(cfg["base_url"], "http://example:1/v1")
                self.assertEqual(cfg["model"], "m1")
            finally:
                ai.CONFIG_DIR = os.path.join(os.path.expanduser("~"),
                                             ".config", "stadmin")
                ai.CONFIG_PATH = os.path.join(ai.CONFIG_DIR, "ai.json")

    def test_no_hardcoded_endpoint(self):
        # load_config on an empty/missing file must not invent an endpoint
        with tempfile.TemporaryDirectory() as td:
            ai.CONFIG_DIR = td
            ai.CONFIG_PATH = os.path.join(td, "missing.json")
            try:
                self.assertEqual(ai.load_config(), {})
            finally:
                ai.CONFIG_DIR = os.path.join(os.path.expanduser("~"),
                                             ".config", "stadmin")
                ai.CONFIG_PATH = os.path.join(ai.CONFIG_DIR, "ai.json")


class ExtractOpsTest(unittest.TestCase):
    def test_valid_and_rejected(self):
        text = ('Sure! ```json\n{"ops": [{"op": "apt_update", "args": {}}, '
                '{"op": "rm_rf_everything", "args": {}}, '
                '{"op": "apt_upgrade", "args": {"packages": "curl"}}]}\n```')
        ops, rejected = ai.extract_ops(text)
        self.assertEqual([o["op"] for o in ops], ["apt_update", "apt_upgrade"])
        self.assertEqual(len(rejected), 1)
        self.assertIn("allow-list", rejected[0])

    def test_bare_json(self):
        ops, rejected = ai.extract_ops('{"ops": [{"op": "apt_repair", "args": {}}]}')
        self.assertEqual([o["op"] for o in ops], ["apt_repair"])
        self.assertEqual(rejected, [])

    def test_no_json(self):
        ops, rejected = ai.extract_ops("I cannot help with that.")
        self.assertEqual(ops, [])
        self.assertTrue(rejected)

    def test_bad_args_rejected(self):
        ops, rejected = ai.extract_ops('{"ops": [{"op": "apt_install", "args": "curl"}]}')
        self.assertEqual(ops, [])
        self.assertEqual(len(rejected), 1)


class ReleasesParseTest(unittest.TestCase):
    FIXTURE = {"releases": [
        {"moniker": "mainline", "version": "7.4-rc7", "iseol": False,
         "released": {"isodate": "2026-12-13"}, "source": "https://git.kernel.org/t/x"},
        {"moniker": "longterm", "version": "6.6.60", "iseol": False,
         "released": {"isodate": "2026-11-01"}, "source": "https://cdn/x"},
        {"moniker": "linuxstable", "version": "6.12.55", "iseol": False,
         "released": {"isodate": "2026-12-01"}, "source": "https://cdn/y"},
        {"moniker": "old", "version": "4.4.300", "iseol": True,
         "released": {"isodate": "2018-01-01"}, "source": "https://cdn/z"},
    ]}

    def test_parse_skips_eol(self):
        rel = parse_releases(self.FIXTURE)
        self.assertEqual([r["version"] for r in rel],
                         ["7.4-rc7", "6.6.60", "6.12.55"])

    def test_latest_per_series(self):
        series = latest_per_series(parse_releases(self.FIXTURE))
        versions = [r["version"] for r in series]
        self.assertIn("6.6.60", versions)
        self.assertIn("6.12.55", versions)
        self.assertIn("7.4-rc7", versions)

    def test_no_version_hardcoded_in_module(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "src",
                                "stadmin", "modules", "ai_kernel.py")).read()
        # no literal kernel version like "6.x.y" baked into the source
        import re
        self.assertIsNone(re.search(r'"6\.\d+\.\d+"', src))


class RegistrationTest(unittest.TestCase):
    def test_ai_category_and_modules(self):
        load_all()
        self.assertIn("Artificial Intelligence", categories())
        self.assertEqual(categories()[-1], "Artificial Intelligence")
        for key, title in [("ai_updates", "Software Updates"),
                           ("ai_kernel", "Kernel Management"),
                           ("ai_deps", "Dependency Resolution"),
                           ("ai_config", "AI Configuration")]:
            mod = get(key)
            self.assertIsNotNone(mod, key)
            self.assertEqual(mod["category"], "Artificial Intelligence")
            self.assertEqual(mod["title"], title)


if __name__ == "__main__":
    unittest.main()