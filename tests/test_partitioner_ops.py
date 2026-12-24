"""Prepare-only tests for the partitioner/LVM/RAID ops the TUI exposes.

No disks, no root — argv, validation and guard checks only.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import ops as opsmod  # noqa: E402
from greyadm.core.util import ValidationError  # noqa: E402


def _prep(op, args):
    return opsmod.prepare(op, args)


def _argv(p):
    return list(p.actions[0].argv)


class MkfsOpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_ext4_argv(self):
        p = _prep("mkfs", {"device": "/dev/disk/by-id/ata-YAISTEST1-part1", "fstype": "ext4"})
        self.assertEqual(_argv(p), ["mkfs.ext4", "-F", "/dev/disk/by-id/ata-YAISTEST1-part1"])
        self.assertTrue(p.irreversible)

    def test_label(self):
        p = _prep("mkfs", {"device": "/dev/disk/by-id/ata-YAISTEST1-part1", "fstype": "ext4",
                           "label": "data"})
        self.assertEqual(_argv(p), ["mkfs.ext4", "-F", "-L", "data",
                                    "/dev/disk/by-id/ata-YAISTEST1-part1"])

    def test_bad_label_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("mkfs", {"device": "/dev/disk/by-id/ata-YAISTEST1-part1", "fstype": "ext4",
                           "label": "bad;label"})

    def test_swap(self):
        p = _prep("mkfs", {"device": "/dev/disk/by-id/ata-YAISTEST1-part2", "fstype": "swap"})
        self.assertEqual(_argv(p), ["mkswap", "/dev/disk/by-id/ata-YAISTEST1-part2"])

    def test_swap_label(self):
        p = _prep("mkfs", {"device": "/dev/disk/by-id/ata-YAISTEST1-part2",
                           "fstype": "swap", "label": "S1SWAP"})
        self.assertEqual(_argv(p), ["mkswap", "-L", "S1SWAP",
                                    "/dev/disk/by-id/ata-YAISTEST1-part2"])

    # --- F45-D09: per-tool flag mapping (verified on Fedora 45 + Debian 13) ---

    def test_vfat_label_uses_dash_n_not_dash_L(self):
        # dosfstools (4.2 on both platforms) sets the volume name with -n;
        # -L is an invalid option there.  -I stays (valid dosfstools flag).
        dev = "/dev/disk/by-id/ata-YAISTEST1-part4"
        p = _prep("mkfs", {"device": dev, "fstype": "vfat", "label": "S1P4"})
        self.assertEqual(_argv(p), ["mkfs.vfat", "-I", "-n", "S1P4", dev])

    def test_vfat_without_label_keeps_dash_I(self):
        dev = "/dev/disk/by-id/ata-YAISTEST1-part4"
        p = _prep("mkfs", {"device": dev, "fstype": "vfat"})
        self.assertEqual(_argv(p), ["mkfs.vfat", "-I", dev])

    def test_exfat_never_gets_dash_I(self):
        # exfatprogs has no -I safety-skip flag; appending it made every
        # exfat creation fail with a usage error.  Label goes via -L.
        dev = "/dev/disk/by-id/ata-YAISTEST1-part6"
        p = _prep("mkfs", {"device": dev, "fstype": "exfat", "label": "S1P6"})
        self.assertEqual(_argv(p), ["mkfs.exfat", "-L", "S1P6", dev])
        p = _prep("mkfs", {"device": dev, "fstype": "exfat"})
        self.assertEqual(_argv(p), ["mkfs.exfat", dev])

    def test_f2fs_label_uses_lowercase_l(self):
        # f2fs-tools sets the label with -l (lowercase); -L is invalid.
        dev = "/dev/disk/by-id/ata-YAISTEST1-part3"
        p = _prep("mkfs", {"device": dev, "fstype": "f2fs", "label": "S1P3"})
        self.assertEqual(_argv(p), ["mkfs.f2fs", "-l", "S1P3", dev])

    def test_other_fstypes_keep_dash_L_label(self):
        # Debian-identical: ext*/xfs/btrfs/ntfs/jfs/reiserfs label via -L.
        for fs in ("ext2", "ext3", "xfs", "btrfs", "ntfs", "ntfs3",
                   "jfs", "reiserfs"):
            dev = "/dev/disk/by-id/ata-YAISTEST1-part1"
            p = _prep("mkfs", {"device": dev, "fstype": fs, "label": "S1P1"})
            argv = _argv(p)
            self.assertIn("-L", argv, f"{fs} label flag")
            self.assertEqual(argv[argv.index("-L") + 1], "S1P1")
            self.assertEqual(argv[-1], dev)

    def test_no_invalid_flag_combinations(self):
        # Regression guard: vfat/f2fs must never see -L; exfat never -I.
        dev = "/dev/disk/by-id/ata-YAISTEST1-part1"
        for fs in ("vfat", "exfat", "f2fs"):
            argv = _argv(_prep("mkfs", {"device": dev, "fstype": fs,
                                        "label": "S1P1"}))
            if fs in ("vfat", "f2fs"):
                self.assertNotIn("-L", argv, fs)
            if fs == "exfat":
                self.assertNotIn("-I", argv, fs)

    def test_os_disk_guarded(self):
        with self.assertRaises(ValidationError):
            _prep("mkfs", {"device": "/dev/vda", "fstype": "ext4"})


class MountOpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_mount_argv(self):
        p = _prep("mount", {"source": "/dev/disk/by-id/ata-YAISTEST1-part1", "target": "/mnt/data"})
        self.assertEqual(_argv(p), ["mount", "/dev/disk/by-id/ata-YAISTEST1-part1", "/mnt/data"])
        self.assertIn("/mnt/data", p.mkdirs)

    def test_mount_uuid_source(self):
        p = _prep("mount", {"source": "UUID=abcd-1234",
                            "target": "/mnt/data"})
        self.assertEqual(_argv(p), ["mount", "UUID=abcd-1234", "/mnt/data"])

    def test_mount_bad_source(self):
        with self.assertRaises(ValidationError):
            _prep("mount", {"source": "/etc/passwd", "target": "/mnt/x"})

    def test_umount_target(self):
        p = _prep("umount", {"target": "/mnt/data"})
        self.assertEqual(_argv(p), ["umount", "/mnt/data"])

    def test_umount_source_device(self):
        p = _prep("umount", {"source": "/dev/disk/by-id/ata-YAISTEST1-part1"})
        self.assertEqual(_argv(p), ["umount", "/dev/disk/by-id/ata-YAISTEST1-part1"])


class FstabOpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_fstab_add_uuid(self):
        p = _prep("fstab_add", {"device": "UUID=abcd", "mountpoint": "/mnt/d",
                                "fstype": "ext4"})
        edit = p.actions[0]
        self.assertEqual(edit.path, "/etc/fstab")
        self.assertIn("UUID=abcd /mnt/d ext4 defaults 0 2", edit.content)

    def test_fstab_add_rejects_bad_device(self):
        with self.assertRaises(ValidationError):
            _prep("fstab_add", {"device": "/etc/passwd",
                                "mountpoint": "/mnt/x", "fstype": "ext4"})

    def test_fstab_add_rejects_bad_mountpoint(self):
        with self.assertRaises(ValidationError):
            _prep("fstab_add", {"device": "UUID=abcd",
                                "mountpoint": "/mnt/../etc", "fstype": "ext4"})


class LvmOpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_pvcreate(self):
        p = _prep("pvcreate", {"device": "/dev/disk/by-id/ata-YAISTEST1"})
        self.assertEqual(_argv(p), ["pvcreate", "/dev/disk/by-id/ata-YAISTEST1"])
        self.assertTrue(p.irreversible)

    def test_vgcreate(self):
        p = _prep("vgcreate", {"vg": "vg0", "devices": ["/dev/disk/by-id/ata-YAISTEST1"]})
        self.assertEqual(_argv(p), ["vgcreate", "vg0", "/dev/disk/by-id/ata-YAISTEST1"])

    def test_lvcreate_linear(self):
        p = _prep("lvcreate", {"vg": "vg0", "name": "lv0", "size": "10G"})
        self.assertEqual(_argv(p), ["lvcreate", "-n", "lv0", "-L", "10G",
                                    "vg0"])

    def test_lvcreate_needs_size(self):
        with self.assertRaises(ValidationError):
            _prep("lvcreate", {"vg": "vg0", "name": "lv0"})

    def test_lvremove(self):
        p = _prep("lvremove", {"lv": "vg0/lv0"})
        self.assertEqual(_argv(p), ["lvremove", "-f", "vg0/lv0"])
        self.assertTrue(p.irreversible)

    def test_lvextend(self):
        p = _prep("lvextend", {"lv": "vg0/lv0", "size": "+5G"})
        self.assertEqual(_argv(p), ["lvextend", "-L", "+5G", "vg0/lv0", "-r"])


class MdOpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    def test_mdadm_create_raid1(self):
        p = _prep("mdadm_create", {"device": "/dev/md0", "level": "raid1",
                                   "raid_devices": 2,
                                   "devices": ["/dev/disk/by-id/ata-YAISTEST1", "/dev/disk/by-id/ata-YAISTEST2"]})
        argv = _argv(p)
        self.assertEqual(argv[:5], ["mdadm", "--create", "/dev/md0", "--run",
                                    "--level=raid1"])
        self.assertIn("--raid-devices=2", argv)
        self.assertIn("/dev/disk/by-id/ata-YAISTEST1", argv)
        self.assertIn("/dev/disk/by-id/ata-YAISTEST2", argv)
        self.assertTrue(p.irreversible)

    def test_mdadm_create_too_few_members(self):
        with self.assertRaises(ValidationError):
            _prep("mdadm_create", {"device": "/dev/md0", "level": "raid1",
                                   "raid_devices": 2,
                                   "devices": ["/dev/disk/by-id/ata-YAISTEST1"]})

    def test_mdadm_create_os_member_guarded(self):
        with self.assertRaises(ValidationError):
            _prep("mdadm_create", {"device": "/dev/md0", "level": "raid1",
                                   "raid_devices": 2,
                                   "devices": ["/dev/vda", "/dev/disk/by-id/ata-YAISTEST1"]})

    def test_mdadm_grow(self):
        p = _prep("mdadm_grow", {"device": "/dev/md0", "raid_devices": 3})
        self.assertEqual(_argv(p), ["mdadm", "--grow", "/dev/md0",
                                    "--raid-devices=3"])

    def test_mdadm_stop(self):
        p = _prep("mdadm_stop", {"device": "/dev/md0"})
        self.assertEqual(_argv(p), ["mdadm", "--stop", "/dev/md0"])

    def test_mdadm_replace(self):
        # QA-D7: mdadm 4.4 --replace marks EXISTING members and --with needs
        # a pre-added spare; a failed member cannot be marked.  The canonical
        # (natively verified by QA) flow is fail -> remove -> add.
        p = _prep("mdadm_replace", {"device": "/dev/md0",
                                    "old": "/dev/disk/by-id/ata-YAISTEST1-part1",
                                    "new": "/dev/disk/by-id/ata-YAISTEST2"})
        self.assertEqual([list(c.argv) for c in p.actions],
                         [["mdadm", "--fail", "/dev/md0",
                           "/dev/disk/by-id/ata-YAISTEST1-part1"],
                          ["mdadm", "--remove", "/dev/md0",
                           "/dev/disk/by-id/ata-YAISTEST1-part1"],
                          ["mdadm", "--add", "/dev/md0",
                           "/dev/disk/by-id/ata-YAISTEST2"]])
        self.assertTrue(p.warnings, "member removal must warn (non-redundant)")
        self.assertIn("--add", p.rollback_hint)

    def test_mdadm_replace_same_device_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("mdadm_replace", {"device": "/dev/md0",
                                    "old": "/dev/disk/by-id/ata-YAISTEST2",
                                    "new": "/dev/disk/by-id/ata-YAISTEST2"})

    def test_mdadm_replace_kernel_letter_rejected(self):
        # Hard rule: old/new members must be stable IDs, never kernel letters.
        with self.assertRaises(ValidationError):
            _prep("mdadm_replace", {"device": "/dev/md0", "old": "/dev/sdc1",
                                    "new": "/dev/disk/by-id/ata-YAISTEST2"})

    def test_mdadm_replace_wires_sibling_for_same_disk_exemption(self):
        # QA-D8: the guard must receive the removed member so replacing a
        # partition with a sibling partition of the same (non-OS) disk is
        # not refused by the parent-disk rule.
        from greyadm.core import storage_safety
        with mock.patch.object(storage_safety, "assert_destructive_safe") as m:
            _prep("mdadm_replace", {"device": "/dev/md0",
                                    "old": "/dev/disk/by-id/ata-YAISTEST1-part1",
                                    "new": "/dev/disk/by-id/ata-YAISTEST1-part2"})
        m.assert_called_once_with("/dev/disk/by-id/ata-YAISTEST1-part2",
                                  "mdadm replace",
                                  member_sibling="/dev/disk/by-id/ata-YAISTEST1-part1")

    def test_mdadm_replace_remove_step_retries_busy_only(self):
        # QA-D8 addendum: only the --remove step carries the bounded
        # EBUSY retry (kernel md fail->remove race); fail/add do not.
        p = _prep("mdadm_replace", {"device": "/dev/md0",
                                    "old": "/dev/disk/by-id/ata-YAISTEST1-part1",
                                    "new": "/dev/disk/by-id/ata-YAISTEST2"})
        fail, remove, add = p.actions
        self.assertEqual(fail.retry_busy, 0)
        self.assertEqual(remove.retry_busy, 3)
        self.assertEqual(remove.retry_delay, 1.0)
        self.assertEqual(add.retry_busy, 0)


class TraversalGuardTests(unittest.TestCase):
    """v_device/v_mountpoint must reject '.'/'..' path components."""

    def test_device_traversal_rejected(self):
        from greyadm.core.util import v_device
        with self.assertRaises(ValidationError):
            v_device("/dev/../etc/passwd")
        with self.assertRaises(ValidationError):
            v_device("/dev/./vdb")

    def test_mountpoint_traversal_rejected(self):
        from greyadm.core.util import v_mountpoint
        with self.assertRaises(ValidationError):
            v_mountpoint("/mnt/../etc")

    def test_valid_paths_still_ok(self):
        from greyadm.core.util import v_device, v_mountpoint
        self.assertEqual(v_device("/dev/disk/by-id/ata-YAISTEST1-part1"), "/dev/disk/by-id/ata-YAISTEST1-part1")
        self.assertEqual(v_device("/dev/mapper/vg-lv"), "/dev/mapper/vg-lv")
        self.assertEqual(v_mountpoint("/mnt/data"), "/mnt/data")
        self.assertEqual(v_mountpoint("/"), "/")


if __name__ == "__main__":
    unittest.main()