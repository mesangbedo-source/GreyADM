"""Bootloader, kernel, EFI and system information module."""
from __future__ import annotations

import os
import re

from greyadm.modules import register_module
from greyadm.modules import software as _pkgmod
from greyadm.modules.base import (
    ModuleContext, confirm, list_view, menu, message_box, run, run_operation,
    section_lines, text_input,
)


def _kernel_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["uname", "-r"])
    current = out.strip()
    message_box(ctx.stdscr, "Kernel", [f"Current kernel: {current}"], colors_ok)
    action = menu(ctx.stdscr, "Kernel action",
                  [("Update initramfs", ""), ("Set GRUB default", "current kernel"),
                   ("List installed kernels", ""), ("Back", "")], colors_ok)
    if action == 0:
        # initramfs_update is Debian-only (update-initramfs); route to the
        # dracut equivalent on rpm hosts (F45-D04).
        run_operation(ctx.stdscr, ctx, _pkgmod._op_for("initramfs_update"),
                      {}, colors_ok)
    elif action == 1:
        run_operation(ctx.stdscr, ctx, "grub_default_set",
                      {"key": "GRUB_DEFAULT", "value": "0"}, colors_ok)
    elif action == 2:
        rc, out, err = run(["ls", "/boot/vmlinuz-*"])
        message_box(ctx.stdscr, "Installed kernels", out.splitlines() or [err], colors_ok)


def _efi_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["efibootmgr", "-v"])
    message_box(ctx.stdscr, "EFI boot entries", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "EFI action",
                  [("Create entry", ""), ("Delete entry", "irreversible"),
                   ("Set boot order", ""), ("Back", "")], colors_ok)
    if action == 0:
        label = text_input(ctx.stdscr, "Entry label:", True)
        if label:
            loader = text_input(ctx.stdscr, "Loader path (e.g. \\EFI\\ubuntu\\shimx64.efi):", True)
            if loader:
                disk = text_input(ctx.stdscr, "Disk (e.g. /dev/nvme0n1):", True)
                if disk:
                    part = text_input(ctx.stdscr, "Partition number:", True)
                    if part:
                        run_operation(ctx.stdscr, ctx, "efi_boot_create",
                                      {"label": label, "loader": loader, "disk": disk,
                                       "partition": int(part)}, colors_ok)
    elif action == 1:
        num = text_input(ctx.stdscr, "Boot number (e.g. 0001):", True)
        if num and confirm(ctx.stdscr, f"Delete EFI boot entry {num}?", colors_ok):
            run_operation(ctx.stdscr, ctx, "efi_boot_delete", {"bootnum": num}, colors_ok)
    elif action == 2:
        order = text_input(ctx.stdscr, "Boot order (comma-separated hex numbers):", True)
        if order:
            run_operation(ctx.stdscr, ctx, "efi_boot_order", {"order": order}, colors_ok)


def _grub_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["cat", "/etc/default/grub"])
    message_box(ctx.stdscr, "/etc/default/grub", out.splitlines() or [err], colors_ok)
    action = menu(ctx.stdscr, "GRUB action",
                  [("Set kernel command line", ""), ("Set default entry", ""),
                   ("Reboot once", ""), ("Back", "")], colors_ok)
    if action == 0:
        param = text_input(ctx.stdscr, "Kernel parameter (e.g. quiet splash):", True)
        if param:
            run_operation(ctx.stdscr, ctx, "grub_cmdline",
                          {"action": "add", "param": param}, colors_ok)
    elif action == 1:
        entry = text_input(ctx.stdscr, "GRUB entry (0 for first, or entry name):", True)
        if entry:
            run_operation(ctx.stdscr, ctx, "grub_default_entry", {"entry": entry}, colors_ok)
    elif action == 2:
        entry = text_input(ctx.stdscr, "GRUB entry to boot once:", True)
        if entry:
            run_operation(ctx.stdscr, ctx, "grub_reboot_once", {"entry": entry}, colors_ok)


def _system_info(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    # Line caps keep every section heading on screen even at 80x24
    # (visible window h-3 = 21 rows: 4 headings + 4 separators + caps);
    # the truncation marker + scrolling keep the full output accessible.
    lines = []
    rc, out, err = run(["lscpu"])
    if rc == 0:
        lines.extend(section_lines(out, "CPU:", 5))
    rc, out, err = run(["free", "-h"])
    if rc == 0:
        lines.extend(["", *section_lines(out, "Memory:", 3)])
    rc, out, err = run(["lsblk", "-o", "NAME,SIZE,TYPE,MOUNTPOINT"])
    if rc == 0:
        lines.extend(["", *section_lines(out, "Block devices:", 4)])
    rc, out, err = run(["uname", "-a"])
    if rc == 0:
        lines.extend(["", *section_lines(out, "Kernel:", 1)])
    message_box(ctx.stdscr, "System information", lines, colors_ok)


def run_bootloader(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        items = [("Boot loader (GRUB)", ""), ("Kernel", "initramfs, installed kernels"),
                 ("EFI boot entries", ""), ("System information", ""), ("Back", "")]
        idx = menu(ctx.stdscr, "Bootloader", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            _grub_menu(ctx)
        elif idx == 1:
            _kernel_menu(ctx)
        elif idx == 2:
            _efi_menu(ctx)
        elif idx == 3:
            _system_info(ctx)


register_module("bootloader", "System", "Bootloader",
                "GRUB, kernel, EFI boot entries, system information", run_bootloader)
