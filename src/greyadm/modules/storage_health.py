"""Disk health module: SMART queries and bad-block scans.

SMART results are whatever smartctl reports — devices without SMART
support (typical for virtual disks) show smartctl's own message; health
data is never fabricated.  Read-only queries run without a confirmation
prompt; anything that can write (self-test start, bad-block write test)
goes through the confirmed op flow.
"""
from __future__ import annotations

import json

from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, confirm, fmt_bytes, menu, message_box, run_operation,
)


def _health_snapshot(ctx: ModuleContext) -> dict:
    return ctx.snapshot.get("probes", {}).get("health", {})


def _disks_snapshot(ctx: ModuleContext) -> dict:
    return ctx.snapshot.get("probes", {}).get("disks", {})


def _run_readonly(ctx: ModuleContext, op: str, args: dict):
    """Run a read-only op via the helper; return (lines, error).

    On failure the captured stdout is included too — smartctl prints its
    diagnostics (e.g. "Unable to detect device type") there."""
    from greyadm.core.execute import run_helper
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": op, "args": args}]})
    res = run_helper(["--execute"], stdin=payload)
    results = res.get("results") or [{}]
    r0 = results[0]
    if res.get("ok"):
        return (r0.get("stdout") or "(no output)").splitlines(), ""
    err = r0.get("error") or res.get("error") or "helper failed"
    out = (r0.get("stdout") or "").strip()
    return (out.splitlines() if out else []) + [f"ERROR: {err}"], err


def _show(ctx: ModuleContext, title: str, lines, err: str) -> None:
    if err and not lines:
        message_box(ctx.stdscr, title, [f"ERROR: {err}"], ctx._colors)
    else:
        message_box(ctx.stdscr, title, lines or ["(no output)"], ctx._colors)


def _device_menu(ctx: ModuleContext, dev: str, model: str, size) -> None:
    while True:
        items = [("SMART info", "smartctl -i (read-only)"),
                 ("SMART health", "smartctl -H (read-only)"),
                 ("Self-test", "short/long/conveyance/abort"),
                 ("Bad-block scan", "read-only surface scan"),
                 ("Bad-block write test", "IRREVERSIBLE — destroys data"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, f"Health {dev} {model or ''}", items,
                   ctx._colors)
        if idx in (-1, 5):
            return
        if idx == 0:
            lines, err = _run_readonly(ctx, "smart_info", {"device": dev})
            _show(ctx, f"smartctl -i {dev}", lines, err)
        elif idx == 1:
            lines, err = _run_readonly(ctx, "smart_health", {"device": dev})
            _show(ctx, f"smartctl -H {dev}", lines, err)
        elif idx == 2:
            action = menu(ctx.stdscr, "Self-test",
                          [("short", ""), ("long", ""),
                           ("conveyance", ""), ("abort", ""), ("Back", "")],
                          ctx._colors)
            if action in (-1, 4):
                continue
            run_operation(ctx.stdscr, ctx, "smart_selftest",
                          {"device": dev,
                           "action": ["short", "long", "conveyance",
                                      "abort"][action]}, ctx._colors)
        elif idx == 3:
            run_operation(ctx.stdscr, ctx, "badblocks_scan",
                          {"device": dev}, ctx._colors)
        else:
            if confirm(ctx.stdscr,
                       f"Write-test {dev}? ALL data on it is overwritten.",
                       ctx._colors):
                run_operation(ctx.stdscr, ctx, "badblocks_write_test",
                              {"device": dev}, ctx._colors)


def run_health(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    h = _health_snapshot(ctx)
    if not h.get("available"):
        message_box(ctx.stdscr, "Disk Health",
                    [f"unavailable: {h.get('reason')}"], colors_ok)
        return
    if not h.get("smartctl"):
        message_box(ctx.stdscr, "Disk Health",
                    [h.get("reason", "smartctl not installed") +
                     " — SMART queries unavailable; bad-block tools "
                     "may still work."], colors_ok)
        return
    disks = _disks_snapshot(ctx).get("disks", [])
    items = []
    for d in disks:
        desc = f"{d.get('model') or '?'} {fmt_bytes(d.get('size'))}"
        # Hard rule: target disks by stable ID, never by kernel letter.
        if not d.get("byid_path"):
            desc += "  [no stable ID]"
        items.append((d.get("byid_path") or d["path"], desc))
    items.append(("Back", ""))
    idx = menu(ctx.stdscr, "Disk Health", items, colors_ok)
    if idx in (-1, len(items) - 1):
        return
    if 0 <= idx < len(disks):
        d = disks[idx]
        _device_menu(ctx, d.get("byid_path") or d["path"],
                     d.get("model") or "", d.get("size"))


register_module("health", "Storage", "Disk Health",
                "SMART and bad-block checks", run_health)
