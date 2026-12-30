"""Unit tests for the MD RAID probe's /proc/mdstat parsing and sync
(resilver/rebuild/expand) monitoring.  Pure fixtures + mocked sysfs —
nothing here touches a real device.

Covers the sync_status monitoring added for SCRUB/BALANCE/REBUILD-EXPANSION
monitoring: sysfs sync_action merged with /proc/mdstat progress lines
(modern "check = 10.5%" and legacy "recovery = 58560MB (20%)" formats).
"""
from __future__ import annotations

import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.probes import raid  # noqa: E402

MDSTAT_SAMPLE = """\
Personal Spaces : inactive sdb1[1] sda1[0] (S)
      104352 blocks super 1.2 [2/1] [_U]

md0 : active raid1 sda1[0] sdb1[1]
      104704 blocks super 1.2 [2/2] [UU]

md1 : active raid5 sdc1[2] sdd1[3](F) sdb1[1] sda1[0]
      2097088 blocks super 1.2 level 5, 512k chunk, algorithm 2 [4/3] [U_U]
      [>....................]  check =  10.5% (11018496/104857600) speed=1234K/sec
"""

MDSTAT_LEGACY = """\
md2 : active raid1 sda1[0] sdb1[1]
      104704 blocks super 1.2 [2/2] [UU]
      recovery = 58560MB (20%) finish=1.2min speed=10240K/sec
"""

# TW-001: kernel mdstat may emit parenthesised state tokens between the
# status word and the level ("active (auto-read-only) raid1 ...").
MDSTAT_STATE_TOKENS = """\
md127 : active (auto-read-only) raid1 sdg5[0] sdg6[1]
      12582912 blocks super 1.2 [2/2] [UU]

md9 : active (frozen) raid5 sdc1[2] sdd1[3](F) sdb1[1] sda1[0]
      2097088 blocks super 1.2 level 5, 512k chunk, algorithm 2 [4/3] [U_U]

md8 : active (frozen) (auto-read-only) raid10 sde1[0] sdf1[1] sdg1[2] sdh1[3]
      4194304 blocks super 1.2 [4/4] [UUUU]
"""


def _sync_with(array: dict, sysfs_text: str | None):
    """Run raid._sync_state with sysfs mocked (None = unreadable)."""
    def fake_open(path, *a, **k):
        if sysfs_text is None:
            raise OSError(path)
        return io.StringIO(sysfs_text)

    with mock.patch("builtins.open", fake_open):
        return raid._sync_state(array)


class ParseMdstatTests(unittest.TestCase):
    def test_arrays_and_devices(self):
        arrays = raid._parse_mdstat(MDSTAT_SAMPLE)
        self.assertEqual([a["name"] for a in arrays], ["md0", "md1"])
        md1 = arrays[1]
        self.assertEqual(md1["level"], "raid5")
        self.assertEqual([d["device"] for d in md1["devices"]],
                         ["sdc1", "sdd1", "sdb1", "sda1"])
        self.assertTrue(md1["devices"][1]["failed"])
        self.assertFalse(md1["devices"][0]["failed"])
        # the "Personal Spaces : inactive" line does not match md\d+ and
        # must not appear as an array

    def test_progress_attached_to_owning_array(self):
        arrays = raid._parse_mdstat(MDSTAT_SAMPLE)
        # md0's continuation is its block summary; the check progress
        # belongs to md1 only
        self.assertIn("104704 blocks", arrays[0]["progress"])
        self.assertNotIn("check", arrays[0]["progress"])
        self.assertIn("check =  10.5%", arrays[1]["progress"])

    def test_legacy_progress_captured(self):
        arrays = raid._parse_mdstat(MDSTAT_LEGACY)
        self.assertIn("recovery = 58560MB (20%)", arrays[0]["progress"])

    def test_state_token_not_captured_as_level(self):
        """TW-001: parenthesised state tokens between status and level
        must not become the level; the real level token after them must."""
        arrays = raid._parse_mdstat(MDSTAT_STATE_TOKENS)
        self.assertEqual([a["name"] for a in arrays], ["md127", "md9", "md8"])
        md127, md9, md8 = arrays
        self.assertEqual(md127["status"], "active")
        self.assertEqual(md127["level"], "raid1")
        self.assertEqual([d["device"] for d in md127["devices"]],
                         ["sdg5", "sdg6"])
        self.assertEqual(md9["level"], "raid5")
        self.assertEqual([d["device"] for d in md9["devices"]],
                         ["sdc1", "sdd1", "sdb1", "sda1"])
        self.assertTrue(md9["devices"][1]["failed"])
        self.assertEqual(md8["level"], "raid10")
        self.assertEqual([d["device"] for d in md8["devices"]],
                         ["sde1", "sdf1", "sdg1", "sdh1"])
        # the state tokens themselves are not surfaced as level/status
        for a in arrays:
            self.assertNotIn("(", a["level"])
            self.assertNotIn(")", a["level"])


class SyncStateTests(unittest.TestCase):
    def test_idle_returns_none(self):
        a = {"name": "md0", "progress": ""}
        self.assertIsNone(_sync_with(a, "idle\n"))

    def test_sysfs_action_with_percent(self):
        a = {"name": "md0", "progress": "recovery = 12.3% (x/y)\n"}
        self.assertEqual(_sync_with(a, "recover\n"),
                         {"action": "recover", "percent": 12.3})

    def test_modern_progress_without_sysfs(self):
        a = {"name": "md9",
             "progress": "[>....................]  check =  10.5% (1/100)\n"}
        self.assertEqual(_sync_with(a, None),
                         {"action": "check", "percent": 10.5})

    def test_legacy_progress_without_sysfs(self):
        a = {"name": "md9", "progress": "recovery = 58560MB (20%)\n"}
        self.assertEqual(_sync_with(a, None),
                         {"action": "recovery", "percent": 20.0})

    def test_reshape_progress_without_sysfs(self):
        a = {"name": "md9", "progress": "reshape = 50%\n"}
        self.assertEqual(_sync_with(a, None),
                         {"action": "reshape", "percent": 50.0})

    def test_sysfs_action_only(self):
        a = {"name": "md0", "progress": ""}
        self.assertEqual(_sync_with(a, "reshape\n"),
                         {"action": "reshape", "percent": None})

    def test_idle_sysfs_with_progress_reports_progress(self):
        # race: sysfs still says idle but mdstat already shows progress
        a = {"name": "md0", "progress": "check =  1.0% (x/y)\n"}
        self.assertEqual(_sync_with(a, "idle\n"),
                         {"action": "check", "percent": 1.0})


class ExportDetailTests(unittest.TestCase):
    """QA-D6: detail must carry the REAL mdadm --export key=value pairs
    (MD_LEVEL, MD_UUID, MD_DEVICES, ...), never invented keys."""

    EXPORT_SAMPLE = ("MD_LEVEL=raid1\n"
                     "MD_UUID=abc-123-def\n"
                     "MD_DEVICES=/dev/sda1 /dev/sdb1\n"
                     "MD_METADATA=1.2\n")

    def _collect_with(self, mdstat: str, export_ok: bool, export_text: str):
        def fake_open(path, *a, **k):
            if path == "/proc/mdstat":
                return io.StringIO(mdstat)
            raise OSError(path)  # sysfs unreadable -> mdstat-only sync

        with mock.patch("builtins.open", fake_open), \
                mock.patch.object(raid, "have", lambda b: b == "mdadm"), \
                mock.patch.object(raid, "run",
                                  lambda argv: (export_ok, export_text, "")):
            return raid.collect()

    def test_detail_passthrough_real_keys(self):
        p = self._collect_with(MDSTAT_SAMPLE, True, self.EXPORT_SAMPLE)
        det = p["arrays"][0]["detail"]
        self.assertEqual(det["MD_LEVEL"], "raid1")
        self.assertEqual(det["MD_UUID"], "abc-123-def")
        self.assertEqual(det["MD_DEVICES"], "/dev/sda1 /dev/sdb1")
        # mdadm --export emits no state key; detail must not invent one
        self.assertNotIn("state", det)
        self.assertNotIn("raid_disks", det)

    def test_detail_none_when_mdadm_unavailable_or_failing(self):
        p = self._collect_with(MDSTAT_SAMPLE, False, "")
        self.assertIsNone(p["arrays"][0]["detail"])
        self.assertIsNone(p["arrays"][1]["detail"])

    def test_sync_still_computed_with_detail(self):
        p = self._collect_with(MDSTAT_SAMPLE, True, self.EXPORT_SAMPLE)
        # md1 carries the "check = 10.5%" progress line of MDSTAT_SAMPLE
        self.assertEqual(p["arrays"][1]["sync"],
                         {"action": "check", "percent": 10.5})
        self.assertIsNone(p["arrays"][0]["sync"])


if __name__ == "__main__":
    unittest.main()
