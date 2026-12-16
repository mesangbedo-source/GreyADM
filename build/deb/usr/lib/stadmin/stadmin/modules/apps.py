"""Virtualisation and containers module: libvirt/QEMU, Docker/Podman."""
from __future__ import annotations

import re

from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, confirm, list_view, menu, message_box, run, run_operation,
    search_menu, text_input,
)


def _virt_domains(ctx: ModuleContext):
    rc, out, err = run(["virsh", "list", "--all"])
    if rc != 0:
        return [], err
    cols = [("name", 24), ("id", 8), ("state", 12), ("memory", 10)]
    rows = []
    for line in out.strip().splitlines():
        if line.startswith(" Id"):
            continue
        parts = line.split(None, 3)
        if len(parts) >= 3:
            rows.append(parts + [""] * (4 - len(parts)))
    return rows, ""


def _virt_menu(ctx: ModuleContext, domain: str) -> None:
    while True:
        items = [("Status", "virsh dominfo"), ("Start", ""), ("Shutdown", ""),
                 ("Reboot", ""), ("Destroy", "power off"), ("Autostart", ""),
                 ("No autostart", ""), ("Back", "")]
        idx = menu(ctx.stdscr, f"VM {domain}", items, ctx._colors)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rc, out, err = run(["virsh", "dominfo", domain])
            message_box(ctx.stdscr, f"VM {domain}", out.splitlines() or [err], ctx._colors)
        elif idx == 1:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          {"action": "start", "domain": domain}, ctx._colors)
        elif idx == 2:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          {"action": "shutdown", "domain": domain}, ctx._colors)
        elif idx == 3:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          {"action": "reboot", "domain": domain}, ctx._colors)
        elif idx == 4:
            if confirm(ctx.stdscr, f"Destroy VM {domain}? This is a hard power off.", ctx._colors):
                run_operation(ctx.stdscr, ctx, "virt_domain_action",
                              {"action": "destroy", "domain": domain}, ctx._colors)
        elif idx == 5:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          {"action": "autostart", "domain": domain}, ctx._colors)
        elif idx == 6:
            run_operation(ctx.stdscr, ctx, "virt_domain_action",
                          {"action": "no-autostart", "domain": domain}, ctx._colors)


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
        items = [("Virtual machines (libvirt)", ""), ("Docker containers", ""),
                 ("Podman containers", ""), ("Back", "")]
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
            rows, err = _containers(ctx, "docker")
            if err:
                message_box(ctx.stdscr, "Docker", [err], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Docker containers",
                              [(r[0], r[2]) for r in rows], colors_ok)
            if sel >= 0:
                _container_menu(ctx, rows[sel][0], "docker")
        elif idx == 2:
            rows, err = _containers(ctx, "podman")
            if err:
                message_box(ctx.stdscr, "Podman", [err], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Podman containers",
                              [(r[0], r[2]) for r in rows], colors_ok)
            if sel >= 0:
                _container_menu(ctx, rows[sel][0], "podman")


register_module("apps", "Virtualisation", "Virtualisation & Containers",
                "libvirt/QEMU VMs, Docker/Podman containers", run_apps)
