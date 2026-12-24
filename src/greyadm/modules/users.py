"""User, group, password, sudo, firewall, AppArmor and Secure Boot module."""
from __future__ import annotations

import re

from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, confirm, list_view, menu, message_box, run, run_operation,
    search_menu, text_input,
)


def _users(ctx: ModuleContext):
    rc, out, err = run(["getent", "passwd"])
    if rc != 0:
        return [], err
    cols = [("username", 16), ("uid", 8), ("gid", 8), ("gecos", 24), ("home", 24), ("shell", 16)]
    rows = []
    for line in out.strip().splitlines():
        parts = line.split(":")
        if len(parts) >= 7:
            rows.append([parts[0], parts[2], parts[3], parts[4], parts[5], parts[6]])
    return rows, ""


def _groups(ctx: ModuleContext):
    rc, out, err = run(["getent", "group"])
    if rc != 0:
        return [], err
    cols = [("group", 16), ("gid", 8), ("members", 40)]
    rows = []
    for line in out.strip().splitlines():
        parts = line.split(":")
        if len(parts) >= 4:
            rows.append([parts[0], parts[2], parts[3]])
    return rows, ""


def _user_menu(ctx: ModuleContext, username: str) -> None:
    while True:
        items = [("Details", "getent passwd <user>"), ("Change password", ""),
                 ("Modify", "shell, groups, home, full name"), ("Lock", ""),
                 ("Unlock", ""), ("Delete", "irreversible"), ("Back", "")]
        idx = menu(ctx.stdscr, f"User {username}", items, ctx._colors)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rc, out, err = run(["getent", "passwd", username])
            message_box(ctx.stdscr, f"User {username}", out.splitlines() or [err], ctx._colors)
        elif idx == 1:
            pw = text_input(ctx.stdscr, "New password:", True)
            if pw:
                run_operation(ctx.stdscr, ctx, "user_set_password",
                              {"username": username, "password": pw}, ctx._colors)
        elif idx == 2:
            shell = text_input(ctx.stdscr, "Shell (empty to keep):", True)
            groups = text_input(ctx.stdscr, "Supplementary groups (comma-separated):", True)
            run_operation(ctx.stdscr, ctx, "user_modify",
                          {"username": username, "shell": shell or None,
                           "groups": [g.strip() for g in groups.split(",")] if groups else None},
                          ctx._colors)
        elif idx == 3:
            run_operation(ctx.stdscr, ctx, "user_lock", {"username": username}, ctx._colors)
        elif idx == 4:
            run_operation(ctx.stdscr, ctx, "user_unlock", {"username": username}, ctx._colors)
        elif idx == 5:
            if confirm(ctx.stdscr, f"Delete user {username}?", ctx._colors):
                run_operation(ctx.stdscr, ctx, "user_delete",
                              {"username": username, "remove_home": False}, ctx._colors)


def _firewall_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["ufw", "status", "verbose"])
    message_box(ctx.stdscr, "UFW status", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "UFW action",
                  [("Enable", ""), ("Disable", ""), ("Allow rule", ""), ("Deny rule", ""),
                   ("Delete rule", ""), ("Back", "")], colors_ok)
    if action == 0:
        run_operation(ctx.stdscr, ctx, "ufw_enable", {}, colors_ok)
    elif action == 1:
        run_operation(ctx.stdscr, ctx, "ufw_disable", {}, colors_ok)
    elif action == 2:
        rule = text_input(ctx.stdscr, "Allow rule (e.g. 22/tcp):", True)
        if rule:
            run_operation(ctx.stdscr, ctx, "ufw_rule", {"action": "allow", "rule": rule}, colors_ok)
    elif action == 3:
        rule = text_input(ctx.stdscr, "Deny rule (e.g. 22/tcp):", True)
        if rule:
            run_operation(ctx.stdscr, ctx, "ufw_rule", {"action": "deny", "rule": rule}, colors_ok)
    elif action == 4:
        rule = text_input(ctx.stdscr, "Rule to delete (e.g. 22/tcp):", True)
        if rule:
            run_operation(ctx.stdscr, ctx, "ufw_rule",
                          {"action": "allow", "rule": rule, "delete": True}, colors_ok)


def _secure_boot_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["mokutil", "--sb-valid"])
    message_box(ctx.stdscr, "Secure Boot", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "Secure Boot action",
                  [("Enroll MOK", "import certificate"), ("Delete MOK", "revoke certificate"),
                   ("Back", "")], colors_ok)
    if action == 0:
        key = text_input(ctx.stdscr, "Certificate path (.der/.crt):", True)
        if key:
            pw = text_input(ctx.stdscr, "One-time MOK password:", True)
            if pw:
                run_operation(ctx.stdscr, ctx, "mok_enroll", {"key": key, "password": pw}, colors_ok)
    elif action == 1:
        key = text_input(ctx.stdscr, "Certificate path to delete:", True)
        if key:
            run_operation(ctx.stdscr, ctx, "mok_delete", {"key": key}, colors_ok)


def run_users(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        items = [("Users", "Local user accounts"), ("Groups", "Local groups"),
                 ("Password policy", "System password policy"), ("Firewall (UFW)", ""),
                 ("Secure Boot / MOK", ""), ("AppArmor", ""), ("Back", "")]
        idx = menu(ctx.stdscr, "Users & Security", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rows, err = _users(ctx)
            if err:
                message_box(ctx.stdscr, "Users", [err], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Users", [(r[0], r[4]) for r in rows], colors_ok)
            if sel >= 0:
                _user_menu(ctx, rows[sel][0])
        elif idx == 1:
            rows, err = _groups(ctx)
            if err:
                message_box(ctx.stdscr, "Groups", [err], colors_ok)
                continue
            cols = [("group", 16), ("gid", 8), ("members", 40)]
            list_view(ctx.stdscr, "Groups", cols, rows, colors_ok)
        elif idx == 2:
            rc, out, err = run(["cat", "/etc/login.defs"])
            message_box(ctx.stdscr, "login.defs", out.splitlines() or [err], colors_ok)
            run_operation(ctx.stdscr, ctx, "password_policy",
                          {"minlen": 8, "maxdays": 99999, "mindays": 0, "warn": 7}, colors_ok)
        elif idx == 3:
            _firewall_menu(ctx)
        elif idx == 4:
            _secure_boot_menu(ctx)
        elif idx == 5:
            rc, out, err = run(["aa-status"])
            message_box(ctx.stdscr, "AppArmor status", out.splitlines() or [err], colors_ok)


register_module("users", "Security", "Users & Security",
                "Users, groups, password policy, UFW, Secure Boot, AppArmor", run_users)
