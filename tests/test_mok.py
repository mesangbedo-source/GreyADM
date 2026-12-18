"""Tests for the Secure Boot and MOK module (pure helpers)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from stadmin.modules import categories, get, load_all  # noqa: E402
from stadmin.modules import mok  # noqa: E402

ENROLLED_FIXTURE = """[key 1]
SHA1 Fingerprint: 76:a0:92:06:58:00:bf:37:69:01:c3:72:cd:55:a9:0e:1f:de:d2:e0
Certificate:
    Data:
        Version: 3 (0x2)
        Issuer: C=GB, O=Canonical Ltd., CN=Canonical Ltd. Master Certificate Authority
[key 2]
SHA1 Fingerprint: AA:BB:CC:DD:EE:FF:00:11:22:33:44:55:66:77:88:99:AA:BB:CC:DD
Certificate:
    Data:
        Issuer: CN=Test MOK
"""


class HelpersTest(unittest.TestCase):
    def test_parse_sb_state(self):
        self.assertEqual(mok.parse_sb_state("SecureBoot enabled\n"),
                         "SecureBoot enabled")
        self.assertEqual(mok.parse_sb_state(""), "(unknown)")

    def test_parse_mok_blocks(self):
        blocks = mok.parse_mok_blocks(ENROLLED_FIXTURE)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]["fingerprint"],
                         "76:a0:92:06:58:00:bf:37:69:01:c3:72:cd:55:a9:0e:1f:de:d2:e0")
        self.assertIn("Canonical", blocks[0]["issuer"])
        self.assertEqual(mok.parse_mok_blocks(""), [])

    def test_already_listed(self):
        self.assertTrue(mok.already_listed("76:a0:92", ENROLLED_FIXTURE))
        self.assertFalse(mok.already_listed("DE:AD:BE:EF", ENROLLED_FIXTURE))
        self.assertFalse(mok.already_listed("", ENROLLED_FIXTURE))

    def test_parse_test_key(self):
        self.assertEqual(mok.parse_test_key("test-key returned 0")[0], True)
        self.assertEqual(mok.parse_test_key("test-key returned 1")[0], False)
        self.assertEqual(
            mok.parse_test_key("/tmp/x.der is not enrolled")[0], False)
        self.assertEqual(
            mok.parse_test_key("/tmp/x.der is enrolled")[0], True)
        self.assertIsNone(mok.parse_test_key("garbage")[0])

    def test_cert_der_detection(self):
        with tempfile.TemporaryDirectory() as td:
            pem = os.path.join(td, "c.pem")
            der = os.path.join(td, "c.der")
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048",
                            "-nodes", "-days", "1", "-subj", "/CN=test",
                            "-keyout", os.path.join(td, "k.pem"),
                            "-out", pem],
                           capture_output=True, check=True)
            subprocess.run(["openssl", "x509", "-inform", "pem", "-in", pem,
                            "-outform", "der", "-out", der],
                           capture_output=True, check=True)
            self.assertFalse(mok.cert_is_der(pem))
            self.assertTrue(mok.cert_is_der(der))
            fp = mok.fingerprint_of(der)
            self.assertRegex(fp, r"^[0-9A-Fa-f:]{59}$")
            details = mok.cert_details(der)
            self.assertTrue(any("CN=test" in ln for ln in details))

    def test_uefi_flag(self):
        # environment-dependent; just assert it returns a bool
        self.assertIsInstance(mok.is_uefi(), bool)


class RegistrationTest(unittest.TestCase):
    def test_mok_registered_under_security(self):
        load_all()
        mod = get("mok")
        self.assertIsNotNone(mod)
        self.assertEqual(mod["category"], "Security")
        self.assertEqual(mod["title"], "Secure Boot and MOK")
        self.assertIn("Security", categories())


if __name__ == "__main__":
    unittest.main()