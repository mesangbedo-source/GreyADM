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
from greyadm.core import ops_storage  # noqa: E402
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

    def test_exfat_label_flag_follows_tool_flavour(self):
        # TW-008: exfat label flag is probed at prepare time — exfatprogs
        # -L, openSUSE exfat-utils (mkexfatfs) -n.  Both flavours route
        # through the same op; -I stays forbidden for exfat.
        dev = "/dev/disk/by-id/ata-YAISTEST1-part6"
        for flag in ("-L", "-n"):
            with mock.patch.object(ops_storage, "_exfat_label_flag",
                                   return_value=flag):
                p = _prep("mkfs", {"device": dev, "fstype": "exfat",
                                   "label": "S1P6"})
                self.assertEqual(_argv(p), ["mkfs.exfat", flag, "S1P6", dev])
        # no label -> no flavour probe at all
        with mock.patch.object(ops_storage, "_exfat_label_flag",
                               side_effect=AssertionError("probe without label")) as probe:
            p = _prep("mkfs", {"device": dev, "fstype": "exfat"})
            self.assertEqual(_argv(p), ["mkfs.exfat", dev])
            probe.assert_not_called()

    def test_exfat_no_label_argv(self):
        dev = "/dev/disk/by-id/ata-YAISTEST1-part6"
        p = _prep("mkfs", {"device": dev, "fstype": "exfat"})
        self.assertEqual(_argv(p), ["mkfs.exfat", dev])


class ExfatLabelFlagTests(unittest.TestCase):
    """_exfat_label_flag flavour probing (TW-008) — run mocked, host-
    independent.  mkexfatfs prints its own name even when the usage line
    shows the mkfs.exfat binary name, so the mkexfatfs check comes first."""

    def _probe(self, results):
        with mock.patch.object(ops_storage, "run", side_effect=results):
            return ops_storage._exfat_label_flag()

    def test_exfatprogs_dash_L(self):
        self.assertEqual(
            self._probe([(0, "mkfs.exfat 1.4.5\n", "")]), "-L")

    def test_exfat_utils_dash_n(self):
        self.assertEqual(
            self._probe([(0, "mkexfatfs 1.4.0\n"
                             "Copyright (C) 2011-2023  Andrew Nayenko\n",
                             "")]), "-n")

    def test_version_unsupported_usage_fallback(self):
        # -V rejected (rc!=0) -> no-arg usage decides; mkexfatfs wins
        # over the mkfs.exfat binary name in the usage line.
        self.assertEqual(
            self._probe([(1, "", "invalid option"),
                         (1, "Usage: /sbin/mkfs.exfat [-n label] <device>\n"
                             "mkexfatfs 1.4.0\n", "")]), "-n")
        self.assertEqual(
            self._probe([(1, "", "invalid option"),
                         (2, "Usage: mkfs.exfat [-n NAME] <device>\n", "")]),
            "-L")

    def test_missing_binary_fails_fast(self):
        with self.assertRaises(ValidationError):
            self._probe([(127, "", "binary not found: mkfs.exfat")] * 2)

    def test_unrecognised_output_fails_fast(self):
        with self.assertRaises(ValidationError):
            self._probe([(0, "some exotic build\n", "")])


class PartedMkpartTests(unittest.TestCase):
    """TW-007: msdos extended/logical partitioning on parted 3.8.
    _msdos_has_extended mocked — argv/validation only, no disks."""

    @classmethod
    def setUpClass(cls):
        opsmod.load_operations()

    DEV = "/dev/disk/by-id/ata-YAISTEST1"
    BASE = {"device": DEV, "table": "msdos",
            "start": "4096MiB", "end": "8192MiB", "fstype": "ext4"}

    def _mk(self, parttype, has_extended=False, sec_size=None,
            start="4096MiB", end="8192MiB"):
        args = {**self.BASE, "parttype": parttype, "start": start, "end": end}
        with mock.patch.object(ops_storage, "_msdos_has_extended",
                               return_value=has_extended) as probe:
            if sec_size is not None:
                run_patch = mock.patch.object(
                    ops_storage, "run",
                    side_effect=[(0, f"{sec_size}\n", "")])
                run_patch.start()
                self.addCleanup(run_patch.stop)
            p = _prep("parted_mkpart", args)
        return p, probe

    def test_primary_unchanged(self):
        p, _ = self._mk("primary")
        self.assertEqual(
            [list(a.argv) for a in p.actions],
            [["parted", "-s", "-a", "optimal", self.DEV, "mkpart",
              "primary", "ext4", "4096MiB", "8192MiB"],
             ["partprobe", self.DEV]])
        self.assertFalse(p.warnings)

    def test_extended_omits_fstype_token(self):
        # parted 3.8: "mkpart extended ext4 ..." -> "Invalid number.";
        # the tokenless form is valid on every parted.
        p, _ = self._mk("extended")
        self.assertEqual(
            [list(a.argv) for a in p.actions],
            [["parted", "-s", "-a", "optimal", self.DEV, "mkpart",
              "extended", "4096MiB", "8192MiB"],
             ["partprobe", self.DEV]])
        self.assertIn("extended", p.description)
        self.assertNotIn("ext4", p.description)

    def test_logical_without_extended_creates_container_first(self):
        # TW-007 reopen boundary pins: container at the sector-exact
        # start, logical one sector later (EBR occupies the container's
        # first sector), end string untouched.  4096MiB = 2^32 bytes;
        # 512 B sectors -> 8388608.
        p, probe = self._mk("logical", has_extended=False, sec_size=512)
        probe.assert_called_once()
        self.assertEqual(
            [list(a.argv) for a in p.actions],
            [["parted", "-s", "-a", "optimal", self.DEV, "mkpart",
              "extended", "8388608s", "8192MiB"],
             ["parted", "-s", "-a", "optimal", self.DEV, "mkpart",
              "logical", "ext4", "8388609s", "8192MiB"],
             ["partprobe", self.DEV]])
        self.assertTrue(p.warnings)
        self.assertIn("8388608", p.warnings[0])
        self.assertIn("8388609", p.warnings[0])

    def test_logical_sector_math_decimal_single_letter(self):
        # B-retest shape: "2149M" decimal (parted's single-letter family
        # is 1000-based): 2149000000 // 512 = 4197265 (floor).
        p, _ = self._mk("logical", has_extended=False, sec_size=512,
                        start="2149M", end="4295M")
        self.assertEqual(
            [list(a.argv) for a in p.actions],
            [["parted", "-s", "-a", "optimal", self.DEV, "mkpart",
              "extended", "4197265s", "4295M"],
             ["parted", "-s", "-a", "optimal", self.DEV, "mkpart",
              "logical", "ext4", "4197266s", "4295M"],
             ["partprobe", self.DEV]])

    def test_logical_sector_math_bytes_and_4kn(self):
        # "1048576B" -> sector 2048 (512 B sectors) ...
        p, _ = self._mk("logical", has_extended=False, sec_size=512,
                        start="1048576B")
        self.assertEqual(p.actions[0].argv[-2], "2048s")
        self.assertEqual(p.actions[1].argv[-2], "2049s")
        # ... and the same 4096MiB on a 4Kn disk -> sector 1048576.
        p, _ = self._mk("logical", has_extended=False, sec_size=4096)
        self.assertEqual(p.actions[0].argv[-2], "1048576s")
        self.assertEqual(p.actions[1].argv[-2], "1048577s")

    def test_logical_sector_math_fractional_iec(self):
        # "1.5GiB" = 1610612736 bytes -> 3145728 sectors (512 B).
        p, _ = self._mk("logical", has_extended=False, sec_size=512,
                        start="1.5GiB")
        self.assertEqual(p.actions[0].argv[-2], "3145728s")
        self.assertEqual(p.actions[1].argv[-2], "3145729s")

    def test_logical_auto_requires_exact_position_units(self):
        # "%" and bare numbers cannot be converted to an exact sector —
        # fail fast with an actionable message (TW-007 reopen).
        for bad in ("50%", "2048"):
            with self.assertRaises(ValidationError):
                self._mk("logical", has_extended=False, sec_size=512,
                         start=bad)

    def test_logical_auto_sector_probe_fail_fast(self):
        with mock.patch.object(ops_storage, "_msdos_has_extended",
                               return_value=False), \
             mock.patch.object(ops_storage, "run",
                               return_value=(1, "", "lsblk failed")):
            with self.assertRaises(ValidationError):
                _prep("parted_mkpart", {**self.BASE, "parttype": "logical"})

    def test_logical_with_extended_single_command(self):
        p, _ = self._mk("logical", has_extended=True)
        self.assertEqual(
            [list(a.argv) for a in p.actions],
            [["parted", "-s", "-a", "optimal", self.DEV, "mkpart",
              "logical", "ext4", "4096MiB", "8192MiB"],
             ["partprobe", self.DEV]])
        self.assertFalse(p.warnings)

    def test_gpt_path_unchanged(self):
        p = _prep("parted_mkpart", {"device": self.DEV, "start": "1MiB",
                                    "end": "2MiB"})
        self.assertEqual(
            [list(a.argv) for a in p.actions],
            [["parted", "-s", "-a", "optimal", self.DEV, "mkpart",
              "primary", "ext4", "1MiB", "2MiB"],
             ["partprobe", self.DEV]])

    def test_bad_parttype_rejected(self):
        with self.assertRaises(ValidationError):
            _prep("parted_mkpart", {**self.BASE, "parttype": "weird"})


class MsdosHasExtendedTests(unittest.TestCase):
    """_msdos_has_extended parsing (TW-007) — parted print output mocked."""

    MS = ("Model: ATA QEMU HARDDISK (scsi)\n"
          "Disk /dev/sda: 10.5GB\n"
          "Partition Table: msdos\n"
          "\n"
          "Number  Start   End     Size    Type      File system  Flags\n"
          " 1      1049kB  2098kB  1049kB  primary   fat32        boot\n"
          " 2      2098kB  4195kB  2097kB  extended\n"
          " 5      4195kB  6292kB  2097kB  logical   ext4\n")
    PRIMARY_ONLY = MS.replace(" 2      2098kB  4195kB  2097kB  extended\n", "")
    # a partition whose NAME starts with "extended" must not match the
    # Type-column regex (empty fs column shifts the name forward).
    NAME_EDGE = ("Number  Start   End     Size    Type      File system  Name\n"
                 " 2      2098kB  4195kB  2097kB         extended-data\n")

    def _has(self, out, rc=0):
        with mock.patch.object(ops_storage, "run", return_value=(rc, out, "")):
            return ops_storage._msdos_has_extended("/dev/sda")

    def test_extended_detected(self):
        self.assertTrue(self._has(self.MS))

    def test_primary_only_is_false(self):
        self.assertFalse(self._has(self.PRIMARY_ONLY))

    def test_name_column_edge_not_matched(self):
        self.assertFalse(self._has(self.NAME_EDGE))

    def test_unreadable_table_is_false(self):
        self.assertFalse(self._has("", rc=1))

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
        # The exfat flavour probe is mocked (host-independent, TW-008).
        dev = "/dev/disk/by-id/ata-YAISTEST1-part1"
        for fs in ("vfat", "exfat", "f2fs"):
            with mock.patch.object(ops_storage, "_exfat_label_flag",
                                   return_value="-L"):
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