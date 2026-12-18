"""Virtualisation and containers module: libvirt/QEMU (local + remote over
SSH), Docker/Podman. Remote libvirt uses virsh's native connection URIs
(qemu+ssh://user@host/system) - no virt-manager or STAdmin needed on the
remote machine. virsh always executes locally; only base.run() listings
are host-wrapped."""
from __future__ import annotations

import re

from stadmin.core import remote as remote_mod
from stadmin.core.util import run as _local_run
from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, confirm, list_view, menu, message_box, run, run_operation,
    search_menu, text_input,
)


def _virsh(argv: list[str], uri: str = "") -> tuple[int, str, str]:
    """Run virsh locally, optionally against a remote connection URI."""
    full = ["virsh"] + (["-c", uri] if uri else []) + argv
    return _local_run(full)


def _virt_uri(host: dict) -> str:
    port = int(host.get("port") or 22)
    hostpart = f"{host.get('hostname')}" + (f":{port}" if port != 22 else "")
    user = host.get("username")
    target = f"{user}@{hostpart}" if user else hostpart
    return f"qemu+ssh://{target}/system"


def _virt_domains(ctx: ModuleContext, uri: str = ""):
    rc, out, err = _virsh(["list", "--all"], uri)
    if rc != 0:
        return [], err
    rows = []
    for line in out.strip().splitlines():
        if line.strip().startswith("Id") or line.startswith("---"):
            continue
        parts = line.split(None, 2)   # Id Name State (state may contain spaces)
        if len(parts) >= 3:
            rows.append([parts[1], parts[0], parts[2], ""])  # name, id, state
    return rows, ""


def _virt_menu(ctx: ModuleContext, domain: str, uri: str = "") -> None:
    colors_ok = ctx._colors
    extra = {"uri": uri} if uri else {}
    while True:
        items = [("Status", "virsh dominfo"), ("Start", ""), ("Shutdown", ""),
                 ("Reboot", ""), ("Destroy", "power off"), ("Autostart", ""),
                 ("No autostart", ""), ("Back", "")]
        idx = menu(ctx.stdscr, f"VM {domain}", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rc, out, err = _virsh(["dominfo", domain], uri)
            message_box(ctx.stdscr, f"VM {domain}", out.splitlines() or [err],
                        colors_ok)
        elif idx == 1:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          dict({"action": "start", "domain": domain}, **extra),
                          colors_ok)
        elif idx == 2:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          dict({"action": "shutdown", "domain": domain}, **extra),
                          colors_ok)
        elif idx == 3:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          dict({"action": "reboot", "domain": domain}, **extra),
                          colors_ok)
        elif idx == 4:
            if confirm(ctx.stdscr, f"Destroy VM {domain}? This is a hard power off.",
                       colors_ok):
                run_operation(ctx.stdscr, ctx, "virt_domain_action",
                              dict({"action": "destroy", "domain": domain}, **extra),
                              colors_ok)
        elif idx == 5:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          dict({"action": "autostart", "domain": domain}, **extra),
                          colors_ok)
        elif idx == 6:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          dict({"action": "no-autostart", "domain": domain}, **extra),
                          colors_ok)


def _remote_virt_flow(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    cfg = remote_mod.load_hosts()
    hosts = cfg.get("hosts", [])
    if not hosts:
        message_box(ctx.stdscr, "Remote VM host",
                    ["No SSH hosts configured.",
                     "Use [h]osts in the control centre to add one."], colors_ok)
        return
    sel = search_menu(ctx.stdscr, "Select remote libvirt host",
                      [(h.get("name", "?"), remote_mod.host_label(h))
                       for h in hosts], colors_ok)
    if sel < 0:
        return
    uri = _virt_uri(hosts[sel])
    message_box(ctx.stdscr, "Remote libvirt",
                [f"connection URI: {uri}",
                 "virsh runs locally and tunnels over SSH; the remote host "
                 "needs libvirtd only (no virt-manager, no STAdmin)."],
                colors_ok)
    while True:
        items = [("Virtual machines", "virsh list --all"),
                 ("Networks", "virsh net-list --all"),
                 ("Storage pools", "virsh pool-list --all"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, f"Remote libvirt {hosts[sel].get('name')}",
                   items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 3:
            return
        argv = {0: ["list", "--all"], 1: ["net-list", "--all"],
                2: ["pool-list", "--all"]}[idx]
        rc, out, err = _virsh(argv, uri)
        if rc != 0:
            message_box(ctx.stdscr, "Remote libvirt",
                        [f"ERROR (rc={rc}):", (err or out).strip()[:1200],
                         "Check libvirtd on the remote host, SSH access and "
                         "permissions."], colors_ok)
            continue
        if idx == 0:
            rows, _ = _virt_domains(ctx, uri)
            if not rows:
                message_box(ctx.stdscr, "Virtual machines",
                            ["(no domains defined)"], colors_ok)
                continue
            s = search_menu(ctx.stdscr, "Virtual machines",
                            [(r[0], r[2]) for r in rows], colors_ok)
            if s >= 0:
                _virt_menu(ctx, rows[s][0], uri)
        else:
            message_box(ctx.stdscr, "Remote libvirt",
                        out.splitlines() or ["(empty)"], colors_ok)


def _containers(ctx: ModuleContext, runtime: str = "docker"):
    rc, out, err = run([runtime, "ps", "-a", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}"])
    if rc != 0:
        return [], err
    cols = [("name", 24), ("image", 24), ("status", 20)]
    rows = []
    for line in out.strip().splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            rows.append(parts + [""] * (3 - len(parts)))
    return rows, ""


def _container_menu(ctx: ModuleContext, name: str, runtime: str = "docker") -> None:
    while True:
        items = [("Logs", "docker logs"), ("Start", ""), ("Stop", ""),
                 ("Restart", ""), ("Remove", "irreversible"), ("Back", "")]
        idx = menu(ctx.stdscr, f"Container {name}", items, ctx._colors)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rc, out, err = run([runtime, "logs", "--tail", "100", name])
            message_box(ctx.stdscr, f"Container {name} logs", out.splitlines() or [err], ctx._colors)
        elif idx == 1:
            run_operation(ctx.stdscr, ctx, "container_action",
                          {"runtime": runtime, "action": "start", "container": name}, ctx._colors)
        elif idx == 2:
            run_operation(ctx.stdscr, ctx, "container_action",
                          {"runtime": runtime, "action": "stop", "container": name}, ctx._colors)
        elif idx == 3:
            run_operation(ctx.stdscr, ctx, "container_action",
                          {"runtime": runtime, "action": "restart", "container": name}, ctx._colors)
        elif idx == 4:
            if confirm(ctx.stdscr, f"Remove container {name}?", ctx._colors):
                run_operation(ctx.stdscr, ctx, "container_action",
                              {"runtime": runtime, "action": "rm", "container": name, "force": False},
                              ctx._colors)


def run_apps(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        items = [("Virtual machines (libvirt)", ""), ("Remote VM host (libvirt over SSH)", ""),
                 ("Docker containers", ""), ("Podman containers", ""), ("Back", "")]
        idx = menu(ctx.stdscr, "Virtualisation & Containers", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rows, err = _virt_domains(ctx)
            if err:
                message_box(ctx.stdscr, "Libvirt", [err], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Virtual machines",
                              [(r[0], r[2]) for r in rows], colors_ok)
            if sel >= 0:
                _virt_menu(ctx, rows[sel][0])
        elif idx == 1:
            _remote_virt_flow(ctx)
        elif idx == 2:
            rows, err = _containers(ctx, "docker")
            if err:
                message_box(ctx.stdscr, "Docker", [err], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Docker containers",
                              [(r[0], r[2]) for r in rows], colors_ok)
            if sel >= 0:
                _container_menu(ctx, rows[sel][0], "docker")
        elif idx == 3:
            rows, err = _containers(ctx, "podman")
            if err:
                message_box(ctx.stdscr, "Podman", [err], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Podman containers",
                              [(r[0], r[2]) for r in rows], colors_ok)
            if sel >= 0:
                _container_menu(ctx, rows[sel][0], "podman")


register_module("apps", "Virtualisation", "Virtualisation & Containers",
                "libvirt/QEMU VMs (local+remote), Docker/Podman containers", run_apps)