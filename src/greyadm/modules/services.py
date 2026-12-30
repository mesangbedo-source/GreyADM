"""Systemd services and timers module."""
from __future__ import annotations

import re

from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, confirm, list_view, menu, message_box, run, run_operation,
    search_menu, text_input,
)


def _services(ctx: ModuleContext):
    rc, out, err = run(["systemctl", "list-units", "--type=service", "--all",
                        "--no-pager", "--plain", "--no-legend"])
    cols = [("unit", 40), ("load", 10), ("active", 10), ("sub", 12), ("description", 40)]
    rows = []
    if rc != 0:
        return cols, rows, err
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4:
            rows.append([parts[0], parts[1], parts[2], parts[3], parts[4] if len(parts) > 4 else ""])
    return cols, rows, ""


def _timers(ctx: ModuleContext):
    rc, out, err = run(["systemctl", "list-timers", "--all", "--no-pager", "--plain"])
    cols = [("unit", 40), ("next", 24), ("left", 16), ("past", 16), ("activates", 30)]
    rows = []
    if rc != 0:
        return cols, rows, err
    # `--plain` prints a header line; the NEXT date embeds spaces and LEFT
    # is right-aligned, so the unit name sits at no fixed field index
    # (F45-D01: field 0 was the NEXT weekday and every row was dropped).
    # Read the unit from the header's UNIT column when the row is aligned
    # there (verified .timer), else scan the tokens; NEXT is the leading
    # date ("Www YYYY-MM-DD HH:MM:SS TZ" or a single "n/a" token).
    lines = [l for l in out.splitlines() if l.strip()]
    unit_off = None
    if lines:
        m = re.search(r"\bUNIT\b", lines[0])
        if m:
            unit_off = m.start()
            lines = lines[1:]
    for line in lines:
        toks = line.split()
        unit = ""
        if (unit_off is not None and len(line) > unit_off
                and line[unit_off - 1] == " "):
            cand = line[unit_off:].split()
            if cand and cand[0].endswith(".timer"):
                unit = cand[0]
        if not unit:
            unit = next((t for t in toks if t.endswith(".timer")), "")
        if not unit:
            continue
        dm = re.match(r"(\S+ \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?: \S+)?|\S+)", line)
        nxt = dm.group(1) if dm else ""
        i = toks.index(unit)
        activates = toks[i + 1] if i < len(toks) - 1 else ""
        rows.append([unit, nxt, "", "", activates])
    return cols, rows, ""


def _unit_menu(ctx: ModuleContext, unit: str) -> None:
    while True:
        items = [("Status", "systemctl status"), ("Start", ""), ("Stop", ""),
                 ("Restart", ""), ("Enable", ""), ("Disable", ""),
                 ("Reload daemon", "daemon-reload"), ("Back", "")]
        idx = menu(ctx.stdscr, f"Unit {unit}", items, ctx._colors)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rc, out, err = run(["systemctl", "status", unit, "--no-pager", "--full"])
            message_box(ctx.stdscr, f"status {unit}", out.splitlines() or [err], ctx._colors)
        elif idx == 1:
            run_operation(ctx.stdscr, ctx, "systemctl", {"action": "start", "unit": unit}, ctx._colors)
        elif idx == 2:
            run_operation(ctx.stdscr, ctx, "systemctl", {"action": "stop", "unit": unit}, ctx._colors)
        elif idx == 3:
            run_operation(ctx.stdscr, ctx, "systemctl", {"action": "restart", "unit": unit}, ctx._colors)
        elif idx == 4:
            run_operation(ctx.stdscr, ctx, "systemctl", {"action": "enable", "unit": unit}, ctx._colors)
        elif idx == 5:
            run_operation(ctx.stdscr, ctx, "systemctl", {"action": "disable", "unit": unit}, ctx._colors)
        elif idx == 6:
            run_operation(ctx.stdscr, ctx, "systemd_daemon_reload", {}, ctx._colors)


def run_services(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        items = [("Services", "systemd services"), ("Timers", "systemd timers"),
                 ("Unit files", "Manage systemd unit files"), ("Back", "")]
        idx = menu(ctx.stdscr, "Services", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            cols, rows, err = _services(ctx)
            if err:
                message_box(ctx.stdscr, "Services", [err], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Services",
                              [(r[0], r[4]) for r in rows], colors_ok)
            if sel >= 0:
                _unit_menu(ctx, rows[sel][0])
        elif idx == 1:
            cols, rows, err = _timers(ctx)
            if err:
                message_box(ctx.stdscr, "Timers", [err], colors_ok)
                continue
            if not rows:
                message_box(ctx.stdscr, "Timers",
                            ["no timers found on this host"], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Timers",
                              [(r[0], r[1] if len(r) > 1 else "") for r in rows], colors_ok)
            if sel >= 0:
                _unit_menu(ctx, rows[sel][0])
        elif idx == 2:
            import os
            units = []
            for d in ("/etc/systemd/system", "/lib/systemd/system", "/usr/lib/systemd/system"):
                if os.path.isdir(d):
                    for f in os.listdir(d):
                        if f.endswith((".service", ".timer", ".socket", ".mount", ".path")):
                            units.append((f, d))
            if not units:
                message_box(ctx.stdscr, "Unit files", ["no unit files found"], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Unit files", units, colors_ok)
            if sel >= 0:
                path = units[sel][1] + "/" + units[sel][0]
                rc, out, err = run(["cat", path])
                message_box(ctx.stdscr, units[sel][0], out.splitlines() or [err], colors_ok)


register_module("services", "System", "Services",
                "systemd services, timers, unit files", run_services)
