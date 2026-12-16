"""Synthetic-input unit tests for parsers that don't need a live host."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from stadmin.probes.filesystems import _parse_export  # noqa: E402
from stadmin.probes.raid import _parse_mdstat  # noqa: E402


class FilesystemParseTests(unittest.TestCase):
    def test_export_blocks(self):
        sample = (
            "/dev/sda1: UUID=\"abcd\" TYPE=\"ext4\" VERSION=\"1.0\"\n"
            'LABEL="root"\n\n'
            '/dev/sdb1: UUID="1234" TYPE="xfs"\n'
        )
        fs = _parse_export(sample)
        self.assertEqual(len(fs), 2)
        self.assertEqual(fs[0]["device"], "/dev/sda1")
        self.assertEqual(fs[0]["fstype"], "ext4")
        self.assertEqual(fs[1]["fstype"], "xfs")

    def test_empty(self):
        self.assertEqual(_parse_export(""), [])


class MdstatParseTests(unittest.TestCase):
    MDSTAT = (
        "Personalities : [raid1] [raid6]\n"
        "md0 : active raid1 sda1[0] sdb1[1](F)\n"
        "      19531008 blocks super 1.2 [2/1] [U_]\n"
        "\n"
        "md127 : inactive sdc1[2] (S)\n"
        "      9765624 blocks super 1.2\n"
        "\n"
        "unused devices: <none>\n"
    )

    def test_arrays(self):
        arrays = _parse_mdstat(self.MDSTAT)
        self.assertEqual(len(arrays), 2)
        md0 = arrays[0]
        self.assertEqual(md0["name"], "md0")
        self.assertEqual(md0["level"], "raid1")
        self.assertEqual(md0["status"], "active")
        failed = {d["device"]: d["failed"] for d in md0["devices"]}
        self.assertEqual(failed, {"sda1": False, "sdb1": True})
        self.assertEqual(arrays[1]["status"], "inactive")


if __name__ == "__main__":
    unittest.main()
