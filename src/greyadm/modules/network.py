"""Network module: NetworkManager connections, devices, DNS, routing,
WireGuard, SSH server, NFS/Samba, Wake-on-LAN."""
from __future__ import annotations

import re

from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, confirm, list_view, menu, message_box, run, run_operation,
    search_menu, text_input,
)


def _nm_connections(ctx: ModuleContext):
    rc, out, err = run(["nmcli", "-t", "-f", "NAME,UUID,TYPE,DEVICE", "connection", "show"])
    if rc != 0:
        return [], err
    cols = [("name", 24), ("uuid", 36), ("type", 12), ("device", 12)]
    rows = []
    for line in out.strip().splitlines():
        parts = line.split(":", 3)
        if len(parts) >= 2:
            rows.append(parts + [""] * (4 - len(parts)))
    return rows, ""


def _nm_devices(ctx: ModuleContext):
    rc, out, err = run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "show"])
    if rc != 0:
        return [], err
    cols = [("device", 14), ("type", 10), ("state", 14), ("connection", 24)]
    rows = []
    for line in out.strip().splitlines():
        parts = line.split(":", 3)
        if len(parts) >= 2:
            rows.append(parts + [""] * (4 - len(parts)))
    return rows, ""


def _connection_menu(ctx: ModuleContext, name: str) -> None:
    while True:
        items = [("Status", "nmcli connection show <name>"), ("Up", "activate"),
                 ("Down", "deactivate"), ("Modify", "change properties"),
                 ("Delete", "irreversible"), ("Back", "")]
        idx = menu(ctx.stdscr, f"Connection {name}", items, ctx._colors)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rc, out, err = run(["nmcli", "connection", "show", name])
            message_box(ctx.stdscr, f"Connection {name}", out.splitlines() or [err], ctx._colors)
        elif idx == 1:
            run_operation(ctx.stdscr, ctx, "nmcli_connection",
                          {"action": "up", "name": name}, ctx._colors)
        elif idx == 2:
            run_operation(ctx.stdscr, ctx, "nmcli_connection",
                          {"action": "down", "name": name}, ctx._colors)
        elif idx == 3:
            prop = text_input(ctx.stdscr, "Property to modify (e.g. ipv4.method=manual):", True)
            if prop and "=" in prop:
                key, val = prop.split("=", 1)
                run_operation(ctx.stdscr, ctx, "nmcli_connection",
                              {"action": "modify", "name": name, "properties": {key: val}},
                              ctx._colors)
        elif idx == 4:
            if confirm(ctx.stdscr, f"Delete connection {name}? This is irreversible.", ctx._colors):
                run_operation(ctx.stdscr, ctx, "nmcli_connection",
                              {"action": "delete", "name": name}, ctx._colors)


def run_network(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        items = [("NetworkManager connections", "List and manage connections"),
                 ("NetworkManager devices", "List and manage devices"),
                 ("DNS configuration", "Show /etc/resolv.conf"),
                 ("Routing table", "Show ip route"),
                 ("WireGuard", "Manage WireGuard interfaces"),
                 ("SSH server", "sshd configuration"),
                 ("NFS exports", "Show/manage NFS exports"),
                 ("Samba shares", "Show/manage Samba shares"),
                 ("Wake-on-LAN", "Send magic packet"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Network", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rows, err = _nm_connections(ctx)
            if err:
                message_box(ctx.stdscr, "NM connections", [err], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "NM connections",
                              [(r[0], r[2]) for r in rows], colors_ok)
            if sel >= 0:
                _connection_menu(ctx, rows[sel][0])
        elif idx == 1:
            rows, err = _nm_devices(ctx)
            if err:
                message_box(ctx.stdscr, "NM devices", [err], colors_ok)
                continue
            cols = [("device", 14), ("type", 10), ("state", 14), ("connection", 24)]
            list_view(ctx.stdscr, "NM devices", cols, rows, colors_ok)
        elif idx == 2:
            rc, out, err = run(["cat", "/etc/resolv.conf"])
            message_box(ctx.stdscr, "resolv.conf", out.splitlines() or [err], colors_ok)
        elif idx == 3:
            rc, out, err = run(["ip", "route", "show"])
            message_box(ctx.stdscr, "ip route", out.splitlines() or [err], colors_ok)
        elif idx == 4:
            _wireguard_menu(ctx)
        elif idx == 5:
            _ssh_menu(ctx)
        elif idx == 6:
            rc, out, err = run(["cat", "/etc/exports"])
            message_box(ctx.stdscr, "NFS exports", out.splitlines() or [err], colors_ok)
        elif idx == 7:
            rc, out, err = run(["testparm", "-s", "/etc/samba/smb.conf"])
            message_box(ctx.stdscr, "Samba config", out.splitlines() or [err], colors_ok)
        elif idx == 8:
            mac = text_input(ctx.stdscr, "MAC address (aa:bb:cc:dd:ee:ff):", True)
            if mac:
                iface = text_input(ctx.stdscr, "Interface (optional):", True)
                run_operation(ctx.stdscr, ctx, "wol_wake",
                              {"mac": mac, "iface": iface or ""}, colors_ok)


def _wireguard_menu(ctx: ModuleContext) -> None:
    import os
    colors_ok = ctx._colors
    conf_dir = "/etc/wireguard"
    if not os.path.isdir(conf_dir):
        message_box(ctx.stdscr, "WireGuard", [f"{conf_dir} not found"], colors_ok)
        return
    configs = [f for f in os.listdir(conf_dir) if f.endswith(".conf")]
    if not configs:
        message_box(ctx.stdscr, "WireGuard", ["no .conf files found"], colors_ok)
        return
    sel = search_menu(ctx.stdscr, "WireGuard configs", [(c, "") for c in configs], colors_ok)
    if sel < 0:
        return
    name = configs[sel][:-5]
    rc, out, err = run(["cat", os.path.join(conf_dir, configs[sel])])
    message_box(ctx.stdscr, f"WireGuard {name}", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "WireGuard action",
                  [("Up", "wg-quick up"), ("Down", "wg-quick down"), ("Back", "")], colors_ok)
    if action == 0:
        run_operation(ctx.stdscr, ctx, "wireguard_up", {"name": name}, colors_ok)
    elif action == 1:
        run_operation(ctx.stdscr, ctx, "wireguard_down", {"name": name}, colors_ok)


def _ssh_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["cat", "/etc/ssh/sshd_config"])
    message_box(ctx.stdscr, "sshd_config", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "SSH server action",
                  [("Set directive", ""), ("Test config", "sshd -t"), ("Back", "")], colors_ok)
    if action == 0:
        key = text_input(ctx.stdscr, "Directive (e.g. PermitRootLogin):", True)
        if key:
            val = text_input(ctx.stdscr, "Value:", True)
            if val:
                run_operation(ctx.stdscr, ctx, "sshd_set", {"key": key, "value": val}, colors_ok)
    elif action == 1:
        run_operation(ctx.stdscr, ctx, "sshd_set", {"key": "Test", "value": ""}, colors_ok)


register_module("network", "Network", "Network",
                "NetworkManager, WireGuard, SSH, NFS, Samba, WoL", run_network)
