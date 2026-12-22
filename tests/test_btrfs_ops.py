"""Prepare-only (no disk mutation) tests for the Btrfs storage ops.

Verifies argv construction, profile/minimum-device validation, --mixed
conflict handling, and the OS-disk safety guard for btrfs_mkfs /
btrfs_device_replace.  Nothing here touches a real device.
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from yaist.core import ops as opsmod  # noqa: E402
from yaist.core.util import ValidationError  # noqa: E402


def _prep(op: str, args: dict):
    return opsmod.prepare(op, args)


def _argv(prep) -> list:
    return list(prep.actions[0].argv)


class BtrfsMkfsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_single_device_default(self):
        p = _prep("btrfs_mkfs", {"devices": "/dev/vdb"})
        self.assertEqual(_argv(p), ["mkfs.btrfs", "/dev/vdb"])
        self.assertTrue(p.irreversible)

    def test_multi_device_raid1(self):
        p = _prep("btrfs_mkfs",
                  {"devices": ["/dev/vdb", "/dev/vdc"], "data_profile": "raid1"})
        self.assertEqual(_argv(p),
                         ["mkfs.btrfs", "-d", "raid1", "/dev/vdb", "/dev/vdc"])

    def test_data_and_metadata_profiles(self):
        p = _prep("btrfs_mkfs", {"devices": ["/dev/vdb", "/dev/vdc", "/dev/vdd"],
                                 "data_profile": "raid5", "metadata_profile": "raid1"})
        self.assertEqual(_argv(p),
                         ["mkfs.btrfs", "-d", "raid5", "-m", "raid1",
                          "/dev/vdb", "/dev/vdc", "/dev/vdd"])

    def test_raid1c4_needs_four(self):
        p = _prep("btrfs_mkfs", {"devices": ["/dev/vd" + c for c in "bcde"],
                                 "data_profile": "raid1c4"})
        self.assertIn("-d", _argv(p))
        self.assertEqual(_argv(p)[-4:], ["/dev/vdb", "/dev/vdc", "/dev/vdd", "/dev/vde"])

    def test_mixed_flag(self):
        p = _prep("btrfs_mkfs", {"devices": ["/dev/vdb", "/dev/vdc"], "mixed": True})
        self.assertEqual(_argv(p), ["mkfs.btrfs", "--mixed", "/dev/vdb", "/dev/vdc"])

    def test_label_nodesize_sectorsize_force(self):
        p = _prep("btrfs_mkfs", {"devices": "/dev/vdb", "label": "my fs",
                                 "nodesize": "16K", "sectorsize": "4K", "force": True})
        self.assertEqual(_argv(p),
                         ["mkfs.btrfs", "-f", "-L", "my fs", "-n", "16K", "-s", "4K",
                          "/dev/vdb"])

    def test_raid1c3_min_three(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": ["/dev/vdb", "/dev/vdc"],
                                 "data_profile": "raid1c3"})

    def test_raid6_min_three(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": ["/dev/vdb", "/dev/vdc"],
                                 "data_profile": "raid6"})

    def test_mixed_conflicts_with_profile(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": ["/dev/vdb", "/dev/vdc"],
                                 "mixed": True, "data_profile": "raid1"})

    def test_bad_profile_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": "/dev/vdb", "data_profile": "bogus"})

    def test_bad_nodesize_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": "/dev/vdb", "nodesize": "99K"})

    def test_empty_devices_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": []})

    def test_os_disk_guarded(self):
        # /dev/vda is the OS disk on this VM; mkfs must be refused there.
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": "/dev/vda"})

    def test_mounted_partition_guarded(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": "/dev/vda2"})


class BtrfsDeviceReplaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_argv(self):
        p = _prep("btrfs_device_replace",
                  {"path": "/mnt/b", "old_device": "/dev/vdb", "new_device": "/dev/vdc"})
        self.assertEqual(_argv(p),
                         ["btrfs", "replace", "start", "/dev/vdb", "/dev/vdc", "/mnt/b"])
        self.assertFalse(p.irreversible)  # cancelable while running

    def test_force_flag(self):
        p = _prep("btrfs_device_replace",
                  {"path": "/mnt/b", "old_device": "/dev/vdb", "new_device": "/dev/vdc",
                   "force": True})
        self.assertEqual(_argv(p),
                         ["btrfs", "replace", "start", "-f", "/dev/vdb", "/dev/vdc",
                          "/mnt/b"])

    def test_old_equals_new_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_device_replace",
                  {"path": "/mnt/b", "old_device": "/dev/vdb", "new_device": "/dev/vdb"})

    def test_new_device_guarded(self):
        # the *target* device is safety-checked (old is by definition mounted)
        with self.assertRaises(ValidationError):
            _prep("btrfs_device_replace",
                  {"path": "/mnt/b", "old_device": "/dev/vdb", "new_device": "/dev/vda"})

    def test_traversal_path_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_device_replace",
                  {"path": "/mnt/../../etc", "old_device": "/dev/vdb",
                   "new_device": "/dev/vdc"})


class BtrfsSubvolumeListTests(unittest.TestCase):
    """Read-only enumeration op feeding the snapshot manager."""

    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_argv(self):
        p = _prep("btrfs_subvolume_list", {"path": "/"})
        self.assertEqual(_argv(p), ["btrfs", "subvolume", "list", "/"])
        self.assertFalse(p.irreversible)

    def test_path_required(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_subvolume_list", {})

    def test_traversal_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_subvolume_list", {"path": "/../etc"})

    def test_subvol_mount_path_ok(self):
        p = _prep("btrfs_subvolume_list", {"path": "/home"})
        self.assertEqual(_argv(p)[-1], "/home")


if __name__ == "__main__":
    unittest.main()
