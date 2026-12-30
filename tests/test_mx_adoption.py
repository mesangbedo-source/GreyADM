"""Tests for MX-inspired adopted features (0.3.0): package profiles,
codec sets, integrity verification, rescue-scan parsing."""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.modules import categories, get, load_all  # noqa: E402
from greyadm.modules import integrity, rescuescan  # noqa: E402
from greyadm.modules.software import (  # noqa: E402
    chunk_packages, codec_packages, export_profile_lines, parse_profile,
)


class ProfileTest(unittest.TestCase):
    def test_export_header_and_sorted(self):
        text = export_profile_lines(["vim", "apt", "curl"], host="h1")
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("#"))
        self.assertIn("host: h1", lines[1])
        self.assertEqual(lines[4:], ["apt", "curl", "vim"])

    def test_parse_skips_comments(self):
        self.assertEqual(
            parse_profile("# c\n\nvim\n  curl  \n# end\n"), ["vim", "curl"])

    def test_chunking(self):
        names = [f"p{i}" for i in range(250)]
        chunks = chunk_packages(names)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(len(chunks[0]), 100)
        self.assertEqual(len(chunks[2]), 50)
        self.assertEqual(sum(len(c) for c in chunks), 250)


class CodecTest(unittest.TestCase):
    def test_mint_gets_restricted_extras(self):
        pkgs = codec_packages("mint", "ubuntu")
        self.assertIn("ubuntu-restricted-extras", pkgs)
        self.assertIn("ffmpeg", pkgs)

    def test_debian_minimal(self):
        pkgs = codec_packages("debian", "")
        self.assertNotIn("ubuntu-restricted-extras", pkgs)
        self.assertIn("gstreamer1.0-plugins-good", pkgs)


class IntegrityTest(unittest.TestCase):
    def test_hashes_and_match(self):
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "x.iso")
            data = b"kernel-image-bytes"
            open(f, "wb").write(data)
            h = integrity.compute_hashes(f)
            self.assertEqual(h["sha256"],
                             hashlib.sha256(data).hexdigest())
            open(f + ".sha256", "w").write(h["sha256"] + "  x.iso\n")
            ok, lines = integrity.verify_against_file(f)
            self.assertTrue(ok)
            self.assertTrue(any("OK: match" in ln for ln in lines))

    def test_mismatch_detected(self):
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "y.AppImage")
            open(f, "wb").write(b"data")
            open(f + ".sha256", "w").write("0" * 64 + "  y.AppImage\n")
            ok, lines = integrity.verify_against_file(f)
            self.assertFalse(ok)
            self.assertTrue(any("MISMATCH" in ln for ln in lines))

    def test_no_checksum_file_reports_hashes(self):
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "z")
            open(f, "wb").write(b"d")
            ok, lines = integrity.verify_against_file(f)
            self.assertTrue(ok)
            self.assertTrue(any("computed" in ln for ln in lines))


class RescueScanTest(unittest.TestCase):
    FIXTURE = ('{"filesystems": ['
               '{"source": "/dev/sda2", "fstype": "ext4", "target": "/"},'
               '{"source": "/dev/sdb1", "fstype": "xfs", "target": "/mnt/data"},'
               '{"source": "tmpfs", "fstype": "tmpfs", "target": "/run"},'
               '{"source": "/dev/sda1", "fstype": "vfat", "target": "/boot/efi"}'
               ']}')

    def test_detects_linux_filesystems_only(self):
        rows = rescuescan.parse_mounts(self.FIXTURE)
        targets = [r[2] for r in rows]
        self.assertEqual(targets, ["/", "/mnt/data"])
        self.assertEqual(rows[0][1], "ext4")

    def test_bad_json(self):
        self.assertEqual(rescuescan.parse_mounts("not json"), [])


class RegistrationTest(unittest.TestCase):
    def test_new_modules_registered(self):
        load_all()
        for key, cat in [("sysinfo", "System"), ("integrity", "Software"),
                         ("diskusage", "Storage"), ("rescuescan", "System")]:
            mod = get(key)
            self.assertIsNotNone(mod, key)
            self.assertEqual(mod["category"], cat)
        self.assertEqual(len(categories()), 8)


if __name__ == "__main__":
    unittest.main()