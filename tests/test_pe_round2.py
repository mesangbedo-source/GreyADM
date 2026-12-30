"""Round 2 — pexpect-driven end-to-end tests for the GreyADM TUI.

Independent second driver (see `pe_helpers`): pexpect owns the PTY, pyte
only renders it.  Same safety rules as Round 1 — no destructive storage,
package or boot operations.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pe_helpers import GreyADM, sh          # noqa: E402
from greyadm.modules import MODULES, categories, load_all   # noqa: E402

load_all()
ORDER = categories()
MODS: dict[str, list[str]] = {}
for _m in MODULES:
    MODS.setdefault(_m["category"], []).append(_m["title"])

ALL = [(c, t) for c, ts in MODS.items() for t in ts]


def _zfs_functional() -> bool:
    """True only if the probe's functional ``zpool list`` check passes.

    A broken zfs-fuse (binary present, daemon dead) reports unavailable
    and the ZFS module then exits by design with a notice — so tests that
    expect the ZFS menu must skip.
    """
    from greyadm.probes.zfs import collect
    return bool(collect().get("available"))

# Backend detection mirrors software._pkg_backend() (a534761 pattern):
# apt family when python-apt/dpkg-query tooling is present, rpm when only
# rpm/dnf exists.  Menu labels below adapt to the backend-rendered title.
_RPM_HOST = shutil.which("dpkg-query") is None and shutil.which("rpm") is not None

SAFE = {
    ("Storage", "Expert Partitioner"): ["Partitions", "LVM", "Software RAID",
                                        "Encryption (LUKS)", "Mounts"],
    ("Storage", "ZFS"): ["Pools", "Datasets"],
    ("Storage", "Btrfs"): ["Filesystems"],
    ("Software", "Software Management"): ["Installed packages", "Repositories"],
    ("Software", "Software Integrity"): ["Verify repo GPG config" if _RPM_HOST
                                         else "Verify APT repo signatures"],
    ("System", "Services"): ["Services", "Timers", "Unit files"],
    ("System", "Bootloader"): ["Boot loader (GRUB)", "Kernel", "EFI boot entries"],
    ("System", "Quick System Info"): ["Full report", "Storage summary"],
    ("Network", "Network"): ["NetworkManager connections", "Routing table",
                             "DNS configuration"],
    ("Security", "Users & Security"): ["Users", "Groups", "AppArmor"],
    ("Security", "Secure Boot and MOK"): ["Secure Boot Status",
                                          "List Enrolled MOKs"],
    ("Hardware", "Hardware"): ["Hardware Information", "Disks"],
    ("Virtualisation", "Virtualisation & Containers"): ["Virtual machines (libvirt)"],
    ("Artificial Intelligence", "Software Updates"): ["Package updates" if _RPM_HOST
                                                      else "APT updates"],
    ("Artificial Intelligence", "Kernel Management"): ["Discover kernels"],
    ("Artificial Intelligence", "Dependency Resolution"): ["Report problems"],
    ("Artificial Intelligence", "AI Configuration"): ["Add provider from preset"],
}


@pytest.fixture
def app():
    a = GreyADM()
    yield a
    a.close()


def open_mod(a: GreyADM, cat: str, title: str):
    a.open_module(title, ORDER, cat, MODS[cat])


# ------------------------------------------------------------- control centre
def test_launch_branding(app):
    assert app.in_centre()
    assert "GreyADM Control Centre" in app.text
    assert "[Host:" in app.text
    assert app.selected_category(ORDER) == 0


def test_quit(app):
    app.send(b"q", wait=0.8)
    assert not app.alive


@pytest.mark.parametrize("key", [b"\x1b[B", b"\x1b[A", b"\x1b[5~", b"\x1b[6~",
                                 b"\x1b[1~", b"\x1b[4~"])
def test_cursor_keys(app, key):
    app.send(key, wait=0.5)
    assert app.alive
    assert app.in_centre()


def test_all_categories_list_expected_modules(app):
    for cat in ORDER:
        a = GreyADM()
        try:
            a.goto_category(cat, ORDER)
            rows = [r for r in a._screen.display[2:20]
                    if r.strip("│ ").startswith(("Expert", "ZFS", "Btrfs",
                                                 "Disk Usage", "Software",
                                                 "Package", "Services", "Boot",
                                                 "System", "Quick", "Rescue",
                                                 "Network", "Users", "Secure",
                                                 "Hardware", "GPU", "Virtual",
                                                 "Docker", "Podman", "APT",
                                                 "Kernel", "Latest", "Download",
                                                 "Prepare", "Configure", "Check",
                                                 "Build", "Install", "Driver",
                                                 "Logs", "Report", "Simulate",
                                                 "Investigate", "AI OK", "Apply",
                                                 "Add", "Test", "Refresh",
                                                 "Remove"))]
            assert rows, f"{cat}: no module rows rendered"
        finally:
            a.close()


@pytest.mark.parametrize("cat,title", ALL)
def test_module_opens_and_returns(app, cat, title):
    if title == "ZFS" and not _zfs_functional():
        pytest.skip("ZFS module exits by design when ZFS is not functional")
    open_mod(app, cat, title)
    assert app.alive, f"{title} crashed"
    assert not app.in_centre(), f"{title} did not open"
    assert app.back_to_centre(), f"{title} cannot be left"
    assert app.in_centre()


@pytest.mark.parametrize("key", sorted(SAFE))
def test_module_functions(app, key):
    cat, title = key
    if title == "ZFS" and not _zfs_functional():
        pytest.skip("ZFS module exits by design when ZFS is not functional")
    open_mod(app, cat, title)
    labels = app.menu_labels()
    assert labels, f"{title}: no menu"
    for item in SAFE[key]:
        assert item in labels, f"{title}: {item!r} not in {labels}"
        for _ in range(20):
            if app.selected_label() == item:
                break
            app.send(b"\x1b[B", wait=0.4)
        app.send(b"\r", wait=0.05)
        # Let variable-duration host commands (dnf check, repoquery, ...)
        # finish rendering before navigating: first-burst-then-quiet sync,
        # so no keys queue behind the flow (phase-4 key1 finding).
        app.settle_flow()
        assert app.alive, f"{title}/{item} killed the app"
        assert app.text.strip(), f"{title}/{item} rendered nothing"
        app.back_to_centre()
        assert app.alive


# ------------------------------------------------- independent verification
def test_zfs_pools_match_zpool(app):
    if not _zfs_functional():
        pytest.skip("ZFS not functional in this environment "
                    "(no OpenZFS, or zfs-fuse without its daemon)")
    open_mod(app, "Storage", "ZFS")
    assert "Pools" in app.menu_labels()
    truth = set(sh("zpool", "list", "-H", "-o", "name").split())
    shown = app.text
    for name in truth:
        assert name in shown, f"pool {name} missing"


def test_partitions_match_lsblk(app):
    open_mod(app, "Storage", "Expert Partitioner")
    for _ in range(20):
        if app.selected_label() == "Partitions":
            break
        app.send(b"\x1b[B", wait=0.4)
    app.send(b"\r", wait=1.2)
    truth = sh("lsblk", "-dln", "-o", "NAME").split()
    assert any(d in app.text for d in truth), \
        f"none of lsblk's disks {truth} appear in the disk list"


def test_vms_match_virsh(app):
    if not shutil.which("virsh"):
        pytest.skip("virsh not available (guest environment)")
    open_mod(app, "Virtualisation", "Virtualisation & Containers")
    for _ in range(20):
        if app.selected_label() == "Virtual machines (libvirt)":
            break
        app.send(b"\x1b[B", wait=0.4)
    app.send(b"\r", wait=1.5)
    # Ground truth: every domain virsh reports must appear in the module
    # view.  (The previous "n >= 40" threshold was an author-host premise
    # from a busy machine — not portable to other hosts; QA 2026-12-30.)
    listing = sh("virsh", "list", "--all")
    names = [l.split()[1] for l in listing.splitlines()
             if l.strip() and not l.strip().startswith(("Id", "---"))]
    shown = app.text
    for name in names:
        assert name in shown, \
            f"domain {name!r} (virsh list --all) missing from module view"
    assert app.alive


def test_secure_boot_matches_mokutil(app):
    open_mod(app, "Security", "Secure Boot and MOK")
    for _ in range(20):
        if app.selected_label() == "Secure Boot Status":
            break
        app.send(b"\x1b[B", wait=0.4)
    app.send(b"\r", wait=1.2)
    r = subprocess.run(["mokutil", "--sb-state"], capture_output=True, text=True)
    truth = (r.stdout + r.stderr).strip().lower()
    first = truth.split()[0] if truth.split() else "\x00"
    assert "secureboot" in app.text.lower() or first in app.text.lower()


def _authoritative_hostnamectl(hc: str):
    """OBS-2: the authoritative hostname displayed by the view —
    hostnamectl's transient hostname when systemd reports one, else the
    static hostname (systemd omits the Transient line when Static is set
    and no transient exists: the Ubuntu/Debian post-reboot pattern)."""
    import re as _re
    m = _re.search(r"Transient hostname:\s*(\S+)", hc)
    if m:
        return m.group(1)
    m = _re.search(r"Static hostname:\s*(\S+)", hc)
    return m.group(1) if m else None


def test_hostname_matches_hostnamectl(app):
    open_mod(app, "System", "System")
    for _ in range(20):
        if app.selected_label() == "Hostname":
            break
        app.send(b"\x1b[B", wait=0.4)
    app.send(b"\r", wait=1.0)
    # TW-006 fix + OBS-2: the module renders `hostnamectl` output; the
    # ground truth is the authoritative displayed value — the transient
    # hostname when systemd reports one, else the static hostname
    # (systemd omits the Transient line when Static is set and no
    # transient exists).  On openSUSE `hostname` returns the FQDN, which
    # the view does not print verbatim.
    hc = sh("hostnamectl")
    real = _authoritative_hostnamectl(hc)
    assert real is not None, \
        f"hostnamectl reports no hostname at all: {hc[:200]!r}"
    assert real in app.text
    app.esc()
    hc2 = sh("hostnamectl")
    real2 = _authoritative_hostnamectl(hc2)
    assert real2 == real, "hostname changed after cancel"


def test_users_match_passwd(app):
    open_mod(app, "Security", "Users & Security")
    for _ in range(20):
        if app.selected_label() == "Users":
            break
        app.send(b"\x1b[B", wait=0.4)
    app.send(b"\r", wait=1.2)
    assert app.alive
    assert "root" in app.text
