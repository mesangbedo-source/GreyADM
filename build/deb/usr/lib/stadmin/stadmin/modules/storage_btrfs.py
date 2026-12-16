"""Btrfs module: filesystem/subvolume/snapshot inventory and operations."""
from __future__ import annotations

import re

from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, confirm, fmt_bytes, have, list_view, menu, message_box,
    run, run_operation, search_menu, text_input,
)


def _btrfs_snapshot(ctx: ModuleContext) -> dict:
    return ctx.snapshot.get("probes", {}).get("btrfs", {})


def _get_fs(ctx: ModuleContext):
    fs = _btrfs_snapshot(ctx).get("btrfs", [])
    items = [(f.get("label") or "(no label)",
              f"used={fmt_bytes(f.get('used_bytes'))} devices={len(f.get('devices', []))}")
             for f in fs]
    if not items:
        message_box(ctx.stdscr, "Btrfs", ["no Btrfs filesystems detected"], ctx._colors)
        return None
    idx = search_menu(ctx.stdscr, "Select Btrfs filesystem", items, ctx._colors)
    return items[idx][0] if idx >= 0 else None


def _subvolume_menu(ctx: ModuleContext, path: str) -> None:
    while True:
        items = [("Create subvolume", ""), ("Delete subvolume", "irreversible"),
                 ("Snapshot", "Create read-only snapshot"), ("Set default", "set-default subvolume"),
                 ("Balance", "start/stop/cancel/status"), ("Scrub", "start/cancel/status"),
                 ("Property", "set compression/ro/label"), ("Back", "")]
        idx = menu(ctx.stdscr, f"Btrfs {path}", items, ctx._colors)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            sv = text_input(ctx.stdscr, "Subvolume path (e.g. /mnt/data/subvol):", True)
            if sv:
                run_operation(ctx.stdscr, ctx, "btrfs_subvolume_create", {"path": sv}, ctx._colors)
        elif idx == 1:
            sv = text_input(ctx.stdscr, "Subvolume path to delete:", True)
            if sv and confirm(ctx.stdscr, f"Delete subvolume {sv}? This is irreversible.", ctx._colors):
                run_operation(ctx.stdscr, ctx, "btrfs_subvolume_delete", {"path": sv}, ctx._colors)
        elif idx == 2:
            src = text_input(ctx.stdscr, "Source subvolume:", True)
            if src:
                dest = text_input(ctx.stdscr, "Destination snapshot:", True)
                if dest:
                    run_operation(ctx.stdscr, ctx, "btrfs_subvolume_snapshot",
                                  {"source": src, "destination": dest, "readonly": True}, ctx._colors)
        elif idx == 3:
            subid = text_input(ctx.stdscr, "Subvolume ID (numeric):", True)
            if subid:
                run_operation(ctx.stdscr, ctx, "btrfs_subvolume_set_default",
                              {"subvolume_id": int(subid), "path": path}, ctx._colors)
        elif idx == 4:
            action = menu(ctx.stdscr, "Balance action",
                          [("start", ""), ("stop", ""), ("cancel", ""), ("status", "")], ctx._colors)
            if action >= 0:
                run_operation(ctx.stdscr, ctx, "btrfs_balance",
                              {"path": path, "action": ["start", "stop", "cancel", "status"][action]}, ctx._colors)
        elif idx == 5:
            action = menu(ctx.stdscr, "Scrub action",
                          [("start", ""), ("cancel", ""), ("status", "")], ctx._colors)
            if action >= 0:
                run_operation(ctx.stdscr, ctx, "btrfs_scrub",
                              {"path": path, "action": ["start", "cancel", "status"][action]}, ctx._colors)
        elif idx == 6:
            prop = menu(ctx.stdscr, "Property",
                        [("compression", ""), ("ro", ""), ("label", "")], ctx._colors)
            if prop >= 0:
                val = text_input(ctx.stdscr, f"Value for {['compression','ro','label'][prop]}:", True)
                if val:
                    run_operation(ctx.stdscr, ctx, "btrfs_property_set",
                                  {"path": path, "property": ["compression", "ro", "label"][prop],
                                   "value": val}, ctx._colors)


def run_btrfs(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        b = _btrfs_snapshot(ctx)
        if not b.get("available"):
            message_box(ctx.stdscr, "Btrfs", [f"unavailable: {b.get('reason')}"], colors_ok)
            return
        items = [("Filesystems", "List Btrfs filesystems")]
        for f in b.get("btrfs", []):
            label = f.get("label") or "(no label)"
            devs = ", ".join(d["path"] for d in f.get("devices", []))
            items.append((label, f"used={fmt_bytes(f.get('used_bytes'))} devs={devs[:40]}"))
        items.append(("Back", ""))
        idx = menu(ctx.stdscr, "Btrfs Storage", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            fs = _get_fs(ctx)
            if fs:
                # find mountpoint from snapshot
                mounts = ctx.snapshot.get("probes", {}).get("mounts", {}).get("mounts", [])
                # match by label or device
                mp = next((m["target"] for m in mounts if fs in str(m.get("source", ""))), "/")
                _subvolume_menu(ctx, mp)
        else:
            fi = idx - 1
            if 0 <= fi < len(b.get("btrfs", [])):
                f = b["btrfs"][fi]
                label = f.get("label") or "(no label)"
                mounts = ctx.snapshot.get("probes", {}).get("mounts", {}).get("mounts", [])
                mp = next((m["target"] for m in mounts if label in str(m.get("source", ""))), "/")
                _subvolume_menu(ctx, mp)


register_module("btrfs", "Storage", "Btrfs",
                "Subvolumes, snapshots, balance, scrub, properties", run_btrfs)
