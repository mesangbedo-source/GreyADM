"""Tests for stable storage object IDs (P1.3) — pure fixtures only."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from yaist.core import storage_ids  # noqa: E402


class LinkMapTests(unittest.TestCase):
    def test_link_map_resolves_targets(self):
        with tempfile.TemporaryDirectory() as td:
            dev = os.path.join(td, "dev")
            os.makedirs(dev)
            real = os.path.join(dev, "sda")
            open(real, "w").close()
            os.symlink("dev/sda", os.path.join(td, "scsi-XXX"))
            os.symlink("../../nowhere", os.path.join(td, "broken"))
            m = storage_ids.link_map(td)
            self.assertEqual(m, {real: "scsi-XXX"})

    def test_link_map_missing_dir(self):
        self.assertEqual(storage_ids.link_map("/nonexistent/dir"), {})


class DiskIdTests(unittest.TestCase):
    def test_by_id_wins(self):
        d = {"path": "/dev/sda", "wwn": "W1", "serial": "S1", "model": "M"}
        id_, basis = storage_ids.disk_id(d, {"/dev/sda": "ata-M_S1"})
        self.assertEqual((id_, basis), ("ata-M_S1", "by-id"))

    def test_wwn_fallback(self):
        d = {"path": "/dev/sda", "wwn": "W1", "serial": "S1"}
        id_, basis = storage_ids.disk_id(d, {})
        self.assertEqual((id_, basis), ("wwn-W1", "wwn"))

    def test_serial_with_model(self):
        d = {"path": "/dev/sda", "serial": "S1", "model": " Samsung "}
        id_, basis = storage_ids.disk_id(d, {})
        self.assertEqual((id_, basis), ("Samsung-S1", "serial"))

    def test_uuid_fallback(self):
        d = {"path": "/dev/loop0", "uuid": "abcd"}
        id_, basis = storage_ids.disk_id(d, {})
        self.assertEqual((id_, basis), ("uuid-abcd", "by-uuid"))

    def test_path_last_resort(self):
        d = {"path": "/dev/x", "name": "x"}
        id_, basis = storage_ids.disk_id(d, {})
        self.assertEqual((id_, basis), ("/dev/x", "path"))


class PartIdTests(unittest.TestCase):
    def test_part_id_uses_parent(self):
        p = {"name": "sda1", "path": "/dev/sda1"}
        id_, basis = storage_ids.part_id(p, "ata-M_S1")
        self.assertEqual((id_, basis), ("ata-M_S1/sda1", "parent+name"))

    def test_part_id_no_name(self):
        self.assertEqual(storage_ids.part_id({}, "pid")[0], "pid")


class FsRefTests(unittest.TestCase):
    def test_fs_ref(self):
        self.assertEqual(storage_ids.fs_ref({"uuid": "U1"}), "UUID=U1")
        self.assertIsNone(storage_ids.fs_ref({"uuid": None}))


class BuildObjectsTests(unittest.TestCase):
    def test_snapshot_flattened(self):
        from yaist.modules.storage_inspect import build_objects
        snap = {"probes": {
            "disks": {"available": True, "disks": [{
                "name": "vdb", "path": "/dev/vdb", "model": "V",
                "serial": None, "wwn": None, "size": 10 * 1024 ** 3,
                "partitions": [{"name": "vdb1", "path": "/dev/vdb1",
                                "size": 1024 ** 3, "fstype": "ext4",
                                "uuid": "U1", "parttype": "primary"}]}]},
            "filesystems": {"available": True, "filesystems": [
                {"device": "/dev/vdb1", "fstype": "ext4", "uuid": "U1",
                 "label": "data"}]},
            "luks": {"available": False, "reason": "none"},
            "zfs": {"available": False, "reason": "broken"},
        }}
        objs = build_objects(snap)
        kinds = [o["kind"] for o in objs]
        self.assertIn("disk", kinds)
        self.assertIn("partition", kinds)
        self.assertIn("filesystem", kinds)
        self.assertNotIn("luks", kinds)   # unavailable -> omitted
        self.assertNotIn("zfs", kinds)
        part = next(o for o in objs if o["kind"] == "partition")
        self.assertTrue(part["id"].endswith("/vdb1"))

    def test_empty_snapshot(self):
        from yaist.modules.storage_inspect import build_objects
        self.assertEqual(build_objects({"probes": {}}), [])


if __name__ == "__main__":
    unittest.main()