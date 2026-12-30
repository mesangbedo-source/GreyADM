"""ZFS module: pool/dataset inventory, scrub, properties, snapshots, and
pool/dataset operations via the helper."""
from __future__ import annotations

import re

from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, confirm, fmt_bytes, have, list_view, menu, message_box,
    run, run_operation, search_menu, text_input,
)


def _zfs_snapshot(ctx: ModuleContext) -> dict:
    return _snapshot(ctx).get("probes", {}).get("zfs", {})


def _snapshot(ctx: ModuleContext) -> dict:
    return ctx.snapshot


def _get_pool(ctx: ModuleContext):
    items = [(p["name"], f"{p.get('size')} {p.get('health')}") for p in _zfs_snapshot(ctx).get("pools", [])]
    if not items:
        message_box(ctx.stdscr, "ZFS pools", ["no pools detected"], ctx._colors)
        return None
    idx = search_menu(ctx.stdscr, "Select pool", items, ctx._colors)
    return items[idx][0] if idx >= 0 else None


def _get_dataset(ctx: ModuleContext):
    ds = _zfs_snapshot(ctx).get("datasets", [])
    items = [(d["name"], d.get("mountpoint", "")) for d in ds]
    idx = search_menu(ctx.stdscr, "Select dataset", items, ctx._colors)
    return items[idx][0] if idx >= 0 else None


def _pool_menu(ctx: ModuleContext, pool: str) -> None:
    while True:
        items = [("Properties", "Set pool property"), ("Scrub", "Start/stop/pause scrub"),
                 ("Status", "Detailed status"), ("Snapshot", "Create snapshot"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, f"Pool {pool}", items, ctx._colors)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            prop = menu(ctx.stdscr, "Property",
                        [("readonly", ""), ("autoexpand", ""), ("autoreplace", ""),
                         ("failmode", ""), ("Back", "")], ctx._colors)
            if prop >= 0 and prop < 4:
                val = text_input(ctx.stdscr, f"Value for {['readonly','autoexpand','autoreplace','failmode'][prop]}:", True)
                if val:
                    run_operation(ctx.stdscr, ctx, "zpool_set",
                                  {"pool": pool, "property": ["readonly", "autoexpand", "autoreplace", "failmode"][prop],
                                   "value": val}, ctx._colors)
        elif idx == 1:
            action = menu(ctx.stdscr, "Scrub action", [("start", ""), ("stop", ""), ("pause", "")], ctx._colors)
            if action >= 0:
                run_operation(ctx.stdscr, ctx, "zpool_scrub",
                              {"pool": pool, "action": ["start", "stop", "pause"][action]}, ctx._colors)
        elif idx == 2:
            rc, out, err = run(["zpool", "status", pool])
            message_box(ctx.stdscr, f"zpool status {pool}", out.splitlines() or [err], ctx._colors)
        elif idx == 3:
            name = text_input(ctx.stdscr, "Snapshot name (e.g. pool@snap):", True)
            if name:
                run_operation(ctx.stdscr, ctx, "zfs_snapshot", {"snapshot": name}, ctx._colors)


def _ds_menu(ctx: ModuleContext, ds: str) -> None:
    while True:
        items = [("Properties", "Set property"), ("Snapshot", "Create snapshot"),
                 ("Set mountpoint", "Change mountpoint"), ("Back", "")]
        idx = menu(ctx.stdscr, f"Dataset {ds}", items, ctx._colors)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            prop = menu(ctx.stdscr, "Property",
                        [("mountpoint", ""), ("compression", ""), ("quota", ""),
                         ("reservation", ""), ("atime", ""), ("Back", "")], ctx._colors)
            if prop >= 0 and prop < 5:
                val = text_input(ctx.stdscr, f"Value for {['mountpoint','compression','quota','reservation','atime'][prop]}:", True)
                if val:
                    run_operation(ctx.stdscr, ctx, "zfs_set",
                                  {"dataset": ds, "property": ["mountpoint", "compression", "quota", "reservation", "atime"][prop],
                                   "value": val}, ctx._colors)
        elif idx == 1:
            name = text_input(ctx.stdscr, f"Snapshot name (e.g. {ds}@snap):", True)
            if name:
                run_operation(ctx.stdscr, ctx, "zfs_snapshot", {"snapshot": name}, ctx._colors)
        elif idx == 2:
            mp = text_input(ctx.stdscr, "New mountpoint:", True)
            if mp:
                run_operation(ctx.stdscr, ctx, "zfs_set",
                              {"dataset": ds, "property": "mountpoint", "value": mp}, ctx._colors)


def run_zfs(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        z = _zfs_snapshot(ctx)
        if not z.get("available"):
            message_box(ctx.stdscr, "ZFS", [f"unavailable: {z.get('reason')}"], colors_ok)
            return
        items = [("Pools", "Pool list and management")]
        for p in z.get("pools", []):
            items.append((f"Pool: {p['name']}", f"{p.get('size')} {p.get('health')}"))
        items.append(("Datasets", "Dataset list and management"))
        items.append(("Back", ""))
        idx = menu(ctx.stdscr, "ZFS Storage", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            pool = _get_pool(ctx)
            if pool:
                _pool_menu(ctx, pool)
        elif idx > 0 and idx <= len(z.get("pools", [])):
            pool = z["pools"][idx - 1]["name"]
            _pool_menu(ctx, pool)
        elif idx == len(z.get("pools", [])) + 1:
            ds = _get_dataset(ctx)
            if ds:
                _ds_menu(ctx, ds)


register_module("zfs", "Storage", "ZFS",
                "Pools, datasets, snapshots, properties, scrub", run_zfs)
