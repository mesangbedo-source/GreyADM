"""Software management module: APT package browser, installs, removals,
holds, repository management, and Flatpak."""
from __future__ import annotations

import json
import re

from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, confirm, fmt_bytes, have, list_view, menu, message_box,
    run, run_operation, search_menu, text_input,
)


def _apt_cache(ctx: ModuleContext):
    """Try python-apt first; fall back to apt-cache command line."""
    try:
        import apt
        cache = apt.Cache()
        return cache
    except ImportError:
        return None


def _packages(ctx: ModuleContext, mode: str = "installed"):
    """Return (cols, rows) for package list. mode: installed|available|all."""
    cache = _apt_cache(ctx)
    if cache is not None:
        cols = [("name", 24), ("version", 16), ("status", 12), ("section", 20)]
        rows = []
        for pkg in cache:
            if mode == "installed" and not pkg.is_installed:
                continue
            if mode == "available" and pkg.is_installed:
                continue
            rows.append([pkg.name, str(pkg.candidate.version),
                         "installed" if pkg.is_installed else "available",
                         pkg.section or ""])
        return cols, rows
    # fallback: dpkg -l
    rc, out, err = run(["dpkg", "-l", "--null"])
    if rc != 0:
        return [], [], "dpkg -l failed: " + err
    cols = [("name", 24), ("version", 16), ("status", 12), ("section", 20)]
    rows = []
    for line in out.split("\x00"):
        if not line.strip() or line.startswith("||"):
            continue
        fields = line.split("\x01")
        if len(fields) >= 6:
            rows.append([fields[1], fields[2], fields[0], ""])
    return cols, rows, ""


def _pkg_detail(ctx: ModuleContext, name: str) -> None:
    cache = _apt_cache(ctx)
    if cache is not None:
        try:
            pkg = cache[name]
            lines = [f"Package: {pkg.name}", f"Version: {pkg.candidate.version}",
                     f"Installed: {pkg.is_installed}", f"Section: {pkg.section or ''}",
                     f"Maintainer: {pkg.candidate.maintainer or ''}",
                     f"Description:", str(pkg.candidate.summary or ""),
                     "", str(pkg.candidate.description or "")]
            message_box(ctx.stdscr, f"Package {name}", lines, ctx._colors)
        except Exception as e:
            message_box(ctx.stdscr, "Package detail", [f"error: {e}"], ctx._colors)
    else:
        rc, out, err = run(["apt-cache", "show", name])
        message_box(ctx.stdscr, f"Package {name}", out.splitlines() or [err], ctx._colors)


def _repo_list(ctx: ModuleContext) -> list[dict]:
    """List APT sources from sources.list.d and sources.list."""
    import os
    repos = []
    for d in ("/etc/apt/sources.list.d",):
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f.endswith(".list") or f.endswith(".sources"):
                repos.append({"name": f, "path": os.path.join(d, f)})
    if os.path.exists("/etc/apt/sources.list"):
        repos.append({"name": "sources.list", "path": "/etc/apt/sources.list"})
    return repos


def run_software(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        items = [("Installed packages", "Browse installed software"),
                 ("Available packages", "Browse available packages"),
                 ("Package search", "Search by name/description"),
                 ("Package holds", "Show/set package holds"),
                 ("Repositories", "Manage APT sources"),
                 ("Update package lists", "apt-get update"),
                 ("Upgrade packages", "apt-get upgrade"),
                 ("Clean cache", "apt-get clean/autoclean"),
                 ("Flatpak", "Flatpak application management"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Software Management", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx in (0, 1, 2):
            mode = ["installed", "available", "all"][idx]
            cols, rows = _packages(ctx, mode)
            if isinstance(cols, list) and len(cols) == 3 and len(rows) == 0:
                message_box(ctx.stdscr, "Software", [rows[0]], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, f"Packages ({mode})",
                              [(r[0], r[1]) for r in rows], colors_ok)
            if sel >= 0:
                _pkg_detail(ctx, rows[sel][0])
                action = menu(ctx.stdscr, "Action",
                              [("Remove", ""), ("Purge", "irreversible"), ("Hold", ""),
                               ("Unhold", ""), ("Back", "")], colors_ok)
                if action == 0:
                    run_operation(ctx.stdscr, ctx, "apt_remove",
                                  {"packages": [rows[sel][0]]}, colors_ok)
                elif action == 1:
                    run_operation(ctx.stdscr, ctx, "apt_purge",
                                  {"packages": [rows[sel][0]]}, colors_ok)
                elif action == 2:
                    run_operation(ctx.stdscr, ctx, "apt_hold",
                                  {"packages": [rows[sel][0]]}, colors_ok)
                elif action == 3:
                    run_operation(ctx.stdscr, ctx, "apt_unhold",
                                  {"packages": [rows[sel][0]]}, colors_ok)
        elif idx == 3:
            rc, out, err = run(["apt-mark", "showholds"])
            message_box(ctx.stdscr, "Package holds", out.splitlines() or [err], colors_ok)
        elif idx == 4:
            repos = _repo_list(ctx)
            items = [(r["name"], r["path"]) for r in repos] + [("Back", "")]
            sel = menu(ctx.stdscr, "Repositories", items, colors_ok)
            if 0 <= sel < len(repos):
                rc, out, err = run(["cat", repos[sel]["path"]])
                message_box(ctx.stdscr, repos[sel]["name"], out.splitlines() or [err], colors_ok)
        elif idx == 5:
            run_operation(ctx.stdscr, ctx, "apt_update", {}, colors_ok)
        elif idx == 6:
            run_operation(ctx.stdscr, ctx, "apt_upgrade", {}, colors_ok)
        elif idx == 7:
            action = menu(ctx.stdscr, "Cache action", [("clean", ""), ("autoclean", "")], colors_ok)
            if action >= 0:
                run_operation(ctx.stdscr, ctx, "apt_clean",
                              {"action": ["clean", "autoclean"][action]}, colors_ok)
        elif idx == 8:
            _flatpak_menu(ctx)


def _flatpak_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    while True:
        items = [("Installed apps", ""), ("Update all", ""), ("Back", "")]
        idx = menu(ctx.stdscr, "Flatpak", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rc, out, err = run(["flatpak", "list", "--app", "--columns=name,application,branch"])
            if rc != 0:
                message_box(ctx.stdscr, "Flatpak", [err], colors_ok)
                continue
            lines = out.splitlines()
            message_box(ctx.stdscr, "Installed Flatpaks", lines, colors_ok)
        elif idx == 1:
            run_operation(ctx.stdscr, ctx, "flatpak_update", {}, colors_ok)


register_module("software", "Software", "Software Management",
                "APT packages, repositories, holds, Flatpak", run_software)
