"""Unit tests for greyadm.core.storage_safety (read-only logic; no disk mutation).

Two layers:
* deterministic tests that mock /proc parsing and the protection set, so the
  logic is verified independent of the host layout;
* live-host tests (VM only) that confirm the real OS disk is protected.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import storage_safety as ss  # noqa: E402
from greyadm.core.util import ValidationError  # noqa: E402


class PureParsingTests(unittest.TestCase):
    def test_strip_dev(self):
        self.assertEqual(ss._strip_dev("/dev/vda2"), "vda2")
        self.assertEqual(ss._strip_dev("/dev/mapper/vg-lv"), "")
        self.assertEqual(ss._strip_dev("tmpfs"), "")
        self.assertEqual(ss._strip_dev(""), "")

    def test_src_device_drops_btrfs_subvol_suffix(self):
        self.assertEqual(ss._src_device("/dev/vda2[/@]"), "/dev/vda2")
        self.assertEqual(ss._src_device("/dev/vda2"), "/dev/vda2")
        self.assertEqual(ss._src_device("UUID=abcd"), "UUID=abcd")
        self.assertEqual(ss._src_device(""), "")

    def test_mounted_devices_parses_proc_mounts(self):
        fake = ("/dev/vda2 / btrfs rw,subvol=/@\n"
                "/dev/vda1 /boot/efi vfat rw\n"
                "tmpfs /dev/shm tmpfs rw\n")
        with mock.patch.object(ss, "safe_read", return_value=fake):
            self.assertEqual(ss.mounted_devices(),
                             {"/dev/vda2", "/dev/vda1"})

    def test_swap_devices(self):
        fake = ("Name              Type        Size Used Priority\n"
                "/dev/vdb1         partition   0    -   -1\n")
        with mock.patch.object(ss, "safe_read", return_value=fake):
            self.assertEqual(ss.swap_devices(), {"/dev/vdb1"})

    def test_md_member_devices(self):
        fake = ("Personalities : [raid1]\n"
                "md0 : active raid1 vdb1[1] vdc1[0]\n"
                "      10485760 blocks super 1.2 [2/2] [UU]\n")
        with mock.patch.object(ss, "safe_read", return_value=fake):
            self.assertEqual(ss._md_member_devices(), {"/dev/vdb1", "/dev/vdc1"})


class ProtectionLogicTests(unittest.TestCase):
    """Mock the protection inputs; verify is_protected / assert_destructive_safe."""

    def _patch(self, mounted=(), swap=(), md=(), os_disks=()):
        return mock.patch.multiple(
            ss,
            parent_disk=lambda n: n,
            mounted_devices=lambda: set(mounted),
            swap_devices=lambda: set(swap),
            _md_member_devices=lambda: set(md),
            os_disks=lambda: set(os_disks),
            _dm_slaves=lambda: set(),
        )

    def test_os_disk_and_its_partitions_protected(self):
        with self._patch(mounted=["/dev/sda2", "/dev/sda1"], os_disks=["sda"]):
            self.assertTrue(ss.is_protected("sda"))
            self.assertTrue(ss.is_protected("/dev/sda"))
            self.assertTrue(ss.is_protected("sda1"))
            self.assertTrue(ss.is_protected("/dev/sda2"))
            self.assertFalse(ss.is_protected("sdb"))
            self.assertFalse(ss.is_protected("/dev/sdb1"))

    def test_mounted_partition_protected_even_if_disk_not_os(self):
        # A data disk whose partition is mounted is still protected at partition level.
        with self._patch(mounted=["/dev/sdb1"], os_disks=["sda"]):
            self.assertTrue(ss.is_protected("/dev/sdb1"))
            self.assertFalse(ss.is_protected("/dev/sdb2"))

    def test_assert_refuses_protected_allows_free(self):
        with self._patch(mounted=["/dev/sda2"], os_disks=["sda"]):
            with self.assertRaises(ValidationError):
                ss.assert_destructive_safe("/dev/sda", "mklabel")
            with self.assertRaises(ValidationError):
                ss.assert_destructive_safe("/dev/sda2", "mkfs")
            # must not raise
            ss.assert_destructive_safe("/dev/sdb", "mklabel")
            ss.assert_destructive_safe("/dev/sdc1", "mkfs")

    def test_assert_refuses_in_use_with_reason(self):
        with self._patch(swap=["/dev/sdb1"], os_disks=["sda"]):
            with self.assertRaises(ValidationError) as ctx:
                ss.assert_destructive_safe("/dev/sdb1", "mkfs")
            self.assertIn("swap", str(ctx.exception))

    def test_in_use_reasons(self):
        with self._patch(mounted=["/dev/sda2"], md=["/dev/sdc1"], os_disks=["sda"]):
            self.assertEqual(ss.in_use("/dev/sda2"), "mounted")
            self.assertEqual(ss.in_use("/dev/sdc1"), "MD RAID member")
            self.assertEqual(ss.in_use("/dev/sdd"), "")

    def test_non_dev_path_is_noop(self):
        with self._patch():
            ss.assert_destructive_safe("UUID=abcd", "mount")  # no raise
            ss.assert_destructive_safe("", "mkfs")            # no raise


def _patch_realistic(*, mounted=(), swap=(), md=(), os_disks=()):
    """Patch the protection inputs with a realistic parent_disk (partitions
    strip to their disk; whole disks map to themselves)."""
    import re as _re

    def pd(name):  # "sdb1" -> "sdb"; whole disks map to themselves
        n = ss._strip_dev(name) or name
        return _re.sub(r"\d+$", "", n)

    return mock.patch.multiple(
        ss,
        parent_disk=pd,
        is_partition=lambda name: (ss._strip_dev(name) or name) != pd(name),
        mounted_devices=lambda: set(mounted),
        swap_devices=lambda: set(swap),
        _md_member_devices=lambda: set(md),
        os_disks=lambda: set(os_disks),
        _dm_slaves=lambda: set(),
    )


class SameDiskMemberSwapTests(unittest.TestCase):
    """QA-D8: mdadm member replacement may swap partitions of the SAME
    experimental disk (single-disk multi-partition RAID); the parent-disk
    rule must not block it, while OS disks / mounted / swap / whole-disk
    targets stay refused."""

    def _patch(self, **kw):
        return _patch_realistic(**kw)

    def test_same_disk_partition_replace_allowed(self):
        with self._patch(md=["/dev/sdb1"], os_disks=["sda"]):
            # sdb1 is an MD member -> sdb is a protected parent; replacing
            # it with free sibling sdb2 must NOT be refused (QA-D8).
            ss.assert_destructive_safe("/dev/sdb2", "mdadm replace",
                                       member_sibling="/dev/sdb1")

    def test_os_disk_sibling_still_refused(self):
        with self._patch(mounted=["/dev/sda2"], md=["/dev/sda1"],
                         os_disks=["sda"]):
            with self.assertRaises(ValidationError):
                ss.assert_destructive_safe("/dev/sda2", "mdadm replace",
                                           member_sibling="/dev/sda1")

    def test_mounted_target_still_refused(self):
        with self._patch(mounted=["/dev/sdb2"], md=["/dev/sdb1"]):
            with self.assertRaises(ValidationError) as ctx:
                ss.assert_destructive_safe("/dev/sdb2", "mdadm replace",
                                           member_sibling="/dev/sdb1")
            self.assertIn("mounted", str(ctx.exception))

    def test_whole_disk_on_protected_parent_still_refused(self):
        with self._patch(md=["/dev/sdb1"]):
            with self.assertRaises(ValidationError):
                ss.assert_destructive_safe("/dev/sdb", "mdadm replace",
                                           member_sibling="/dev/sdb1")

    def test_sibling_on_other_disk_no_longer_refused(self):
        # F45-D10: sdb2 is a free partition; an MD member on ANOTHER disk
        # (sdc) never protected it.  (Pre-F45-D10 the blanket parent-disk
        # rule on sdb's own member refused this — that over-reach was the
        # defect.)
        with self._patch(md=["/dev/sdb1", "/dev/sdc1"]):
            ss.assert_destructive_safe("/dev/sdb2", "mdadm replace",
                                       member_sibling="/dev/sdc1")  # no raise

    def test_free_sibling_operable_regardless_of_sibling(self):
        # F45-D10: sdb2 is free (not the member); it is operable on its own
        # merits — whether the sibling argument names a member or not is
        # irrelevant to its protection.
        with self._patch(md=["/dev/sdb1"]):
            ss.assert_destructive_safe("/dev/sdb2", "mdadm replace",
                                       member_sibling="/dev/sdb3")  # no raise

    def test_mounted_sibling_parent_still_refused(self):
        with self._patch(mounted=["/dev/sdb3"], md=["/dev/sdb1"]):
            with self.assertRaises(ValidationError):
                ss.assert_destructive_safe("/dev/sdb2", "mdadm replace",
                                           member_sibling="/dev/sdb1")

    def test_plain_op_on_free_sibling_of_md_disk_allowed(self):
        # F45-D10: a plain mkfs on a free sibling partition of an
        # MD-hosting disk must NOT be refused (the blanket parent-disk
        # rule was the defect); the member itself and the whole disk
        # stay refused.
        with self._patch(md=["/dev/sdb1"]):
            ss.assert_destructive_safe("/dev/sdb2", "mkfs")  # no raise
            with self.assertRaises(ValidationError):
                ss.assert_destructive_safe("/dev/sdb1", "mkfs")
            with self.assertRaises(ValidationError):
                ss.assert_destructive_safe("/dev/sdb", "mkfs")


class MdSiblingScopingTests(unittest.TestCase):
    """F45-D10: MD-member parent-disk protection is scoped to the member
    partitions and the disk itself; unrelated sibling partitions on an
    MD-hosting disk stay operable."""

    def _patch(self, **kw):
        return _patch_realistic(**kw)

    def test_free_sibling_of_md_disk_not_protected(self):
        with self._patch(md=["/dev/sdb1"]):
            self.assertFalse(ss.is_protected("sdb2"))
            self.assertFalse(ss.is_protected("/dev/sdb2"))

    def test_member_and_whole_disk_still_protected(self):
        with self._patch(md=["/dev/sdb1"]):
            self.assertTrue(ss.is_protected("sdb1"))
            self.assertTrue(ss.is_protected("/dev/sdb1"))
            self.assertTrue(ss.is_protected("sdb"))

    def test_os_disk_free_sibling_still_protected(self):
        # The vda-class guarantee: EVERY partition of an OS/boot disk stays
        # protected, free siblings included (F45-D10 must not weaken it).
        with self._patch(mounted=["/dev/sda2"], os_disks=["sda"]):
            self.assertTrue(ss.is_protected("sda"))
            self.assertTrue(ss.is_protected("sda3"))

    def test_mounted_sibling_parent_still_protects(self):
        # Unchanged behaviour: a parent backing a mounted device still
        # protects its partitions.
        with self._patch(mounted=["/dev/sdb3"]):
            self.assertTrue(ss.is_protected("sdb2"))

    def test_swap_sibling_parent_still_protects(self):
        with self._patch(swap=["/dev/sdb3"]):
            self.assertTrue(ss.is_protected("sdb2"))

    def test_os_and_md_same_disk_keeps_partitions_protected(self):
        # OS membership dominates: a disk that hosts MD members AND is an
        # OS disk keeps protecting every partition of it.
        with self._patch(mounted=["/dev/sda2"], md=["/dev/sda1"],
                         os_disks=["sda"]):
            self.assertTrue(ss.is_protected("sda3"))


class LiveHostTests(unittest.TestCase):
    """VM-specific: the running OS disk must be protected, data disks free."""

    def test_root_disk_protected(self):
        disks = ss.os_disks()
        self.assertTrue(disks, "expected to identify an OS disk on this host")
        for d in disks:
            self.assertTrue(ss.is_protected(f"/dev/{d}"))

    def test_data_disks_not_protected(self):
        # vdb..vdh are the VM's writable test targets; none is the OS disk.
        for name in ("vdb", "vdh"):
            if os.path.exists(f"/dev/{name}"):
                self.assertFalse(ss.is_protected(f"/dev/{name}"),
                                 f"{name} should be a free test target")


if __name__ == "__main__":
    unittest.main()
