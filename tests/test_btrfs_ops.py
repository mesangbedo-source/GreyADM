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

from greyadm.core import ops as opsmod  # noqa: E402
from greyadm.core.util import ValidationError  # noqa: E402


def _prep(op: str, args: dict):
    return opsmod.prepare(op, args)


def _argv(prep) -> list:
    return list(prep.actions[0].argv)


class BtrfsMkfsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_single_device_default(self):
        p = _prep("btrfs_mkfs", {"devices": "/dev/disk/by-id/ata-YAISTEST1"})
        self.assertEqual(_argv(p), ["mkfs.btrfs", "/dev/disk/by-id/ata-YAISTEST1"])
        self.assertTrue(p.irreversible)

    def test_multi_device_raid1(self):
        p = _prep("btrfs_mkfs",
                  {"devices": ["/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2"], "data_profile": "raid1"})
        self.assertEqual(_argv(p),
                         ["mkfs.btrfs", "-d", "raid1", "/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2"])

    def test_data_and_metadata_profiles(self):
        p = _prep("btrfs_mkfs", {"devices": ["/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2", "/dev/disk/by-id/ata-YAISTEST3"],
                                 "data_profile": "raid5", "metadata_profile": "raid1"})
        self.assertEqual(_argv(p),
                         ["mkfs.btrfs", "-d", "raid5", "-m", "raid1",
                          "/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2", "/dev/disk/by-id/ata-YAISTEST3"])

    def test_raid1c4_needs_four(self):
        p = _prep("btrfs_mkfs", {"devices": ["/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2",
                             "/dev/disk/by-id/ata-YAISTEST3",
                             "/dev/disk/by-id/ata-YAISTEST4"],
                                 "data_profile": "raid1c4"})
        self.assertIn("-d", _argv(p))
        self.assertEqual(_argv(p)[-4:], ["/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2", "/dev/disk/by-id/ata-YAISTEST3", "/dev/disk/by-id/ata-YAISTEST4"])

    def test_mixed_flag(self):
        p = _prep("btrfs_mkfs", {"devices": ["/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2"], "mixed": True})
        self.assertEqual(_argv(p), ["mkfs.btrfs", "--mixed", "/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2"])

    def test_label_nodesize_sectorsize_force(self):
        p = _prep("btrfs_mkfs", {"devices": "/dev/disk/by-id/ata-YAISTEST1", "label": "my fs",
                                 "nodesize": "16K", "sectorsize": "4K", "force": True})
        self.assertEqual(_argv(p),
                         ["mkfs.btrfs", "-f", "-L", "my fs", "-n", "16K", "-s", "4K",
                          "/dev/disk/by-id/ata-YAISTEST1"])

    def test_raid1c3_min_three(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": ["/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2"],
                                 "data_profile": "raid1c3"})

    def test_raid6_min_three(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": ["/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2"],
                                 "data_profile": "raid6"})

    def test_mixed_conflicts_with_profile(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": ["/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2"],
                                 "mixed": True, "data_profile": "raid1"})

    def test_bad_profile_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": "/dev/disk/by-id/ata-YAISTEST1", "data_profile": "bogus"})

    def test_bad_nodesize_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_mkfs", {"devices": "/dev/disk/by-id/ata-YAISTEST1", "nodesize": "99K"})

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
                  {"path": "/mnt/b", "old_device": "/dev/disk/by-id/ata-YAISTEST1", "new_device": "/dev/disk/by-id/ata-YAISTEST2"})
        self.assertEqual(_argv(p),
                         ["btrfs", "replace", "start", "/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2", "/mnt/b"])
        self.assertFalse(p.irreversible)  # cancelable while running

    def test_force_flag(self):
        p = _prep("btrfs_device_replace",
                  {"path": "/mnt/b", "old_device": "/dev/disk/by-id/ata-YAISTEST1", "new_device": "/dev/disk/by-id/ata-YAISTEST2",
                   "force": True})
        self.assertEqual(_argv(p),
                         ["btrfs", "replace", "start", "-f", "/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2",
                          "/mnt/b"])

    def test_old_equals_new_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_device_replace",
                  {"path": "/mnt/b", "old_device": "/dev/disk/by-id/ata-YAISTEST1", "new_device": "/dev/disk/by-id/ata-YAISTEST1"})

    def test_new_device_guarded(self):
        # the *target* device is safety-checked (old is by definition mounted)
        with self.assertRaises(ValidationError):
            _prep("btrfs_device_replace",
                  {"path": "/mnt/b", "old_device": "/dev/disk/by-id/ata-YAISTEST1", "new_device": "/dev/vda"})

    def test_traversal_path_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_device_replace",
                  {"path": "/mnt/../../etc", "old_device": "/dev/disk/by-id/ata-YAISTEST1",
                   "new_device": "/dev/disk/by-id/ata-YAISTEST2"})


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


class ReplicationOpTests(unittest.TestCase):
    """btrfs_send / btrfs_receive / btrfs_restore / storage_perf argv."""

    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_send_full(self):
        p = _prep("btrfs_send", {"subvolume": "/mnt/data/@snap",
                                 "destination": "/tmp/s.img"})
        argv = _argv(p)
        self.assertEqual(argv[:2], ["btrfs", "send"])
        self.assertIn("/mnt/data/@snap", argv)
        self.assertEqual(p.actions[0].stdout_file, "/tmp/s.img")
        self.assertNotIn("-p", argv)

    def test_send_incremental_has_parent(self):
        p = _prep("btrfs_send", {"subvolume": "/mnt/data/@snap",
                                 "destination": "/tmp/s.img",
                                 "parent": "/mnt/data/@base"})
        argv = _argv(p)
        self.assertIn("-p", argv)
        self.assertIn("/mnt/data/@base", argv)

    def test_send_relative_subvolume_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_send", {"subvolume": "rel/path",
                                 "destination": "/tmp/s.img"})

    def test_receive_argv(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".img") as tf:
            p = _prep("btrfs_receive", {"source": tf.name,
                                        "destination": "/mnt/recv"})
        self.assertEqual(_argv(p), ["btrfs", "receive", "/mnt/recv"])
        self.assertEqual(p.actions[0].stdin_file, tf.name)

    def test_receive_missing_stream_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_receive", {"source": "/nonexistent/x.img",
                                    "destination": "/mnt/recv"})

    def test_restore_argv(self):
        p = _prep("btrfs_restore", {"device": "/dev/disk/by-id/ata-YAISTEST1",
                                    "destination": "/tmp/recovered"})
        self.assertEqual(_argv(p), ["btrfs", "restore", "/dev/disk/by-id/ata-YAISTEST1",
                                    "/tmp/recovered"])
        self.assertFalse(p.irreversible)  # source device is only read

    def test_restore_makes_dest_dir(self):
        p = _prep("btrfs_restore", {"device": "/dev/disk/by-id/ata-YAISTEST1",
                                    "destination": "/tmp/recovered"})
        self.assertIn("/tmp/recovered", p.mkdirs)

    def test_perf_argv_defaults(self):
        p = _prep("storage_perf", {})
        self.assertEqual(_argv(p), ["iostat", "-x", "2", "3"])
        self.assertFalse(p.irreversible)

    def test_perf_argv_custom(self):
        p = _prep("storage_perf", {"interval": 5, "count": 2})
        self.assertEqual(_argv(p), ["iostat", "-x", "5", "2"])

    def test_perf_bad_interval_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("storage_perf", {"interval": 0})


class BtrfsDeviceStatsTests(unittest.TestCase):
    """Read-only per-device error counters (btrfs device stats)."""

    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_argv(self):
        p = _prep("btrfs_device_stats", {"path": "/mnt/data"})
        self.assertEqual(_argv(p), ["btrfs", "device", "stats", "/mnt/data"])
        self.assertFalse(p.irreversible)

    def test_registered_read_only(self):
        spec = opsmod.REGISTRY["btrfs_device_stats"]
        self.assertFalse(spec.mutates)

    def test_path_required(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_device_stats", {})

    def test_traversal_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("btrfs_device_stats", {"path": "/mnt/../../etc"})


if __name__ == "__main__":
    unittest.main()
