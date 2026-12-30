"""Btrfs module: filesystem/subvolume/snapshot inventory and operations."""
from __future__ import annotations

import re

from greyadm.modules import register_module
from greyadm.modules.base import (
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
                 ("Device stats", "read/write/corruption error counters"),
                 ("Property", "set compression/ro/label"),
                 ("Send / Receive", "stream a subvolume to a file / receive"),
                 ("Back", "")]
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
            run_operation(ctx.stdscr, ctx, "btrfs_device_stats",
                          {"path": path}, ctx._colors)
        elif idx == 7:
            prop = menu(ctx.stdscr, "Property",
                        [("compression", ""), ("ro", ""), ("label", "")], ctx._colors)
            if prop >= 0:
                val = text_input(ctx.stdscr, f"Value for {['compression','ro','label'][prop]}:", True)
                if val:
                    run_operation(ctx.stdscr, ctx, "btrfs_property_set",
                                  {"path": path, "property": ["compression", "ro", "label"][prop],
                                   "value": val}, ctx._colors)
        elif idx == 8:
            action = menu(ctx.stdscr, "Send / Receive",
                          [("Send subvolume to file", "btrfs send"),
                           ("Receive stream into directory", "btrfs receive"),
                           ("Back", "")], ctx._colors)
            if action == 0:
                src = text_input(ctx.stdscr, "Subvolume to send:", True, path)
                if not src:
                    continue
                dest = text_input(ctx.stdscr, "Destination stream file:", True,
                                  "/tmp/greyadm-btrfs-send.img")
                if not dest:
                    continue
                args = {"subvolume": src, "destination": dest}
                parent = text_input(ctx.stdscr,
                                    "Incremental: parent subvolume (empty = full):",
                                    True)
                if parent:
                    args["parent"] = parent
                run_operation(ctx.stdscr, ctx, "btrfs_send", args, ctx._colors)
            elif action == 1:
                src = text_input(ctx.stdscr, "Stream file to receive:", True)
                if not src:
                    continue
                dest = text_input(ctx.stdscr,
                                  "Target directory (btrfs mountpoint):", True)
                if dest:
                    run_operation(ctx.stdscr, ctx, "btrfs_receive",
                                  {"source": src, "destination": dest},
                                  ctx._colors)


def _list_subvolumes(ctx: ModuleContext, mp: str):
    """Enumerate subvolumes of the btrfs filesystem containing `mp` via the
    privileged helper (read-only op).  Returns (subvols, error_message)."""
    import json
    from greyadm.core.execute import run_helper
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": "btrfs_subvolume_list",
                                    "args": {"path": mp}}]})
    res = run_helper(["--execute"], stdin=payload)
    if not res.get("ok"):
        msg = res.get("error") or res.get("aborted") or "helper failed"
        for r in res.get("results", []):
            if not r.get("ok"):
                msg = r.get("error") or msg
        return None, str(msg)
    from greyadm.core import btrfs_snapshot as bsv
    out = (res.get("results") or [{}])[0].get("stdout", "")
    return bsv.parse_subvolume_list(out), ""


def _snapshot_manager(ctx: ModuleContext) -> None:
    """Unified snapshot browser (P0.4): list subvolumes with Timeshift /
    snapshot markers, and resolve which subvolume owns a path.  Creation
    and deletion stay in the per-filesystem subvolume menu (they are real
    mutations that need their own confirmation flow)."""
    from greyadm.core import btrfs_snapshot as bsv
    while True:
        action = menu(ctx.stdscr, "Snapshot manager",
                      [("List subvolumes", "enumerate + Timeshift markers"),
                       ("Resolve path", "which subvolume owns a path"),
                       ("Back", "")], ctx._colors)
        if action in (-1, 2):
            return
        mp = text_input(ctx.stdscr, "Filesystem mount point:", False, "/")
        if not mp:
            continue
        subvols, err = _list_subvolumes(ctx, mp)
        if subvols is None:
            message_box(ctx.stdscr, "Snapshot manager", [f"ERROR: {err}"], ctx._colors)
            continue
        if action == 0:
            if not subvols:
                message_box(ctx.stdscr, "Snapshot manager",
                            [f"no subvolumes found at {mp}"], ctx._colors)
                continue
            s = bsv.summarize(subvols)
            rows = []
            for sv in subvols:
                if bsv.is_timeshift(sv):
                    kind = "timeshift"
                elif bsv.is_snapshot(sv):
                    kind = "snapshot"
                else:
                    kind = "subvolume"
                rows.append([str(sv["id"]), sv["path"], kind,
                             str(sv.get("top_level") or "")])
            list_view(ctx.stdscr,
                      f"Subvolumes at {mp}: total={s['total']} "
                      f"snapshots={s['snapshots']} timeshift={s['timeshift']}",
                      [("ID", 8), ("Path", 44), ("Type", 10), ("TopLvl", 6)],
                      rows, ctx._colors)
        else:  # resolve path
            if not subvols:
                message_box(ctx.stdscr, "Snapshot manager",
                            [f"no subvolumes found at {mp}"], ctx._colors)
                continue
            target = text_input(ctx.stdscr,
                                "Path relative to fs top level (e.g. @home/alice):",
                                False, "")
            if not target:
                continue
            sv = bsv.resolve_subvolume(subvols, target)
            if sv:
                message_box(ctx.stdscr, "Resolve path",
                            [f"{target} belongs to subvolume '{sv['path']}' "
                             f"(ID {sv['id']})"], ctx._colors)
            else:
                message_box(ctx.stdscr, "Resolve path",
                            [f"no subvolume at {mp} owns {target}"], ctx._colors)


def _restore_flow(ctx: ModuleContext) -> None:
    """Recovery: btrfs restore reads the device, writes to a fresh dir."""
    d = ctx.snapshot.get("probes", {}).get("disks", {})
    if not d.get("available"):
        message_box(ctx.stdscr, "Recover", ["disks probe unavailable"],
                    ctx._colors)
        return
    items = []
    for disk in d.get("disks", []):
        desc = f"{fmt_bytes(disk.get('size'))} {disk.get('model') or ''}".strip()
        # Hard rule: target the disk by its stable ID, never by kernel letter.
        if not disk.get("byid_path"):
            desc += "  [no stable ID]"
        items.append((disk.get("byid_path") or disk["path"], desc))
    items.append(("Back", ""))
    idx = search_menu(ctx.stdscr, "Device to recover FROM (read-only)", items,
                      ctx._colors)
    if idx < 0 or idx >= len(items) - 1:
        return
    dev = items[idx][0]
    dest = text_input(ctx.stdscr, "Recover into directory (created if missing, "
                      "must be empty):", True, "/tmp/greyadm-btrfs-restore")
    if not dest:
        return
    run_operation(ctx.stdscr, ctx, "btrfs_restore",
                  {"device": dev, "destination": dest}, ctx._colors)


def run_btrfs(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        b = _btrfs_snapshot(ctx)
        if not b.get("available"):
            message_box(ctx.stdscr, "Btrfs", [f"unavailable: {b.get('reason')}"], colors_ok)
            return
        items = [("Filesystems", "List Btrfs filesystems"),
                 ("Snapshot manager", "list/resolve subvolumes, Timeshift"),
                 ("Recover files", "btrfs restore from a damaged filesystem"),
                 ]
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
        elif idx == 1:
            _snapshot_manager(ctx)
        elif idx == 2:
            _restore_flow(ctx)
        else:
            fi = idx - 3
            if 0 <= fi < len(b.get("btrfs", [])):
                f = b["btrfs"][fi]
                label = f.get("label") or "(no label)"
                mounts = ctx.snapshot.get("probes", {}).get("mounts", {}).get("mounts", [])
                mp = next((m["target"] for m in mounts if label in str(m.get("source", ""))), "/")
                _subvolume_menu(ctx, mp)


register_module("btrfs", "Storage", "Btrfs",
                "Subvolumes, snapshots, balance, scrub, properties", run_btrfs)
