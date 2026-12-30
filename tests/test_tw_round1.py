"""Round 1 — end-to-end functional tests driven by **tuiwright**.

Every test drives the real GreyADM ncurses TUI under a PTY with keyboard
injection only (no source inspection, no direct function calls).  Where an
independent system command can confirm what the screen claims, the test
asserts against that command's output rather than the app's own message.

Environment notes (measured, not assumed):
* ``TERM=linux`` is used because this host's ``xterm-256color`` terminfo
  maps the plain Down key to ``\\E[1;2B``; with it, ncurses never assembles
  ``\\E[B`` and every arrow key degrades to a bare ESC.  Host quirk, not a
  GreyADM bug.
* Destructive operations (partitioning, formatting, pool destruction,
  package install/upgrade, MOK enrolment, kernel builds) are deliberately
  NOT exercised; they are listed in ``DESTRUCTIVE`` and reported as
  untested in the Round report.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tuiwright import TuiSession

from tw_helpers import App, registry

pytestmark = pytest.mark.asyncio


# ---------------------------------------------------------------- helpers
def sh(*cmd: str) -> str:
    return subprocess.run(cmd, capture_output=True, text=True).stdout


def _authoritative_hostnamectl(hc: str):
    """OBS-2: the authoritative hostname displayed by the view —
    hostnamectl's transient hostname when systemd reports one, else the
    static hostname (systemd omits the Transient line when Static is set
    and no transient exists: the Ubuntu/Debian post-reboot pattern)."""
    m = re.search(r"Transient hostname:\s*(\S+)", hc)
    if m:
        return m.group(1)
    m = re.search(r"Static hostname:\s*(\S+)", hc)
    return m.group(1) if m else None


def _zfs_functional() -> bool:
    """True only if the probe's functional ``zpool list`` check passes.

    A broken zfs-fuse (binary present, daemon dead) reports unavailable
    and the ZFS module then exits by design with a notice — so tests that
    expect the ZFS menu must skip.
    """
    src = str(Path(__file__).resolve().parent.parent / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from greyadm.probes.zfs import collect
    return bool(collect().get("available"))


async def session_app() -> App:
    tui = TuiSession()
    app = App(tui, cols=140, rows=40)
    await app.open()
    return app


CATS, MODS = registry()

# Backend detection mirrors software._pkg_backend() (a534761 pattern):
# apt family when python-apt/dpkg-query tooling is present, rpm when only
# rpm/dnf exists.  Menu labels below adapt to the backend-rendered title.
_RPM_HOST = shutil.which("dpkg-query") is None and shutil.which("rpm") is not None

# (category, module title, [safe menu labels])
SAFE = {
    ("Storage", "Expert Partitioner"): ["Partitions", "LVM", "Software RAID",
                                        "Encryption (LUKS)", "Mounts"],
    ("Storage", "ZFS"): ["Pools", "Datasets"],
    ("Storage", "Btrfs"): ["Filesystems"],
    ("Software", "Software Management"): ["Installed packages", "Repositories",
                                          "Package holds"],
    ("Software", "Software Integrity"): ["Verify repo GPG config" if _RPM_HOST
                                         else "Verify APT repo signatures"],
    ("System", "Services"): ["Services", "Timers", "Unit files"],
    ("System", "Bootloader"): ["Boot loader (GRUB)", "Kernel", "EFI boot entries",
                               "System information"],
    ("System", "Quick System Info"): ["Full report", "Storage summary"],
    ("Network", "Network"): ["NetworkManager connections", "NetworkManager devices",
                             "DNS configuration", "Routing table"],
    ("Security", "Users & Security"): ["Users", "Groups", "Password policy",
                                       "AppArmor"],
    ("Security", "Secure Boot and MOK"): ["Secure Boot Status", "List Enrolled MOKs",
                                          "List Pending Enrollments"],
    ("Hardware", "Hardware"): ["Hardware Information", "Disks", "GPU Information"],
    ("Virtualisation", "Virtualisation & Containers"): ["Virtual machines (libvirt)"],
    ("Artificial Intelligence", "Software Updates"): ["Package updates" if _RPM_HOST
                                                      else "APT updates"],
    ("Artificial Intelligence", "Kernel Management"): ["Discover kernels"],
    ("Artificial Intelligence", "Dependency Resolution"): ["Report problems"],
}

DESTRUCTIVE = {
    "Expert Partitioner": "format/partition/create — destroys data",
    "ZFS": "pool/dataset create, destroy, send",
    "Btrfs": "balance, scrub, snapshot delete, device remove",
    "Software Management": "update/upgrade/clean/codec install",
    "Bootloader": "grub install/config write",
    "System": "hostname/time/sysctl writes",
    "Secure Boot and MOK": "Enroll MOK / enroll pending key",
    "AI Kernel Management": "download, configure, build, install kernel",
    "AI Dependency Resolution": "Apply repair (OK)",
    "AI Configuration": "provider create/remove",
    "Network": "WireGuard/SSH/NFS/Samba management, WoL",
}


# ------------------------------------------------------- control centre
async def test_launch_and_branding():
    app = await session_app()
    try:
        assert "GreyADM Control Centre" in app.rows()[0]
        assert "[Host:" in app.text()
        assert app.pane_labels("cats")[:1] == ["Storage"]
    finally:
        await app.tui.stop()


async def test_every_category_lists_expected_modules():
    app = await session_app()
    try:
        for cat in CATS:
            await app.goto_category(cat)
            # wait for STABLE labels: pane rendering is progressive and
            # wait_until's first non-empty capture can be partial under
            # full-suite load (observed: Storage captured as
            # ['Expert Partitioner'] only — test-side timing, fixed here)
            got = None
            prev = None
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                cur = app.pane_labels("mods")
                if cur and cur == prev:
                    got = cur
                    break
                prev = cur
                await app.settle(150)
            assert got == MODS[cat], f"{cat}: {got} != {MODS[cat]}"
    finally:
        await app.tui.stop()


async def test_quit_from_categories():
    app = await session_app()
    await app.tui.press("q")
    await app.settle(500)
    assert not app.alive(), "q at the top level must quit"


@pytest.mark.parametrize("key", ["down", "down", "up", "pageup", "home", "end"])
async def test_category_cursor_keys(key):
    app = await session_app()
    try:
        await app.tui.press(key)
        assert app.alive()
        assert app.selected_index("cats") >= 0
    finally:
        await app.tui.stop()


async def test_hosts_dialog_opens_and_returns():
    app = await session_app()
    try:
        await app.tui.press("h")
        await app.settle(200)
        assert app.alive()
        assert not app.in_centre or "Host" in app.text()
        await app.back_to_centre()
        assert app.in_centre
    finally:
        await app.tui.stop()


async def test_resize_smaller_then_larger():
    app = await session_app()
    try:
        await app.tui.resize(70, 20)
        await app.settle(200)
        assert app.alive()
        await app.tui.resize(140, 40)
        await app.settle(200)
        assert "GreyADM Control Centre" in app.rows()[0]
    finally:
        await app.tui.stop()


# ------------------------------------------------------- module sweep
@pytest.mark.parametrize("cat,title", [(c, t) for c, ts in MODS.items() for t in ts])
async def test_module_opens_and_returns(cat, title):
    if title == "ZFS" and not _zfs_functional():
        pytest.skip("ZFS module exits by design when ZFS is not functional")
    app = await session_app()
    try:
        await app.open_module(title)
        assert not app.in_centre, f"{title} did not open"
        assert app.alive(), f"{title} crashed"
        assert await app.back_to_centre(), f"{title} cannot be left with Esc"
    finally:
        await app.tui.stop()


# ------------------------------------------------------- module functions
@pytest.mark.parametrize("key", sorted(SAFE))
async def test_module_functions(key):
    cat, title = key
    if title == "ZFS" and not _zfs_functional():
        pytest.skip("ZFS module exits by design when ZFS is not functional")
    app = await session_app()
    try:
        await app.open_module(title)
        labels = app.menu_labels()
        assert labels, f"{title}: no menu rendered"
        for item in SAFE[key]:
            # re-open the module for every item: deterministic, and it also
            # proves the module can be entered and left repeatedly.
            await app.back_to_centre()
            await app.open_module(title)
            again = await app.menu_labels_stable()
            if again != labels:
                await app.back_to_centre()
                await app.open_module(title)
                again = await app.menu_labels_stable()
            assert again == labels, f"{title}: menu changed on re-entry ({again})"
            await app.choose(item)
            # some views shell out (inxi, lsblk, du); let them finish before
            # navigating, otherwise the next keys land mid-operation.
            await app.settle(2000)
            assert app.alive(), f"{title}/{item} killed the app"
            assert app.text().strip(), f"{title}/{item} rendered nothing"
    finally:
        await app.tui.stop()


# ------------------------------------------------- independent verification
async def test_zfs_pools_match_zpool():
    if not _zfs_functional():
        pytest.skip("ZFS not functional in this environment "
                    "(no OpenZFS, or zfs-fuse without its daemon)")
    app = await session_app()
    try:
        await app.open_module("ZFS")
        await app.choose("Pools")
        await app.settle(400)
        await app.settle(800)
        shown = app.text()
        pools = sh("zpool", "list", "-H", "-o", "name").split()
        if not pools:
            # FE-1 (D2, test-side per §5): host has working ZFS but no pools —
            # nothing to verify against; skip instead of asserting the premise.
            pytest.skip("host has no zpool; premise N/A (FE-1 skip guard)")
        for name in pools:
            assert name in shown, f"pool {name!r} (zpool list) missing from ZFS view"
    finally:
        await app.tui.stop()


async def test_btrfs_filesystems_match_btrfs():
    if not shutil.which("btrfs"):
        pytest.skip("btrfs-progs not installed in this environment")
    app = await session_app()
    try:
        await app.open_module("Btrfs")
        menu_text = app.text()
        await app.choose("Filesystems")
        await app.settle(1000)
        await app.settle(800)
        shown = app.text()
        labels = []
        for line in sh("btrfs", "filesystem", "show").splitlines():
            if line.startswith("Label:"):
                lab = line[len("Label:"):].split("uuid:")[0].strip().strip(chr(39))
                labels.append("(no label)" if lab in ("none", "") else lab)
        if not labels:
            pytest.skip("no btrfs filesystems present; test premise invalid")
        for lab in labels:
            assert lab in shown, f"filesystem {lab!r} (btrfs filesystem show) missing"
        # the module menu itself carries the device paths
        assert "/dev/" in menu_text, "module menu lost device paths"
    finally:
        await app.tui.stop()


async def test_partitions_match_lsblk():
    app = await session_app()
    try:
        await app.open_module("Expert Partitioner")
        await app.choose("Partitions")
        await app.settle(800)
        # Ground truth: lsblk's real partitions and the disk owning each.
        parts, owner = [], None
        for line in sh("lsblk", "-ln", "-o", "NAME,TYPE,PKNAME").splitlines():
            f = line.split()
            if len(f) == 3 and f[1] == "part" and not f[0].startswith("loop"):
                parts.append(f[0])
                owner = owner or (f[2] if f[2] != "-" else None)
        assert parts and owner, "no real partitions found; test premise invalid"
        # The view opens as a disk-selection menu (search_menu: all disks
        # in probe order — `lsblk -dln` disks-only order — first item
        # preselected).  Move to the disk that actually OWNS the
        # partitions: probe order is not guaranteed to put a partitioned
        # disk first (QA-D3 — the old "first disk" premise failed
        # deterministically whenever an unpartitioned experimental disk
        # enumerated first).
        disks = [f[0] for f in
                 (line.split() for line in
                  sh("lsblk", "-dln", "-o", "NAME,TYPE").splitlines())
                 if len(f) == 2 and f[1] == "disk"]
        assert owner in disks, f"partition-owning disk {owner} not enumerated"
        for _ in range(disks.index(owner)):
            await app.tui.press("down")
            await app.settle(80)
        await app.tui.press("enter")
        await app.settle(1500)
        assert any(p in app.text() for p in parts), \
            f"none of lsblk's partitions {parts} appear in the Partitions view"
    finally:
        await app.tui.stop()


async def test_services_match_systemctl():
    app = await session_app()
    try:
        await app.open_module("Services")
        await app.choose("Services")
        await app.settle(600)
        assert app.alive()
        assert "Services" in app.rows()[0], app.rows()[0][:60]
        first_page = app.text()
        units = [u.split()[0] for u in
                 sh("systemctl", "list-units", "--type=service", "--plain",
                    "--no-legend").splitlines()[:40]]
        assert any(u in first_page for u in units), \
            "no unit from `systemctl list-units` appears on the first page"
    finally:
        await app.tui.stop()


async def test_vms_match_virsh():
    if not shutil.which("virsh"):
        pytest.skip("virsh not available (guest environment)")
    app = await session_app()
    try:
        await app.open_module("Virtualisation & Containers")
        await app.choose("Virtual machines (libvirt)")
        await app.settle(800)
        # Ground truth: every domain virsh reports must appear in the module
        # view.  (The previous "n >= 40" threshold was an author-host premise
        # from a busy machine — not portable to other hosts; QA 2026-12-30.)
        listing = sh("virsh", "list", "--all")
        names = [l.split()[1] for l in listing.splitlines()
                 if l.strip() and not l.strip().startswith(("Id", "---"))]
        shown = app.text()
        for name in names:
            assert name in shown, f"domain {name!r} (virsh list --all) missing from module view"
        assert app.alive()
    finally:
        await app.tui.stop()


async def test_secure_boot_status_matches_mokutil():
    app = await session_app()
    try:
        await app.open_module("Secure Boot and MOK")
        await app.choose("Secure Boot Status")
        await app.settle(500)
        r = subprocess.run(["mokutil", "--sb-state"], capture_output=True, text=True)
        truth = (r.stdout + r.stderr).strip().lower()
        shown = app.text().lower()
        first = truth.split()[0] if truth.split() else "\x00"
        assert ("secureboot" in shown or "not supported" in shown
                or first in shown), f"mokutil says {truth!r}"
    finally:
        await app.tui.stop()


async def test_hostname_matches_hostnamectl():
    app = await session_app()
    try:
        await app.open_module("System")
        await app.choose("Hostname")
        await app.settle(400)
        # TW-006 fix + OBS-2: the module renders `hostnamectl` output; the
        # ground truth is the authoritative displayed value — the transient
        # hostname when systemd reports one, else the static hostname
        # (systemd omits the Transient line when Static is set and no
        # transient exists).  On openSUSE `hostname` returns the FQDN,
        # which the view does not print verbatim.
        hc = sh("hostnamectl")
        real = _authoritative_hostnamectl(hc)
        assert real is not None, \
            f"hostnamectl reports no hostname at all: {hc[:200]!r}"
        assert real in app.text(), f"hostname {real!r} not shown"
        # cancel must not change anything
        await app.tui.press("escape")
        await app.settle(200)
        hc2 = sh("hostnamectl")
        real2 = _authoritative_hostnamectl(hc2)
        assert real2 == real, "hostname changed after cancel"
    finally:
        await app.tui.stop()
