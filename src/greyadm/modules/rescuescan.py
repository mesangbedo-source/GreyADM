"""Rescue scan module (Chroot Rescue Scan-inspired, read-only).

Idea adopted from MX Linux's chroot-rescue-mx (GPL-3.0): discover Linux
installations on the machine. GreyADM's version is strictly read-only
(detection only); it never chroots, mounts or modifies anything — chroot
rescue access is out of scope for GreyADM (documented). Runs through the
host-aware run(), so it also scans remote targets over SSH.
"""
from __future__ import annotations

import json

from greyadm.modules import register_module
from greyadm.modules.base import ModuleContext, list_view, message_box, run

LINUX_FSTYPES = {"ext2", "ext3", "ext4", "xfs", "btrfs", "f2fs", "jfs",
                 "zfs", "reiserfs"}


def parse_mounts(findmnt_json: str) -> list[list[str]]:
    """Pure: findmnt -J output -> detected Linux installation rows."""
    try:
        data = json.loads(findmnt_json)
    except json.JSONDecodeError:
        return []
    rows = []
    seen = set()
    for entry in data.get("filesystems", []):
        fstype = entry.get("fstype", "")
        target = entry.get("target", "")
        source = entry.get("source", "")
        if fstype not in LINUX_FSTYPES or not target.startswith("/"):
            continue
        key = (source, target)
        if key in seen:
            continue
        seen.add(key)
        rows.append([source or "?", fstype, target])
    return rows


def detect_distro(target: str) -> str:
    rc, out, _ = run(["sh", "-c",
                      f"cat {target}/etc/os-release 2>/dev/null | "
                      "grep -m1 PRETTY_NAME | cut -d= -f2 | tr -d '\"'"],
                     timeout=15)
    return out.strip() if rc == 0 and out.strip() else "(unknown)"


def run_rescuescan(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["findmnt", "-J", "-o", "SOURCE,FSTYPE,TARGET"],
                       timeout=30)
    if rc != 0:
        message_box(ctx.stdscr, "Rescue scan",
                    [f"findmnt failed: {err or out}"], colors_ok)
        return
    rows = parse_mounts(out)
    if not rows:
        message_box(ctx.stdscr, "Rescue scan",
                    ["no Linux filesystems detected on mounted targets"],
                    colors_ok)
        return
    enriched = [[r[0], r[1], r[2], detect_distro(r[2])] for r in rows]
    cols = [("device", 24), ("fstype", 10), ("mount point", 24),
            ("distro", 24)]
    message_box(ctx.stdscr, "Detected Linux installations (read-only)",
                ["  ".join(r) for r in enriched] +
                ["", "Detection only — GreyADM does not chroot, mount or "
                     "modify anything."], colors_ok)


register_module("rescuescan", "System", "Rescue Scan",
                "Detect Linux installations (read-only)", run_rescuescan)