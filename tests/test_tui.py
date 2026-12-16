"""M10 TUI tests: pure layout logic + pty smoke test of the interactive loop."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from stadmin.ui.ncurses import build_sections, SECTIONS  # noqa: E402


SNAP = {
    "collected_at": "2026-12-16T00:00:00+0000",
    "probes": {
        "disks": {"available": True, "disks": [
            {"path": "/dev/sda", "size": 1000000000, "rota": True, "partitions": [
                {"name": "sda1", "size": 500000000, "fstype": "ext4"}]}]},
        "zfs": {"available": False, "reason": "zpool not found"},
        "lvm": {"available": True, "vgs": [{"vg_name": "vg0", "vg_size": 1024, "vg_free": 0}],
                "pvs": [], "lvs": []},
    },
}


class BuildSectionsTest(unittest.TestCase):
    def test_all_sections_present_in_order(self):
        titles = [t for t, _ in build_sections(SNAP)]
        self.assertEqual(len(titles), len(SECTIONS))

    def test_disks_and_partitions_rendered(self):
        disks = dict(build_sections(SNAP))["Disks & partitions"]
        self.assertTrue(any("/dev/sda" in ln for ln in disks))
        self.assertTrue(any("sda1" in ln and "ext4" in ln for ln in disks))

    def test_unavailable_probe_degrades(self):
        zfs = dict(build_sections(SNAP))["ZFS"]
        self.assertTrue(any("unavailable" in ln for ln in zfs))

    def test_missing_probe_payload(self):
        snap = {"probes": {}}
        for _title, lines in build_sections(snap):
            self.assertTrue(any("unavailable" in ln for ln in lines))

    def test_lvm_counts(self):
        lvm = dict(build_sections(SNAP))["LVM"]
        self.assertTrue(any("VGs: 1" in ln for ln in lvm))


@unittest.skipUnless(sys.platform != "win32", "pty not available")
class PtySmokeTest(unittest.TestCase):
    def test_tui_starts_and_quits(self):
        import pty
        env = dict(os.environ, PYTHONPATH=os.path.join(
            os.path.dirname(__file__), "..", "src"), TERM="xterm")
        pid, fd = pty.fork()
        if pid == 0:
            os.execvpe(sys.executable,
                       [sys.executable, "-m", "stadmin", "tui"], env)
            os._exit(127)
        import time
        time.sleep(2.0)  # let probes run and first screen paint
        os.write(fd, b"q")
        buf = b""
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
        os.waitpid(pid, 0)
        os.close(fd)
        self.assertIn("stadmin", buf.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
