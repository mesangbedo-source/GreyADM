"""Permanent licence-inclusion acceptance test for GreyADM.

Purpose: prevent any future GreyADM release from silently omitting the
licensing and attribution documents (LICENSE, NOTICE, LICENSING.md),
the omission that affected the historical 1.0 distributions.

GreyADM distribution policy (stricter than Apache-2.0's minimum): every
official distribution must physically contain readable copies of the three
licensing documents taken from the exact source revision being packaged.

Three execution modes:
  A. ordinary development run  — canonical-document and packaging-declaration
     checks, plus the synthetic negative fixtures.  Artifact inspection is
     skipped only when no artifacts were supplied, and the skip names the
     release-gate command.
  B. single package build      — set GREYADM_LICENCE_ARTIFACT to one path.
  C. complete release          — set GREYADM_LICENCE_ARTIFACTS to a directory
     holding the full intended release inventory.  An empty directory is a
     FAILURE, never a pass.

No network access, no package installation, no private paths.
"""
from __future__ import annotations

import gzip
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from licence_audit import (  # noqa: E402
    REQUIRED_DOCS, apache_complete, detect_format, load_expected,
    verify_artifact, verify_inventory,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARTIFACT = os.environ.get("GREYADM_LICENCE_ARTIFACT", "")
ARTIFACTS = os.environ.get("GREYADM_LICENCE_ARTIFACTS", "")

# The exact text a negative fixture must carry to be considered complete.
_FAKE_LICENSE = """\
                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   1. Definitions.
   x
   2. Grant of Copyright License. Subject to the terms and conditions of
   x
   3. Grant of Patent License. Subject to the terms and conditions of
   x
   4. Redistribution. You may reproduce and distribute copies of the
   x
   5. Submission of Contributions. Unless You explicitly state otherwise,
   x
   6. Trademarks. This License does not grant permission to use the trade
   x
   7. Disclaimer of Warranty. Unless required by applicable law or
   x
   8. Limitation of Liability. In no event and no legal theory,
   x
   9. Accepting Warranty or Additional Liability. While redistributing
   x

   APPENDIX: How to apply the Apache License to your work.

   Copyright 2026 Example Holder
"""


def _docs(license_text: str = _FAKE_LICENSE, notice: str = "Copyright 2026 Example\n",
          licensing: str = "SPDX license identifier: `Apache-2.0`\n"):
    return {"LICENSE": license_text.encode(), "NOTICE": notice.encode(),
            "LICENSING.md": licensing.encode()}


def _make_source_archive(td: str, docs: dict | None = None,
                         name: str = "greyadm-1.0.tar.xz",
                         drop: tuple = (), compress: bool = True) -> str:
    """Build a synthetic source archive containing the licensing docs."""
    docs = docs if docs is not None else _docs()
    stage = tempfile.mkdtemp(dir=td)
    top = os.path.join(stage, "greyadm-1.0")
    os.makedirs(top)
    for key in REQUIRED_DOCS:
        if key in drop:
            continue
        with open(os.path.join(top, key), "wb") as fh:
            fh.write(docs[key])
    with open(os.path.join(top, "README.md"), "w") as fh:
        fh.write("# fixture\n")
    out = os.path.join(td, name)
    mode = "w:xz" if compress else "w"
    with tarfile.open(out, mode) as tf:
        tf.add(top, arcname="greyadm-1.0")
    shutil.rmtree(stage)
    return out


def _make_deb(td: str, docs: dict | None = None, drop: tuple = (),
              no_copyright: bool = False, compress_docs: bool = False) -> str:
    """Build a synthetic DEB with the licensing docs under /usr/share/doc."""
    docs = docs if docs is not None else _docs()
    stage = tempfile.mkdtemp(dir=td)
    debi = os.path.join(stage, "DEBIAN")
    docdir = os.path.join(stage, "usr/share/doc/greyadm")
    os.makedirs(debi); os.makedirs(docdir)
    with open(os.path.join(debi, "control"), "w") as fh:
        fh.write("Package: greyadm\nVersion: 1.0\nArchitecture: all\n"
                 "Maintainer: Example <root@localhost>\n"
                 "Description: fixture\n")
    if not no_copyright:
        body = ("Format: https://www.debian.org/doc/packaging-manuals/"
                "copyright-format/1.0/\nUpstream-Name: greyadm\n"
                "Source: https://example.invalid/greyadm\n\n"
                "Files: *\nCopyright: 2026 Moses Olabhele Esangbedo\n"
                "License: Apache-2.0\n")
        with open(os.path.join(debi, "copyright"), "w") as fh:
            fh.write(body)
        # Debian installs the copyright file alongside the docs
        with open(os.path.join(docdir, "copyright"), "w") as fh:
            fh.write(body)
    for key in REQUIRED_DOCS:
        if key in drop:
            continue
        p = os.path.join(docdir, key)
        data = docs[key]
        if compress_docs and key != "LICENSING.md":
            data = gzip.compress(data)
            p += ".gz"
        with open(p, "wb") as fh:
            fh.write(data)
    out = os.path.join(td, "greyadm-1.0_fixture_all.deb")
    subprocess.run(["dpkg-deb", "--build", "--root-owner-group", stage, out],
                   capture_output=True, check=True)
    shutil.rmtree(stage)
    return out


class TestCanonicalDocuments(unittest.TestCase):
    """Mode A: the authoritative documents and their declarations."""

    def test_license_is_complete_apache_2(self):
        with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertTrue(apache_complete(text),
                        "LICENSE is not the complete Apache License 2.0 text")

    def test_notice_carries_attribution(self):
        with open(os.path.join(ROOT, "NOTICE"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("Moses Olabhele Esangbedo", text)
        self.assertIn("Copyright", text)

    def test_licensing_md_declares_spdx(self):
        with open(os.path.join(ROOT, "LICENSING.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("Apache-2.0", text)
        self.assertIn("SPDX", text)

    def test_no_obsolete_github_owner(self):
        for name in ("README.md", "NOTICE", "LICENSING.md"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
                self.assertNotIn("mesangbedo-source", fh.read(),
                                 f"{name} references an obsolete GitHub owner")

    def test_debian_copyright_identifies_project_and_licence(self):
        path = os.path.join(ROOT, "packaging/debian/copyright")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for needle in ("greyadm", "Moses Olabhele Esangbedo", "Apache-2.0",
                       "2026"):
            self.assertIn(needle, text, f"debian copyright missing {needle!r}")

    def test_rpm_spec_declares_apache_and_license_directives(self):
        with open(os.path.join(ROOT, "packaging/rpm/greyadm.spec"),
                  encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("License:        Apache-2.0", text)
        self.assertIn("%license LICENSE", text)
        self.assertIn("%doc NOTICE LICENSING.md", text)
        self.assertNotIn("LicenseRef-Project-License-Undeclared", text)

    def test_build_scripts_install_licensing_docs(self):
        for script, needle in (
                ("packaging/build-deb.sh", "usr/share/doc/greyadm"),
                ("packaging/build-appimage.sh", "usr/share/doc/greyadm")):
            with open(os.path.join(ROOT, script), encoding="utf-8") as fh:
                body = fh.read()
            self.assertIn(needle, body, f"{script} lacks a doc install target")
            for doc in REQUIRED_DOCS:
                self.assertIn(doc, body, f"{script} does not install {doc}")

    def test_source_archive_staging_includes_licensing_docs(self):
        """git archive allowlists must not silently omit licensing files."""
        found = False
        for script in ("packaging/build-rpm.sh", "packaging/obs-package.sh"):
            with open(os.path.join(ROOT, script), encoding="utf-8") as fh:
                body = fh.read()
            for line in body.splitlines():
                if "git archive" in line and not line.strip().startswith("#"):
                    found = True
                    for doc in REQUIRED_DOCS:
                        self.assertIn(doc, line,
                                      f"{script} archive omits {doc}")
        self.assertTrue(found, "no git archive staging command found")


class TestArtifactInclusion(unittest.TestCase):
    """Modes B/C: inspect ACTUAL generated distribution artifacts."""

    def setUp(self):
        if not ARTIFACT and not ARTIFACTS:
            self.skipTest(
                "no distribution artifacts supplied; release acceptance "
                "requires GREYADM_LICENCE_ARTIFACT(S). See "
                "tests/licence_audit.py --artifacts <dir> for the gate.")

    def test_single_artifact(self):
        expected = load_expected(ROOT)
        self.assertTrue(expected, "authoritative docs missing from source tree")
        findings = verify_artifact(ARTIFACT, expected)
        self.assertEqual(findings, [], "licence inclusion failures: " + "; ".join(findings))

    def test_full_inventory(self):
        expected = load_expected(ROOT)
        findings = verify_inventory(ARTIFACTS, expected)
        self.assertEqual(findings, [], "release inventory failures: " + "; ".join(findings))


HAS_DPKG = shutil.which("dpkg-deb") is not None


class TestNegativeFixtures(unittest.TestCase):
    """Mode A: prove the verifier rejects each simulated defect."""

    def _assert_reject(self, path, expected):
        findings = verify_artifact(path, expected)
        self.assertTrue(findings, f"verifier wrongly PASSED {path}")
        return findings

    def test_001_complete_passes(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td)
            self.assertEqual(verify_artifact(p, _docs()), [])

    def test_002_missing_license_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td, drop=("LICENSE",))
            self._assert_reject(p, _docs())

    def test_003_missing_notice_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td, drop=("NOTICE",))
            self._assert_reject(p, _docs())

    def test_004_missing_licensing_md_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td, drop=("LICENSING.md",))
            self._assert_reject(p, _docs())

    def test_005_empty_license_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td, docs=_docs(license_text=""))
            self._assert_reject(p, _docs())

    def test_006_truncated_license_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(
                td, docs=_docs(license_text="Apache License\nVersion 2.0\n"))
            self._assert_reject(p, _docs())

    def test_007_wrong_licence_fails(self):
        mit = "MIT License\n\nPermission is hereby granted, free of charge...\n"
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td, docs=_docs(license_text=mit))
            self._assert_reject(p, _docs())

    def test_008_corrupted_document_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td, docs=_docs(notice="CORRUPTED\n"))
            # expected docs come from the real tree, so a differing NOTICE fails
            real = load_expected(ROOT)
            self._assert_reject(p, real)

    def test_009_missing_attribution_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td, docs=_docs(notice="No copyright here\n"))
            self._assert_reject(p, _docs())

    def test_012_hyperlink_only_fails(self):
        link = ("See https://www.apache.org/licenses/LICENSE-2.0\n"
                "No licence text is bundled.\n")
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td, docs=_docs(license_text=link))
            self._assert_reject(p, _docs())

    def test_013_symlink_only_fails(self):
        """A dangling symlink is not physical inclusion."""
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td)
            stage = tempfile.mkdtemp(dir=td)
            top = os.path.join(stage, "greyadm-1.0")
            os.makedirs(top)
            docs = _docs()
            for key in ("NOTICE", "LICENSING.md", "README.md"):
                with open(os.path.join(top, key), "wb") as fh:
                    fh.write(docs.get(key, b"# fixture\n"))
            os.symlink("/nonexistent/licence-target",
                       os.path.join(top, "LICENSE"))
            with tarfile.open(p, "w:xz") as tf:
                tf.add(top, arcname="greyadm-1.0")
            shutil.rmtree(stage)
            findings = self._assert_reject(p, _docs())
            self.assertTrue(any("symlink" in f for f in findings), findings)

    def test_015_corrupted_artifact_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_source_archive(td)
            # truncate: tar tolerates trailing garbage, not a short file
            size = os.path.getsize(p)
            with open(p, "r+b") as fh:
                fh.truncate(size // 2)
            self._assert_reject(p, _docs())

    @unittest.skipUnless(HAS_DPKG,
                         "dpkg-deb absent on this host (environmental)")
    def test_016_compressed_docs_pass(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_deb(td, compress_docs=True)
            self.assertEqual(verify_artifact(p, _docs()), [])

    @unittest.skipUnless(HAS_DPKG,
                         "dpkg-deb absent on this host (environmental)")
    def test_011_deb_missing_copyright_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_deb(td, no_copyright=True)
            self._assert_reject(p, _docs())

    @unittest.skipUnless(HAS_DPKG,
                         "dpkg-deb absent on this host (environmental)")
    def test_deb_missing_license_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_deb(td, drop=("LICENSE",))
            self._assert_reject(p, _docs())

    def test_014_missing_required_format_fails(self):
        with tempfile.TemporaryDirectory() as td:
            _make_source_archive(td)          # only one format present
            findings = verify_inventory(td, _docs())
            self.assertTrue(any("required distribution format missing" in f
                                for f in findings), findings)

    def test_empty_inventory_fails(self):
        with tempfile.TemporaryDirectory() as td:
            findings = verify_inventory(td, _docs())
            self.assertTrue(findings, "empty artifact directory must not pass")

    def test_rpm_placeholder_rule(self):
        """The undeclared-licence placeholder must never be accepted."""
        from licence_audit import _OBSOLETE_LICENSE_IDS
        self.assertIn("LicenseRef-Project-License-Undeclared",
                      _OBSOLETE_LICENSE_IDS)
        with open(os.path.join(ROOT, "packaging/rpm/greyadm.spec"),
                  encoding="utf-8") as fh:
            self.assertNotIn("LicenseRef-Project-License-Undeclared", fh.read())

    @unittest.skipUnless(HAS_DPKG,
                         "dpkg-deb absent on this host (environmental)")
    def test_018_metadata_only_fails(self):
        """A DEB whose control declares Apache-2.0 but ships no documents."""
        with tempfile.TemporaryDirectory() as td:
            p = _make_deb(td, drop=("LICENSE", "NOTICE", "LICENSING.md"))
            findings = self._assert_reject(p, _docs())
            self.assertTrue(any("MISSING" in f for f in findings), findings)


if __name__ == "__main__":
    unittest.main()
