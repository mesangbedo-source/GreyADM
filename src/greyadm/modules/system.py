"""System administration module: hostname, timezone, locale, keyboard,
sysctl, cron, logging, power, firmware, log viewer."""
from __future__ import annotations

import re

from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, confirm, list_view, menu, message_box, run, run_operation,
    search_menu, text_input,
)


def _hostname_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["hostnamectl"])
    message_box(ctx.stdscr, "Hostname", out.splitlines() or [err], colors_ok)
    if confirm(ctx.stdscr, "Change hostname?", colors_ok):
        name = text_input(ctx.stdscr, "New hostname:", True)
        if name:
            run_operation(ctx.stdscr, ctx, "hostname_set", {"hostname": name}, colors_ok)


def _timezone_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["timedatectl"])
    message_box(ctx.stdscr, "Date & time", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "Time action",
                  [("Set timezone", ""), ("Enable/disable NTP", ""),
                   ("Set system clock", ""), ("Back", "")], colors_ok)
    if action == 0:
        tz = text_input(ctx.stdscr, "Timezone (e.g. America/New_York):", True)
        if tz:
            run_operation(ctx.stdscr, ctx, "timezone_set", {"timezone": tz}, colors_ok)
    elif action == 1:
        enable = confirm(ctx.stdscr, "Enable NTP synchronization?", colors_ok)
        run_operation(ctx.stdscr, ctx, "ntp_set", {"enabled": enable}, colors_ok)
    elif action == 2:
        dt = text_input(ctx.stdscr, "Date/time (YYYY-MM-DD HH:MM:SS):", True)
        if dt:
            run_operation(ctx.stdscr, ctx, "time_set", {"datetime": dt}, colors_ok)


def _locale_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["localectl"])
    message_box(ctx.stdscr, "Locale", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "Locale action",
                  [("Set system locale", ""), ("Set keymap", ""),
                   ("Set X11 keymap", ""), ("Back", "")], colors_ok)
    if action == 0:
        loc = text_input(ctx.stdscr, "Locale (e.g. en_US.UTF-8):", True)
        if loc:
            run_operation(ctx.stdscr, ctx, "locale_set", {"locale": loc}, colors_ok)
    elif action == 1:
        km = text_input(ctx.stdscr, "Console keymap (e.g. us):", True)
        if km:
            run_operation(ctx.stdscr, ctx, "keymap_set", {"keymap": km}, colors_ok)
    elif action == 2:
        layout = text_input(ctx.stdscr, "X11 layout (e.g. us):", True)
        if layout:
            run_operation(ctx.stdscr, ctx, "x11_keymap", {"layout": layout}, colors_ok)


def _sysctl_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["sysctl", "-a"])
    message_box(ctx.stdscr, "sysctl", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "sysctl action",
                  [("Set key", ""), ("Remove key", ""), ("Back", "")], colors_ok)
    if action == 0:
        key = text_input(ctx.stdscr, "sysctl key (e.g. vm.swappiness):", True)
        if key:
            val = text_input(ctx.stdscr, "Value:", True)
            if val:
                run_operation(ctx.stdscr, ctx, "sysctl_set", {"key": key, "value": val}, colors_ok)
    elif action == 1:
        key = text_input(ctx.stdscr, "sysctl key to remove:", True)
        if key:
            run_operation(ctx.stdscr, ctx, "sysctl_remove", {"key": key}, colors_ok)


def _cron_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    import os
    cron_dir = "/etc/cron.d"
    if not os.path.isdir(cron_dir):
        message_box(ctx.stdscr, "Cron", [f"{cron_dir} not found"], colors_ok)
        return
    jobs = [f for f in os.listdir(cron_dir) if not f.startswith(".")]
    if not jobs:
        message_box(ctx.stdscr, "Cron", ["no cron jobs found"], colors_ok)
        return
    sel = search_menu(ctx.stdscr, "Cron jobs", [(j, "") for j in jobs], colors_ok)
    if sel < 0:
        return
    path = os.path.join(cron_dir, jobs[sel])
    rc, out, err = run(["cat", path])
    message_box(ctx.stdscr, jobs[sel], out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "Cron action",
                  [("View", ""), ("Remove", "irreversible"), ("Back", "")], colors_ok)
    if action == 0:
        rc, out, err = run(["crontab", "-l", "-u", "root"])
        message_box(ctx.stdscr, "root crontab", out.splitlines() or [err], colors_ok)
    elif action == 1:
        if confirm(ctx.stdscr, f"Remove cron job {jobs[sel]}?", colors_ok):
            fname = jobs[sel]
            name = fname
            for _pfx in ("greyadm-", "yaist-"):  # legacy pre-rename files
                if fname.startswith(_pfx):
                    name = fname[len(_pfx):]
                    break
            run_operation(ctx.stdscr, ctx, "cron_job_remove", {"name": name}, colors_ok)


def _log_viewer(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    source = menu(ctx.stdscr, "Log source",
                  [("journalctl", "systemd journal"), ("/var/log/syslog", ""),
                   ("/var/log/dmesg", "kernel ring buffer"), ("Back", "")], colors_ok)
    if source == 0:
        rc, out, err = run(["journalctl", "-n", "200", "--no-pager"])
        message_box(ctx.stdscr, "journalctl", out.splitlines() or [err], colors_ok)
    elif source == 1:
        rc, out, err = run(["tail", "-n", "200", "/var/log/syslog"])
        message_box(ctx.stdscr, "/var/log/syslog", out.splitlines() or [err], colors_ok)
    elif source == 2:
        rc, out, err = run(["dmesg"])
        message_box(ctx.stdscr, "dmesg", out.splitlines() or [err], colors_ok)


def _power_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["cpupower", "frequency-info"])
    message_box(ctx.stdscr, "CPU frequency", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "Power action",
                  [("Set CPU governor", ""), ("Wake alarm", ""), ("Back", "")], colors_ok)
    if action == 0:
        gov = text_input(ctx.stdscr, "Governor (e.g. performance, powersave, ondemand):", True)
        if gov:
            run_operation(ctx.stdscr, ctx, "cpu_governor_set", {"governor": gov}, colors_ok)
    elif action == 1:
        epoch = text_input(ctx.stdscr, "Wake epoch (0 to disable):", True)
        if epoch:
            run_operation(ctx.stdscr, ctx, "rtc_wake_set", {"epoch": int(epoch)}, colors_ok)


def _firmware_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["fwupdmgr", "get-devices"])
    message_box(ctx.stdscr, "Firmware devices", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "Firmware action",
                  [("Refresh metadata", ""), ("Install updates", ""), ("Back", "")], colors_ok)
    if action == 0:
        run_operation(ctx.stdscr, ctx, "firmware_refresh", {}, colors_ok)
    elif action == 1:
        run_operation(ctx.stdscr, ctx, "firmware_update", {}, colors_ok)


def run_system(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        items = [("Hostname", ""), ("Date & time", ""), ("Locale & keyboard", ""),
                 ("sysctl", ""), ("Cron jobs", ""), ("Log viewer", ""),
                 ("Power management", ""), ("Firmware", ""), ("Back", "")]
        idx = menu(ctx.stdscr, "System", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            _hostname_menu(ctx)
        elif idx == 1:
            _timezone_menu(ctx)
        elif idx == 2:
            _locale_menu(ctx)
        elif idx == 3:
            _sysctl_menu(ctx)
        elif idx == 4:
            _cron_menu(ctx)
        elif idx == 5:
            _log_viewer(ctx)
        elif idx == 6:
            _power_menu(ctx)
        elif idx == 7:
            _firmware_menu(ctx)


register_module("system", "System", "System",
                "Hostname, timezone, locale, sysctl, cron, logs, power, firmware", run_system)
