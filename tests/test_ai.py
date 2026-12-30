"""Tests for the AI-assisted administration layer (0.2.8+).

Pure-logic coverage: provider config round-trip + legacy migration,
provider presets, credential masking, protocol converters, ops
allow-list extraction, kernel releases parsing, registration.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import ai  # noqa: E402
from greyadm.modules import categories, get, load_all  # noqa: E402
from greyadm.modules.ai_kernel import latest_per_series, parse_releases  # noqa: E402

REAL_CONFIG_DIR = ai.CONFIG_DIR
REAL_CONFIG_PATH = ai.CONFIG_PATH


def _isolate(td):
    ai.CONFIG_DIR = os.path.join(td, "cfg")
    ai.CONFIG_PATH = os.path.join(ai.CONFIG_DIR, "ai.json")
    ai.LEGACY_CONFIG_DIR = os.path.join(td, "legacy-cfg")
    ai.LEGACY_CONFIG_PATH = os.path.join(ai.LEGACY_CONFIG_DIR, "ai.json")


def _restore():
    ai.CONFIG_DIR = REAL_CONFIG_DIR
    ai.CONFIG_PATH = REAL_CONFIG_PATH


class ProviderConfigTest(unittest.TestCase):
    def test_roundtrip_and_permissions(self):
        with tempfile.TemporaryDirectory() as td:
            _isolate(td)
            try:
                ai.save_config({"providers": [
                    {"name": "Example Provider", "protocol": "openai-compatible",
                     "base_url": "http://127.0.0.1:11434/v1",
                     "api_key": "supersecret", "model": "example-model"}],
                    "active": "Example Provider"})
                self.assertEqual(os.stat(ai.CONFIG_PATH).st_mode & 0o777, 0o600)
                cfg = ai.load_config()
                prov = ai.active_provider(cfg)
                self.assertEqual(prov["base_url"], "http://127.0.0.1:11434/v1")
                self.assertEqual(prov["model"], "example-model")
                self.assertEqual(prov["api_key"], "supersecret")
            finally:
                _restore()

    def test_legacy_flat_config_migrates(self):
        with tempfile.TemporaryDirectory() as td:
            _isolate(td)
            try:
                os.makedirs(ai.CONFIG_DIR, exist_ok=True)
                with open(ai.CONFIG_PATH, "w") as f:
                    f.write('{"base_url": "http://x:1/v1", "model": "m", '
                            '"api_key": "k"}')
                cfg = ai.load_config()
                self.assertEqual(len(cfg["providers"]), 1)
                self.assertEqual(cfg["active"], "default")
                self.assertEqual(cfg["providers"][0]["base_url"], "http://x:1/v1")
            finally:
                _restore()

    def test_no_endpoint_hardcoded(self):
        with tempfile.TemporaryDirectory() as td:
            _isolate(td)
            try:
                cfg = ai.load_config()
                self.assertEqual(cfg["providers"], [])
                self.assertIsNone(cfg["active"])
                self.assertIsNone(ai.active_provider(cfg))
            finally:
                _restore()


class ProvidersTest(unittest.TestCase):
    def test_builtin_presets(self):
        expected = {
            "OpenAI": "https://api.openai.com/v1",
            "Anthropic": "https://api.anthropic.com",
            "Google Gemini": "https://generativelanguage.googleapis.com/v1beta",
            "DeepSeek": "https://api.deepseek.com",
            "Ollama": "http://localhost:11434/v1",
            "LM Studio": "http://localhost:1234/v1",
        }
        for name, url in expected.items():
            self.assertIn(name, ai.PROVIDERS)
            self.assertEqual(ai.PROVIDERS[name][0], url)

    def test_protocols(self):
        self.assertEqual(set(ai.PROTOCOLS),
                         {"openai", "openai-compatible", "anthropic", "gemini"})
        self.assertEqual(ai.PROVIDERS["Anthropic"][1], "anthropic")
        self.assertEqual(ai.PROVIDERS["Google Gemini"][1], "gemini")

    def test_mask_secret(self):
        self.assertEqual(ai.mask_secret(""), "(not set)")
        self.assertEqual(ai.mask_secret("sk-abcdefghij1234"),
                         "sk-a...1234")
        self.assertEqual(ai.mask_secret("short"), "(set)")

    def test_anthropic_converter(self):
        sysmsg, conv = ai._to_anthropic([
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": "a"}])
        self.assertEqual(sysmsg, "sys")
        self.assertEqual([m["role"] for m in conv], ["user", "assistant"])

    def test_gemini_converter(self):
        sysi, contents = ai._to_gemini([
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": "a"}])
        self.assertEqual(sysi["parts"][0]["text"], "sys")
        self.assertEqual([c["role"] for c in contents], ["user", "model"])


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
                                "greyadm", "modules", "ai_kernel.py")).read()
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