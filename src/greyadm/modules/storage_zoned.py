"""Zoned/SMR storage module: zone inventory, reports and resets.

Works with host-managed/host-aware zoned devices (real SMR drives or the
guest-local null_blk emulation).  SMR/zoned testing happens only inside
the VM — never against host disks.
"""
from __future__ import annotations

import json

from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, confirm, fmt_bytes, have, list_view, menu, message_box,
    run_operation, text_input,
)


def blkzone_guidance() -> list[str]:
    """Honest guidance for a host whose blkzone is missing (MINT-003).

    blkzone ships with util-linux but is NOT packaged for Debian/Ubuntu
    -based systems (incl. Linux Mint): a bare 'binary not found' op error
    leaves the user with nothing actionable, so the module shows this
    guidance instead.
    """
    return [
        "blkzone is required for zone reports and resets, but it is not",
        "installed on this system.",
        "Note: blkzone is not packaged for Debian/Ubuntu-based systems",
        "(incl. Linux Mint); build it from the util-linux sources",
        "(sys-utils/blkzone.c) and place it in your PATH.",
    ]


def _zoned_snapshot(ctx: ModuleContext) -> dict:
    return ctx.snapshot.get("probes", {}).get("zoned", {})


def _zone_report(ctx: ModuleContext, dev: str):
    """Fetch `blkzone report` via the privileged helper (read-only op).
    Returns (zones, error_message)."""
    from greyadm.core.execute import run_helper
    from greyadm.core import zoned as zonedmod
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": "zoned_report",
                                    "args": {"device": dev}}]})
    res = run_helper(["--execute"], stdin=payload)
    if not res.get("ok"):
        msg = res.get("error") or res.get("aborted") or "helper failed"
        for r in res.get("results", []):
            if not r.get("ok"):
                msg = r.get("error") or msg
        return None, str(msg)
    out = (res.get("results") or [{}])[0].get("stdout", "")
    return zonedmod.parse_report(out), ""


def _device_menu(ctx: ModuleContext, dev: str, mode: str) -> None:
    while True:
        items = [("Zone report", "blkzone report (read-only)"),
                 ("Reset zone range", "irreversible — discards zone data"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, f"Zoned {dev} ({mode})", items, ctx._colors)
        if idx in (-1, 2):
            return
        if idx == 0:
            zones, err = _zone_report(ctx, dev)
            if zones is None:
                message_box(ctx.stdscr, "Zone report",
                            [f"ERROR: {err}"], ctx._colors)
                continue
            if not zones:
                message_box(ctx.stdscr, "Zone report",
                            [f"no zones reported for {dev}"], ctx._colors)
                continue
            from greyadm.core import zoned as zonedmod
            s = zonedmod.summarize(zones)
            rows = [[hex(z["start"]), hex(z["len"]), hex(z["cap"]),
                     hex(z["wptr"]), z["zcond_name"],
                     z["type_name"] or "?"] for z in zones]
            list_view(ctx.stdscr,
                      f"{dev}: {s['zones']} zones "
                      f"(conv={s['conventional']} seq={s['sequential']}) "
                      f"cap={fmt_bytes(zonedmod.sectors_to_bytes(s['capacity_sectors']))}",
                      [("Start", 14), ("Len", 12), ("Cap", 12),
                       ("WPtr", 12), ("Cond", 6), ("Type", 20)],
                      rows, ctx._colors)
        else:
            start = text_input(ctx.stdscr, "Start sector (decimal):",
                               False, "0")
            if not start:
                continue
            length = text_input(ctx.stdscr, "Length (sectors):", False, "")
            if not length:
                continue
            if confirm(ctx.stdscr,
                       f"Reset {length} sectors of {dev} from sector "
                       f"{start}? Data in those zones is discarded.",
                       ctx._colors):
                run_operation(ctx.stdscr, ctx, "zoned_reset",
                              {"device": dev, "start": start,
                               "length": length}, ctx._colors)


def run_zoned(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    while True:
        z = _zoned_snapshot(ctx)
        if not z.get("available"):
            message_box(ctx.stdscr, "Zoned/SMR",
                        [f"unavailable: {z.get('reason')}"], colors_ok)
            return
        devices = z.get("zoned", [])
        if devices and not have("blkzone"):
            message_box(ctx.stdscr, "Zoned/SMR", blkzone_guidance(),
                        colors_ok)
            return
        items = [(d.get("byid_path") or d["device"], d["mode"])
                 for d in devices]
        items.append(("Back", ""))
        idx = menu(ctx.stdscr, "Zoned / SMR Storage", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if 0 <= idx < len(devices):
            d = devices[idx]
            _device_menu(ctx, d.get("byid_path") or d["device"], d["mode"])


register_module("zoned", "Storage", "Zoned / SMR",
                "Zone reports and resets for zoned block devices", run_zoned)
