"""PR-0015 package integrity & authenticity coverage (category 26).

Synthetic, bounded: an ephemeral OpenPGP key is generated in a temporary
GNUPGHOME, used to sign a synthetic artifact, verification is checked,
the artifact is then tampered with and verification must fail. SHA-256
manifest logic is checked the same way. Real keys, signatures and
published releases are never touched. Skipped when gpg is unavailable.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


def _run(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, **kw)


@unittest.skipUnless(shutil.which("gpg"), "gpg not available")
class SyntheticSigningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.gnupg = os.path.join(root, "gnupg")
        os.makedirs(self.gnupg, mode=0o700)
        self.env = dict(os.environ, GNUPGHOME=self.gnupg)
        batch = (
            "%no-protection\nKey-Type: RSA\nKey-Length: 2048\n"
            "Name-Real: GreyADM QA\nName-Email: qa@example.invalid\n"
            "%commit\n"
        )
        r = _run(["gpg", "--batch", "--gen-key"], input=batch, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.artifact = os.path.join(root, "artifact.bin")
        with open(self.artifact, "wb") as f:
            f.write(b"greyadm synthetic artifact\n")
        self.sig = os.path.join(root, "artifact.sig")
        r = _run(["gpg", "--batch", "--yes", "--output", self.sig,
                  "--detach-sign", self.artifact], env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def _verify(self):
        return _run(["gpg", "--batch", "--verify", self.sig, self.artifact],
                    env=self.env)

    def test_signature_verifies_then_tamper_fails(self):
        self.assertEqual(self._verify().returncode, 0)
        with open(self.artifact, "ab") as f:
            f.write(b"tampered")
        self.assertNotEqual(self._verify().returncode, 0)

    def test_sha256_manifest_detects_modification(self):
        def digest(path):
            with open(path, "rb") as f:
                return hashlib.sha256(f.read()).hexdigest()

        manifest = os.path.join(self.tmp.name, "SHA256SUMS")
        with open(manifest, "w") as f:
            f.write(f"{digest(self.artifact)}  artifact.bin\n")
        # verification logic: recompute and compare
        with open(manifest) as f:
            listed = f.read().split()[0]
        self.assertEqual(listed, digest(self.artifact))
        with open(self.artifact, "wb") as f:
            f.write(b"different")
        self.assertNotEqual(listed, digest(self.artifact))


if __name__ == "__main__":
    unittest.main()