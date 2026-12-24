"""Prepare-only tests for the LUKS storage ops + ephemeral-key cleanup.

No disk, no root, no cryptsetup execution: argv/secret handling only.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import helper  # noqa: E402
from greyadm.core import ops as opsmod  # noqa: E402
from greyadm.core.ops import Cmd, Ephemeral, Prepared  # noqa: E402
from greyadm.core.util import ValidationError  # noqa: E402

SECRET = "Sup3r-S3cr3t-Phr4se!"


def _prep(op: str, args: dict):
    return opsmod.prepare(op, args)


class LuksFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_argv_and_stdin_secret(self):
        p = _prep("luks_format", {"device": "/dev/disk/by-id/ata-YAISTEST1", "passphrase": SECRET})
        self.assertEqual(p.actions[0].argv,
                         ["cryptsetup", "luksFormat", "--batch-mode",
                          "--type", "luks2", "--key-file", "-", "/dev/disk/by-id/ata-YAISTEST1"])
        self.assertEqual(p.actions[0].stdin, SECRET)
        self.assertTrue(p.irreversible)

    def test_passphrase_never_in_preview(self):
        p = _prep("luks_format", {"device": "/dev/disk/by-id/ata-YAISTEST1", "passphrase": SECRET})
        self.assertNotIn(SECRET, p.preview())
        red = opsmod.redact_args({"device": "/dev/disk/by-id/ata-YAISTEST1", "passphrase": SECRET},
                                 p.secret_args)
        self.assertEqual(red["passphrase"], "<redacted>")

    def test_luks1_and_cipher(self):
        p = _prep("luks_format", {"device": "/dev/disk/by-id/ata-YAISTEST1", "passphrase": SECRET,
                                  "luks_version": "luks1",
                                  "cipher": "aes-xts-plain64"})
        argv = p.actions[0].argv
        self.assertIn("luks1", argv)
        self.assertIn("aes-xts-plain64", argv)

    def test_missing_passphrase_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("luks_format", {"device": "/dev/disk/by-id/ata-YAISTEST1"})

    def test_os_disk_guarded(self):
        with self.assertRaises(ValidationError):
            _prep("luks_format", {"device": "/dev/vda", "passphrase": SECRET})


class LuksOpenCloseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_open_with_passphrase_uses_stdin(self):
        p = _prep("luks_open", {"device": "/dev/disk/by-id/ata-YAISTEST1", "name": "sec",
                                "passphrase": SECRET})
        self.assertEqual(p.actions[0].argv,
                         ["cryptsetup", "open", "--key-file", "-",
                          "/dev/disk/by-id/ata-YAISTEST1", "sec"])
        self.assertEqual(p.actions[0].stdin, SECRET)

    def test_open_with_keyfile(self):
        p = _prep("luks_open", {"device": "/dev/disk/by-id/ata-YAISTEST1", "name": "sec",
                                "keyfile": "/etc/luks/sec.key"})
        argv = p.actions[0].argv
        self.assertIn("--key-file", argv)
        self.assertIn("/etc/luks/sec.key", argv)
        self.assertIsNone(p.actions[0].stdin)

    def test_close(self):
        p = _prep("luks_close", {"name": "sec"})
        self.assertEqual(p.actions[0].argv, ["cryptsetup", "close", "sec"])


class LuksKeyMgmtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_addkey_ephemerals(self):
        p = _prep("luks_addkey", {"device": "/dev/disk/by-id/ata-YAISTEST1", "passphrase": SECRET,
                                  "new_passphrase": "AnotherPhr4se!",
                                  "keyslot": 3})
        self.assertEqual(len(p.ephemeral), 2)
        for e in p.ephemeral:
            self.assertEqual(e.mode, 0o600)
            self.assertTrue(e.path.startswith("/run/greyadm-keys/"))
        argv = p.actions[0].argv
        self.assertIn("luksAddKey", argv)
        self.assertIn("--key-slot", argv)
        self.assertIn("3", argv)
        # no secret material in argv
        self.assertNotIn(SECRET, " ".join(argv))
        self.assertNotIn("AnotherPhr4se!", " ".join(argv))

    def test_removekey_slot_range(self):
        p = _prep("luks_removekey", {"device": "/dev/disk/by-id/ata-YAISTEST1", "passphrase": SECRET,
                                     "keyslot": 7})
        self.assertTrue(p.irreversible)
        with self.assertRaises(ValidationError):
            _prep("luks_removekey", {"device": "/dev/disk/by-id/ata-YAISTEST1",
                                     "passphrase": SECRET, "keyslot": 32})

    def test_changekey(self):
        p = _prep("luks_changekey", {"device": "/dev/disk/by-id/ata-YAISTEST1",
                                     "passphrase": SECRET,
                                     "new_passphrase": "N3w-Phr4se!"})
        self.assertEqual(len(p.ephemeral), 2)
        self.assertIn("luksChangeKey", p.actions[0].argv)


class EphemeralCleanupTests(unittest.TestCase):
    """The helper must wipe ephemeral key files once commands are done."""

    def setUp(self):
        # point the helper's secret dir at a writable location (tests run
        # unprivileged; /run/greyadm-keys needs root)
        self._tmp = tempfile.TemporaryDirectory()
        self._orig = helper.KEY_TMP_DIR
        helper.KEY_TMP_DIR = self._tmp.name

    def tearDown(self):
        helper.KEY_TMP_DIR = self._orig
        self._tmp.cleanup()

    def test_ephemeral_removed_after_execution(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "k.key")
            prep = Prepared("t", {}, "", [Cmd(["true"])])
            prep.ephemeral = [Ephemeral(path=path, content="x", mode=0o600)]
            results = helper._execute_step(0, prep)
            self.assertTrue(results[0]["ok"])
            self.assertFalse(os.path.exists(path),
                             "ephemeral key file must be deleted")

    def test_ephemeral_removed_even_on_command_failure(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "k.key")
            prep = Prepared("t", {}, "", [Cmd(["false"])])
            prep.ephemeral = [Ephemeral(path=path, content="x", mode=0o600)]
            results = helper._execute_step(0, prep)
            self.assertFalse(results[0]["ok"])
            self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
