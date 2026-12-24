"""Read-only smoke tests for greyadm probes against the live host.

These tests must never mutate anything. They assert contracts (shape/type),
not specific storage contents.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.inventory import collect_snapshot  # noqa: E402
from greyadm.probes import PROBES  # noqa: E402
from greyadm.render import render  # noqa: E402


class ProbeContractTests(unittest.TestCase):
    def test_all_probes_return_serializable_payload(self):
        for name, mod in PROBES:
            with self.subTest(probe=name):
                payload = mod.collect()
                self.assertIsInstance(payload, dict)
                self.assertIn("available", payload)
                if not payload["available"]:
                    self.assertIsInstance(payload.get("reason"), str)
                json.dumps(payload)  # must be JSON-serializable

    def test_disks_shape(self):
        from greyadm.probes import disks
        p = disks.collect()
        if p["available"]:
            self.assertIsInstance(p["disks"], list)
            for d in p["disks"]:
                self.assertTrue(d["path"].startswith("/dev/"))
                self.assertIsInstance(d["partitions"], list)

    def test_mounts_shape(self):
        from greyadm.probes import mounts
        p = mounts.collect()
        if p["available"]:
            targets = [m["target"] for m in p["mounts"]]
            self.assertTrue(any(t == "/" for t in targets),
                            "root mount expected on this host")


class SnapshotTests(unittest.TestCase):
    def test_snapshot_renders(self):
        snap = collect_snapshot()
        text = render(snap)
        from greyadm import __version__
        self.assertIn(f"greyadm {__version__} read-only inventory", text)
        self.assertEqual(len(snap["probes"]), len(PROBES))


class RenderRaidStateTests(unittest.TestCase):
    """QA-D6: the report must not render state=? — mdadm --export has no
    state key; state derives from mdstat status and (F) member markers."""

    @staticmethod
    def _snap(devices):
        return {"collected_at": "test", "probes": {"raid": {
            "available": True,
            "arrays": [{"name": "md0", "path": "/dev/md0", "status": "active",
                        "level": "raid1", "devices": devices,
                        "detail": {"MD_LEVEL": "raid1"}}]}}}

    def test_clean_array_state_from_mdstat(self):
        text = render(self._snap([{"device": "sda1", "failed": False},
                                  {"device": "sdb1", "failed": False}]))
        self.assertIn("state=active", text)
        self.assertNotIn("state=?", text)

    def test_failed_member_renders_degraded(self):
        text = render(self._snap([{"device": "sda1", "failed": False},
                                  {"device": "sdb1", "failed": True}]))
        self.assertIn("state=degraded", text)


if __name__ == "__main__":
    unittest.main()
