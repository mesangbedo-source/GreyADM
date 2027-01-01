"""Agent-B independent acceptance tests — Stage-1 surfaces.

Initially written against commit 3773352; re-verified against A's fix
commit 12353a5 (QA-D1 stdout display, QA-D2 partition-level replace,
QA-D4 warning-before-confirm).  tuiwright-driven, keyboard-only, same
harness as tests/test_tw_round1.py.  Run in a DEDICATED process (never
concurrently with the pexpect suite):

    sudo -n env PYTHONPATH=src .venv/bin/python -m pytest -q \
        -p no:cacheprovider tests/test_tw_acceptance_stage1.py

Why root for the Btrfs tests: the btrfs probe enumerates via
`btrfs filesystem show`, which cannot read the OS device unprivileged
(/dev/vda2 is root:disk 0660 in this guest), so the "Device stats" entry
is only reachable when the app runs as root.  The RAID-table and
Replace-member tests are user-safe under either uid.

Acceptance criteria (mission): every visible menu item performs its
function.  "Device stats" must therefore DISPLAY the per-device error
counters it collects — cross-checked against native `btrfs device stats`,
never against the app's own message.
"""
from __future__ import annotations

import os
import glob
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tuiwright import TuiSession

from tw_helpers import App

pytestmark = pytest.mark.asyncio

SRC = str(Path(__file__).resolve().parent.parent / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)


def sh(*cmd: str, sudo: bool = False) -> str:
    argv = (["sudo", "-n"] + list(cmd)) if sudo else list(cmd)
    return subprocess.run(argv, capture_output=True, text=True).stdout


async def session_app() -> App:
    tui = TuiSession()
    app = App(tui, cols=140, rows=40)
    await app.open()
    return app


def _root_fs_device() -> str:
    """Ground truth: the block device backing '/' (native, not the app)."""
    src = sh("findmnt", "-no", "SOURCE", "/").strip()
    dev = src.split("[")[0]
    return dev


# ------------------------------------------------------- Btrfs Device stats
@pytest.mark.skipif(os.geteuid() != 0,
                    reason="btrfs probe needs root to enumerate the OS fs "
                           "(/dev/vda2 is root:disk); run this file as root")
async def test_btrfs_device_stats_displays_counters():
    """Btrfs > Filesystems > <fs> > Device stats must SHOW the counters.

    The op is read-only; acceptance is the counters being visible on
    screen, cross-checked against native `btrfs device stats /`.
    """
    dev = _root_fs_device()
    assert dev, "cannot resolve '/' device natively"
    native = sh("btrfs", "device", "stats", "/", sudo=True)
    fields = [line.split("].")[1].split()[0] for line in native.splitlines()
              if "]." in line]
    assert fields, f"native btrfs device stats produced no counters: {native!r}"

    app = await session_app()
    try:
        await app.open_module("Btrfs")
        labels = await app.menu_labels_stable()
        assert "Filesystems" in labels, labels
        await app.choose("Filesystems")
        # filesystem picker (search_menu) — pick the only/first entry
        await app.settle(400)
        await app.tui.press("enter")
        await app.settle(400)
        menu = await app.menu_labels_stable()
        assert "Device stats" in menu, f"subvolume menu lacks the entry: {menu}"
        await app.choose("Device stats")
        # preview box -> confirm (default No; answer Yes explicitly)
        got = await app.wait_until(lambda: "Execute this operation?" in app.text()
                                   or "btrfs device stats" in app.text())
        assert got, "no execution preview shown for Device stats"
        await app.tui.press("y")
        await app.settle(600)
        shown = app.text()
        # the op ran:
        assert app.alive(), "app died during Device stats"
        # acceptance: the counters themselves must be visible, matching
        # native ground truth — not just an "OK" message.
        missing = [f for f in fields if f not in shown]
        assert not missing, (
            f"Device stats ran but the counters are not displayed; "
            f"native fields {fields} missing from screen: {missing}")
        assert dev in shown, f"device path {dev} not shown"
    finally:
        await app.tui.stop()


@pytest.mark.skipif(os.geteuid() != 0, reason="needs root (btrfs probe)")
async def test_btrfs_device_stats_cancel_at_confirm():
    """Cancelling at the confirm prompt must not execute and must return."""
    app = await session_app()
    try:
        await app.open_module("Btrfs")
        await app.choose("Filesystems")
        await app.settle(400)
        await app.tui.press("enter")
        await app.settle(400)
        menu = await app.menu_labels_stable()
        assert "Device stats" in menu, menu
        await app.choose("Device stats")
        got = await app.wait_until(lambda: "Execute this operation?" in app.text())
        assert got, "no confirm prompt"
        await app.esc()                    # confirm: Esc = No/cancel
        await app.settle(300)              # app.esc() already waits ESCDELAY
        assert app.alive()
        labels = app.menu_labels()
        assert "Device stats" in labels, \
            f"cancel did not return to the subvolume menu: {labels}"
    finally:
        await app.tui.stop()


@pytest.mark.skipif(os.geteuid() != 0, reason="needs root (btrfs probe)")
async def test_btrfs_menu_lists_os_filesystem_with_device():
    """Module menu must list the OS btrfs fs with its device path.

    Cross-checked against native `btrfs filesystem show` (sudo).
    """
    dev = _root_fs_device()
    native = sh("btrfs", "filesystem", "show", sudo=True)
    assert dev in native, "native show does not list / device — premise broken"
    app = await session_app()
    try:
        await app.open_module("Btrfs")
        labels = await app.menu_labels_stable()
        assert any(l == "(no label)" or l in native for l in labels), \
            f"OS filesystem not listed: {labels}"
        # descriptions carry device paths (round-1 contract)
        assert dev in app.text() or "/dev/" in app.text(), \
            "module menu lost device paths"
    finally:
        await app.tui.stop()


# ------------------------------------------------------- RAID sync column
@pytest.mark.skipif(
    not shutil.which("mdadm") or not glob.glob("/dev/md*"),
    reason="no mdadm/no md device: MD RAID table absent by design "
           "(message-box unavailable state); environmental (class F)")
async def test_raid_menu_replace_member_and_sync_column():
    """Partitioner > Software RAID: new 'Replace member' entry present and
    the inventory table carries the sync column (Stage-1 surfaces)."""
    app = await session_app()
    try:
        await app.open_module("Expert Partitioner")
        await app.choose("Software RAID")
        labels = await app.menu_labels_stable()
        assert "Replace member" in labels, f"menu lacks Replace member: {labels}"
        assert "Show table" in labels, labels
        await app.choose("Show table")
        await app.settle(800)
        assert app.alive(), "app died showing the MD RAID table"
        shown = app.text()
        assert "MD RAID" in shown, shown[:400]
        assert "sync" in shown, \
            "RAID inventory table has no sync column (Stage-1 feature)"
        # leave cleanly
        await app.tui.press("escape")
        await app.settle(300)
        assert app.alive()
    finally:
        await app.tui.stop()


async def test_replace_member_cancel_at_array_prompt():
    """Replace member: Esc at the 'Array device:' prompt returns to the
    RAID menu without side effects."""
    app = await session_app()
    try:
        await app.open_module("Expert Partitioner")
        await app.choose("Software RAID")
        labels = await app.menu_labels_stable()
        assert "Replace member" in labels, labels
        await app.choose("Replace member")
        got = await app.wait_until(lambda: "Array device:" in app.text())
        assert got, "no 'Array device:' prompt"
        await app.esc()                    # cancel text input
        await app.settle(300)
        assert app.alive()
        labels2 = app.menu_labels()
        assert "Replace member" in labels2, \
            f"cancel did not return to the RAID menu: {labels2}"
    finally:
        await app.tui.stop()


async def test_replace_member_hard_rule_refuses_os_disk():
    """Replace member with the OS disk (no stable ID) must be refused by
    the hard rule — the TUI must not offer kernel-letter manipulation."""
    app = await session_app()
    try:
        await app.open_module("Expert Partitioner")
        await app.choose("Software RAID")
        labels = await app.menu_labels_stable()
        assert "Replace member" in labels, labels
        await app.choose("Replace member")
        await app.wait_until(lambda: "Array device:" in app.text())
        await app.tui.press("enter")       # default /dev/md0
        got = await app.wait_until(
            lambda: "member to replace" in app.text())
        assert got, "no member prompt"
        await app.tui.type("vda")
        await app.tui.press("enter")
        refused = await app.wait_until(
            lambda: "Operation refused" in app.text()
            or "stable disk ID" in app.text())
        assert refused, \
            f"hard rule did not refuse vda (no stable ID): {app.text()[:300]!r}"
        assert app.alive()
        await app.esc()                           # dismiss message box
        await app.settle(200)
    finally:
        await app.tui.stop()


# ------------------------------------------------- QA-D2 + QA-D4 (12353a5)
_BYID_A_PART = "/dev/disk/by-id/ata-QEMU_HARDDISK_EXAMPLE0002-part1"
_BYID_B_PART = "/dev/disk/by-id/ata-QEMU_HARDDISK_EXAMPLE0003-part1"


async def test_replace_member_partition_level_and_warning_order():
    """QA-D2: the new member can be a PARTITION-level stable ID (the
    single-disk multi-partition RAID case the feature exists for), via
    'Enter device (disk or partition)'.  QA-D4: the op's non-redundancy
    warning is displayed BEFORE the confirmation box; cancel at confirm
    executes nothing and returns to the RAID menu."""
    app = await session_app()
    try:
        await app.open_module("Expert Partitioner")
        await app.choose("Software RAID")
        await app.choose("Replace member")
        got = await app.wait_until(lambda: "Array device:" in app.text())
        assert got, "no 'Array device:' prompt"
        await app.tui.press("enter")               # default /dev/md0
        got = await app.wait_until(
            lambda: "member to replace" in app.text())
        assert got, "no old-member prompt"
        await app.tui.type(_BYID_A_PART)           # stable ID -> accepted
        await app.tui.press("enter")
        got = await app.wait_until(lambda: "New member" in app.text())
        assert got, "no 'New member' choice menu (QA-D2 regression)"
        await app.choose("Enter device (disk or partition)")
        got = await app.wait_until(
            lambda: "New member (kernel name or stable ID):" in app.text())
        assert got, "no new-member prompt"
        await app.tui.type(_BYID_B_PART)           # partition-level ID
        await app.tui.press("enter")
        # QA-D4: warning box FIRST (before any confirmation prompt)
        warned = await app.wait_until(
            lambda: "Removes a member" in app.text())
        assert warned, \
            f"op warning not displayed before confirmation: " \
            f"{app.text()[:300]!r}"
        assert "Execute this operation?" not in app.text(), \
            "confirmation appeared before the warning box (QA-D4 order)"
        await app.esc()                           # dismiss warning box
        got = await app.wait_until(
            lambda: "Execute this operation?" in app.text())
        assert got, "no confirmation after warning"
        await app.esc()                           # cancel: nothing runs
        await app.settle(300)
        assert app.alive()
        labels = app.menu_labels()
        assert "Replace member" in labels, \
            f"cancel did not return to the RAID menu: {labels}"
    finally:
        await app.tui.stop()


async def test_replace_member_hard_rule_refuses_letter_new_member():
    """QA-D2 hard rule on the NEW leg: an unresolvable kernel-letter new
    member is refused exactly like the old leg.

    TW-005 fix: the typed letter must name a device with NO stable ID on any
    host (e.g. /dev/loop0, which carries no udev by-id link on any Linux
    guest — UB-001). Where the typed letter exists in the probe inventory
    (e.g. a leftover partition with a by-id link), _stable_ref resolves it
    to the stable ID by design and the flow correctly continues into the
    warning/confirm step — that is not a hard-rule violation."""
    app = await session_app()
    try:
        await app.open_module("Expert Partitioner")
        await app.choose("Software RAID")
        await app.choose("Replace member")
        await app.wait_until(lambda: "Array device:" in app.text())
        await app.tui.press("enter")               # default /dev/md0
        await app.wait_until(lambda: "member to replace" in app.text())
        await app.tui.type(_BYID_A_PART)
        await app.tui.press("enter")
        await app.wait_until(lambda: "New member" in app.text())
        await app.choose("Enter device (disk or partition)")
        await app.wait_until(
            lambda: "New member (kernel name or stable ID):" in app.text())
        # UB-001: /dev/sdg1 is NOT portable — on guests where sdg is a
        # partitioned fixture disk (e.g. Ubuntu 27.04: EXPERIMENTAL_DISK_SERIAL-part1 has a
        # stable by-id) the hard rule correctly ACCEPTS it.  Use a kernel
        # device that carries no udev stable ID on any Linux guest: loop
        # devices never expose /dev/disk/by-id links.
        await app.tui.type("/dev/loop0")           # kernel name, no stable ID
        await app.tui.press("enter")
        refused = await app.wait_until(
            lambda: "Operation refused" in app.text()
            or "stable disk ID" in app.text())
        assert refused, \
            f"hard rule did not refuse /dev/loop0 as new member: " \
            f"{app.text()[:300]!r}"
        assert app.alive()
        await app.esc()                           # dismiss refusal box
        await app.settle(200)
    finally:
        await app.tui.stop()