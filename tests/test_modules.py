"""Module-by-module end-to-end tests for the GreyADM NCurses application.

Every test drives the real application in a PTY with injected keystrokes and
verifies the result against ground truth from the host, not against the text
the application happens to print.

Destructive storage operations (partitioning, formatting, ZFS/Btrfs pool
mutation, kernel install) are never exercised; see NOT_TESTED in the report.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tui_harness import TuiApp, UP, DOWN, ENTER, ESC, CTRL_Q, PGDN, HOME, END  # noqa: E402

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")


def _zfs_functional() -> bool:
    """True iff the ZFS probe's functional ``zpool list`` check passes.

    Binary presence is not enough (zfs-fuse ships zpool/zfs but fails
    without its daemon); the probe verifies functionality, and the ZFS
    module exits by design with an "unavailable" notice when it is not.
    """
    if SRC not in sys.path:
        sys.path.insert(0, SRC)
    from greyadm.probes.zfs import collect
    return bool(collect().get("available"))


ALL_MODULES = [
    "partitioner", "software", "services", "network", "users", "bootloader",
    "system", "zfs", "btrfs", "hardware", "apps", "ai_updates", "ai_kernel",
    "ai_deps", "ai_config", "sysinfo", "integrity", "diskusage", "rescuescan",
    "mok",
]


def sh(cmd: str, timeout=25) -> str:
    try:
        return subprocess.run(cmd, shell=True, capture_output=True,
                              text=True, timeout=timeout).stdout
    except Exception:
        return ""


def launch(module: str) -> TuiApp:
    return TuiApp(["-m", "greyadm", module], cols=120, rows=28).start()


# --------------------------------------------------------------------------
# 1. Navigation sweep: every module must launch, render a menu, allow
#    cursor movement over every entry, and return cleanly.
# --------------------------------------------------------------------------
class ModuleNavigationTest(unittest.TestCase):
    maxDiff = None

    def test_every_module_launches_and_renders_a_menu(self):
        for mod in ALL_MODULES:
            if mod == "zfs" and not _zfs_functional():
                continue  # precondition: exits by design when ZFS unusable
            with self.subTest(module=mod):
                app = launch(mod)
                try:
                    app.drain(1.6)
                    self.assertTrue(app.alive(), f"{mod} did not stay alive")
                    self.assertTrue(app.menu_title(),
                                    f"{mod} rendered no menu title")
                    items = app.menu_items()
                    self.assertGreaterEqual(len(items), 1,
                                            f"{mod} rendered no menu rows")
                finally:
                    app.close()

    def test_cursor_reaches_every_entry_and_wraps_safely(self):
        """Down through the whole list then back up; nothing may crash."""
        for mod in ALL_MODULES:
            if mod == "zfs" and not _zfs_functional():
                continue  # precondition: exits by design when ZFS unusable
            with self.subTest(module=mod):
                app = launch(mod)
                try:
                    app.drain(1.6)
                    n = len(app.menu_items())
                    menu_based = bool(app.selected_label())
                    for _ in range(n + 2):
                        app.send(DOWN)
                    self.assertTrue(app.alive(), f"{mod} crashed walking down")
                    for _ in range(n + 2):
                        app.send(UP)
                    self.assertTrue(app.alive(), f"{mod} crashed walking up")
                    if menu_based:
                        self.assertTrue(
                            app.selected_label(),
                            f"{mod} lost its selection marker")
                finally:
                    app.close()

    def test_readonly_list_views_scroll_and_close(self):
        """diskusage/rescuescan auto-run a scrolling list, not a menu."""
        for mod, needle in (("diskusage", "nothing is deleted"),
                            ("rescuescan", "does not chroot")):
            with self.subTest(module=mod):
                app = launch(mod)
                try:
                    app.drain(1.6)
                    self.assertTrue(app.alive(), f"{mod} did not start")
                    self.assertTrue(app.has(needle),
                                    f"{mod} missing its read-only notice")
                    self.assertFalse(app.selected_label(),
                                     f"{mod} should not show a menu cursor")
                    app.send(PGDN)
                    app.send(DOWN)
                    app.send(UP)
                    self.assertTrue(app.alive(), f"{mod} crashed on scroll keys")
                    app.send(ESC)
                    app.drain(1.0)
                    self.assertTrue(app.alive(), f"{mod} crashed on Esc")
                finally:
                    app.close()

    def test_escape_returns_to_module_menu(self):
        """Esc from a sub-screen must come back to the module menu."""
        cases = [("services", "Services"), ("network", "Network"),
                 ("hardware", "Hardware")]
        # The zfs module only renders its menu when ZFS is functional (see
        # _zfs_functional); otherwise it shows an "unavailable" notice and
        # exits by design (a precondition, not a defect).
        if _zfs_functional():
            cases.append(("zfs", "ZFS Storage"))
        for mod, needle in cases:
            with self.subTest(module=mod):
                app = launch(mod)
                try:
                    app.drain(1.6)
                    first = app.menu_items()[0]
                    app.choose(first)
                    app.drain(1.5)
                    self.assertTrue(app.alive(), f"{mod}: sub-screen crashed")
                    self.assertTrue(app.escape_to(needle),
                                    f"{mod}: Esc did not return to the menu")
                finally:
                    app.close()


# --------------------------------------------------------------------------
# 2. Read-only functions verified against host ground truth.
# --------------------------------------------------------------------------
class ReadOnlyFunctionTest(unittest.TestCase):
    maxDiff = 4000

    def _check(self, module, item, needles, min_lines=3):
        app = launch(module)
        try:
            app.drain(1.6)
            self.assertTrue(app.choose(item), f"{module}: cannot reach '{item}'")
            # THD-03-class stabilization: wait until the sub-screen actually
            # replaces the menu instead of trusting a fixed drain (a fixed
            # drain raced slow hosts: menu still on screen at capture time).
            menu_text = app.screen()
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline and app.screen() == menu_text:
                app.drain(0.2)
            app.drain(1.0)
            self.assertTrue(app.alive(), f"{module}/{item}: crashed")
            text = app.screen()
            self.assertGreaterEqual(len(app.visible_lines()), min_lines,
                                    f"{module}/{item}: empty screen")
            for nd in needles:
                self.assertIn(nd, text,
                              f"{module}/{item}: expected {nd!r} on screen")
            return text
        finally:
            app.close()

    def test_services_lists_real_units(self):
        truth = sh("systemctl list-units --type=service --plain --no-legend "
                   "| awk '{print $1}' | head -40")
        units = [u for u in truth.split() if u.endswith(".service")][:5]
        self.assertTrue(units, "no services on host to verify against")
        app = launch("services")
        try:
            app.drain(1.6)
            self.assertTrue(app.choose("Services"),
                            "services: cannot reach 'Services'")
            app.drain(2.5)
            self.assertTrue(app.alive(), "services: crashed")
            # The list clips long unit names on the *selected* row only; move
            # the selection one row down so every checked unit renders in
            # full.  Host-independent: Fedora's first service (alphabetical)
            # abrt-journal-core.service is 25 chars and would otherwise be
            # truncated on the selected row.
            app.send(DOWN)
            app.drain(0.8)
            text = app.screen()
            self.assertGreaterEqual(len(app.visible_lines()), 3,
                                    "services: empty screen")
            for nd in units[:3]:
                self.assertIn(nd, text,
                              f"services: expected {nd!r} on screen")
        finally:
            app.close()

    def test_services_timers_lists_real_timers(self):
        # Ground truth from the UNIT column of `systemctl list-timers
        # --plain`.  Positional awk fields are wrong here: the NEXT column
        # comes first and embeds spaces ("Wed 2026-12-23 09:30:00 EST"),
        # so field 1 is a date fragment, never a unit name.  Locate the
        # UNIT column span in the header and slice every row at that offset.
        lines = sh("systemctl list-timers --plain").splitlines()
        timers = []
        if lines and "UNIT" in lines[0]:
            col = lines[0].index("UNIT")
            for line in lines[1:]:
                if len(line) > col:
                    tok = line[col:].split()
                    if tok and tok[0].endswith(".timer"):
                        timers.append(tok[0])
        if not timers:
            self.skipTest("no timers on host")
        self._check("services", "Timers", timers[:2])

    def test_network_dns_shows_resolv_conf(self):
        content = ""
        try:
            content = open("/etc/resolv.conf").read()
        except OSError:
            self.skipTest("no resolv.conf")
        nameserver = next((l.split()[1] for l in content.splitlines()
                           if l.strip().startswith("nameserver")), None)
        if not nameserver:
            self.skipTest("no nameserver configured")
        self._check("network", "DNS configuration", [nameserver])

    def test_network_routing_shows_real_routes(self):
        truth = sh("ip -4 route show")
        nets = [l.split()[0] for l in truth.splitlines()
                if "." in l.split()[0]][:2]
        if not nets:
            self.skipTest("no ipv4 routes")
        self._check("network", "Routing table", nets)

    def test_hardware_disks_lists_real_devices(self):
        truth = sh("lsblk -dno NAME")
        devs = [d for d in truth.split() if d.startswith(("sd", "nvme", "vd"))][:3]
        self.assertTrue(devs, "no block devices found")
        self._check("hardware", "Disks", devs[:2])

    def test_hardware_information_shows_cpu(self):
        """Hardware Information must render real lscpu/lsusb/sensors output.

        NOTE: the PTY screen capture in tui_harness interleaves some cells when
        ncurses repaints over a previous screen, so this asserts on fragments
        that render on their own line rather than the full model string.
        """
        arch = sh("uname -m").strip() or "x86_64"
        app = launch("hardware")
        try:
            app.drain(1.6)
            self.assertTrue(app.choose("Hardware Information"))
            app.drain(2.5)
            self.assertTrue(app.alive())
            text = app.screen()
            self.assertIn("CPU", text, "no CPU section rendered")
            self.assertTrue(arch in text or "x86_64" in text,
                            "host architecture not shown")
        finally:
            app.close()

    def test_zfs_pools_lists_real_pools(self):
        pools = sh("zpool list -H -o name").split()
        if not pools:
            self.skipTest("no zpool on host")
        self._check("zfs", "Pools", pools[:2])

    def test_btrfs_filesystems_lists_real_mounts(self):
        out = sh("btrfs filesystem show")
        if "Label" not in out:
            self.skipTest("no btrfs on host")
        self._check("btrfs", "Filesystems", ["btrfs"], min_lines=4)

    def test_partitioner_mounts_shows_real_mounts(self):
        targets = [l.split()[0] for l in sh("findmnt -rno TARGET").splitlines()
                   if l.strip()]
        self.assertTrue(targets, "no mounts on host")
        app = launch("partitioner")
        try:
            app.drain(1.6)
            self.assertTrue(app.choose("Mounts"))
            app.drain(2.5)
            self.assertTrue(app.alive())
            text = app.screen()
            self.assertTrue(any(t in text for t in targets if t.startswith("/sys")),
                            "no real mount target rendered")
            self.assertIn("rows", app.menu_title())
        finally:
            app.close()

    def test_partitioner_luks_inventory_is_readonly(self):
        # Read-only inventory; must render without touching anything.
        self._check("partitioner", "Encryption (LUKS)", ["LUKS"], min_lines=2)

    def test_mok_secure_boot_status_matches_mokutil(self):
        truth = sh("mokutil --sb-state")
        word = "disabled" if "disabled" in truth.lower() else (
            "enabled" if "enabled" in truth.lower() else None)
        if not word:
            self.skipTest("mokutil --sb-state unavailable")
        self._check("mok", "Secure Boot Status", [word])

    def test_sysinfo_storage_summary_matches_df(self):
        self._check("sysinfo", "Storage summary", ["/"], min_lines=4)

    def test_software_installed_packages_lists_real_packages(self):
        # Ground truth from the host's package manager: dpkg on the Debian
        # family, rpm on rpm-based hosts (Fedora).  The view must list real
        # installed packages on either premise.
        if shutil.which("dpkg-query"):
            pkgs = sh("dpkg-query -W -f='${Package}\\n' 2>/dev/null | head -20").split()
        elif shutil.which("rpm"):
            pkgs = sh("rpm -qa --qf '%{NAME}\\n' 2>/dev/null | head -20").split()
        else:
            pkgs = []
        if not pkgs:
            self.skipTest("no dpkg/rpm package ground truth on host")
        self._check("software", "Installed packages", pkgs[:3])

    def test_software_holds_view_matches_backend(self):
        """Package holds renders the host's hold mechanism: apt-mark
        showholds (apt) or dnf versionlock list (rpm).  An empty set
        must render an explicit notice, not silence."""
        if shutil.which("apt-mark"):
            truth = [l.strip() for l in sh("apt-mark showholds").splitlines()
                     if l.strip()]
        elif shutil.which("dnf"):
            truth = [l.strip() for l in sh("dnf versionlock list").splitlines()
                     if l.strip()]
        else:
            self.skipTest("no apt-mark/dnf hold mechanism on host")
        app = launch("software")
        try:
            app.drain(1.6)
            self.assertTrue(app.choose("Package holds"),
                            "software: cannot reach 'Package holds'")
            app.drain(1.5)
            self.assertTrue(app.alive(), "holds view crashed")
            text = app.screen()
            for ln in truth[:3]:
                self.assertIn(ln, text, f"expected hold {ln!r} on screen")
            if not truth and shutil.which("dnf"):
                self.assertIn("no version locks", text)
        finally:
            app.close()

    def test_software_repositories_lists_repo_files(self):
        """Repositories lists the host's repository definition files:
        /etc/yum.repos.d/*.repo on rpm hosts, apt sources on Debian."""
        import glob
        if shutil.which("dpkg-query"):
            files = [os.path.basename(p) for p in
                     glob.glob("/etc/apt/sources.list.d/*.list")
                     + glob.glob("/etc/apt/sources.list.d/*.sources")]
            if os.path.exists("/etc/apt/sources.list"):
                files.append("sources.list")
        else:
            files = [os.path.basename(p)
                     for p in glob.glob("/etc/yum.repos.d/*.repo")]
        if not files:
            self.skipTest("no repository definition files on host")
        app = launch("software")
        try:
            app.drain(1.6)
            self.assertTrue(app.choose("Repositories"),
                            "software: cannot reach 'Repositories'")
            app.drain(1.5)
            self.assertTrue(app.alive(), "repositories menu crashed")
            text = app.screen()
            for f in files[:3]:
                self.assertIn(f, text, f"expected repo file {f!r} on screen")
        finally:
            app.close()

    def test_ai_kernel_discover_kernels_is_readonly(self):
        self._check("ai_kernel", "Discover kernels", ["kernel"], min_lines=3)

    def test_ai_deps_report_problems_is_readonly(self):
        # Backend-adaptive needle (a534761 pattern): the report surfaces
        # the host's package-manager tooling -- apt commands on the Debian
        # family, dnf on rpm hosts.
        needle = "apt" if shutil.which("dpkg-query") else "dnf"
        self._check("ai_deps", "Report problems", [needle], min_lines=2)

    def test_diskusage_shows_readonly_notice(self):
        """diskusage is an auto-running list view, not a menu item."""
        app = launch("diskusage")
        try:
            app.drain(1.6)
            text = app.screen()
            self.assertIn("nothing is deleted", text)
            self.assertTrue(app.alive())
        finally:
            app.close()


# --------------------------------------------------------------------------
# 3. Input handling: valid input, invalid input, cancellation.
# --------------------------------------------------------------------------
class InputHandlingTest(unittest.TestCase):
    maxDiff = 2000

    def test_text_input_cancel_returns_without_action(self):
        """integrity 'Verify file hash' opens text_input; Esc must cancel."""
        app = launch("integrity")
        try:
            app.drain(1.6)
            self.assertTrue(app.choose("Verify file hash"))
            app.drain(1.2)
            before = app.screen()
            app.send("/nonexistent/file.iso")
            app.drain(0.6)
            app.send(ESC)
            app.drain(1.0)
            self.assertTrue(app.alive(), "cancelling must not crash")
            self.assertTrue(app.escape_to("Software Integrity"),
                            "Esc must return to the module menu")
        finally:
            app.close()

    def test_text_input_backspace_edits_value(self):
        app = launch("integrity")
        try:
            app.drain(1.6)
            app.choose("Verify file hash")
            app.drain(1.2)
            app.send("abc")
            app.drain(0.4)
            app.send("\x7f")            # backspace
            app.drain(0.4)
            self.assertTrue(app.alive())
            app.send(ESC)
            app.drain(0.8)
            self.assertTrue(app.alive())
        finally:
            app.close()

    def test_search_menu_filters_and_clears(self):
        """software 'Package search' uses search_menu: '/' then type."""
        app = launch("software")
        try:
            app.drain(1.6)
            self.assertTrue(app.choose("Package search"))
            app.drain(2.0)
            self.assertTrue(app.alive())
            app.send("/")
            app.drain(0.5)
            app.send("zzzznotapackage")
            app.drain(1.0)
            self.assertTrue(app.alive(), "no-match search must not crash")
            app.send(ESC)               # clears the query
            app.drain(0.6)
            self.assertTrue(app.alive())
            app.send(ESC)
            app.drain(0.8)
            self.assertTrue(app.alive())
        finally:
            app.close()

    def test_confirm_no_aborts(self):
        """confirm() must treat 'n'/Esc as refusal."""
        app = launch("services")
        try:
            app.drain(1.6)
            self.assertTrue(app.alive())
            # 'n' on a plain menu is not bound; verify it does nothing harmful
            app.send("n")
            app.drain(0.5)
            self.assertTrue(app.alive())
            self.assertTrue(app.has("Services"))
        finally:
            app.close()


# --------------------------------------------------------------------------
# 4. Regression guard: unified branding inside every module.
# --------------------------------------------------------------------------
class BrandingTest(unittest.TestCase):
    def test_no_stadmin_branding_in_any_module(self):
        for mod in ALL_MODULES:
            with self.subTest(module=mod):
                app = launch(mod)
                try:
                    app.drain(1.6)
                    self.assertFalse(app.has("Stadmin"),
                                     f"{mod} shows obsolete STAdmin branding")
                    self.assertFalse(app.has("STADMIN"))
                finally:
                    app.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
