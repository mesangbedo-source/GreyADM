"""Hardware and GPU information module.

Interactive monitors (nvtop, htop, iotop) are integrated as native
executables: the ncurses screen is suspended with curses.endwin(), the
tool runs directly on the terminal, and curses is restored afterwards.
"""
from __future__ import annotations

import shutil

from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, have, list_view, menu, message_box, pkg_install_hint, run,
    search_menu, section_lines, text_input,
)

MENU_ITEMS = [
    ("Hardware Information", "CPU, USB, PCI, sensors"),
    ("GPU Information", "nvidia-smi"),
    ("GPU Monitor", "nvtop"),
    ("CPU and Memory Monitor", "htop"),
    ("Disk I/O Monitor", "iotop"),
    ("Disks", "Block device list"),
    ("Back", ""),
]


def _hardware_info(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    lines = []
    rc, out, err = run(["lscpu"])
    if rc == 0:
        lines.extend(section_lines(out, "CPU:", 40))
    rc, out, err = run(["lsusb"])
    if rc == 0:
        lines.extend(["", *section_lines(out, "USB:", 20)])
    rc, out, err = run(["lspci"])
    if rc == 0:
        lines.extend(["", *section_lines(out, "PCI:", 40)])
    rc, out, err = run(["sensors"])
    if rc == 0:
        lines.extend(["", *section_lines(out, "Sensors:", 40)])
    message_box(ctx.stdscr, "Hardware information", lines, colors_ok)


def _gpu_info(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, out, err = run(["nvidia-smi"])
    if rc != 0:
        message_box(ctx.stdscr, "GPU", [err or "nvidia-smi not available"], colors_ok)
        return
    lines = out.splitlines()
    message_box(ctx.stdscr, "nvidia-smi", lines, colors_ok)
    action = menu(ctx.stdscr, "GPU action",
                  [("GPU utilization", "nvidia-smi dmon"), ("Back", "")], colors_ok)
    if action == 0:
        rc, out, err = run(["nvidia-smi", "dmon", "-c", "3"])
        message_box(ctx.stdscr, "GPU monitor", out.splitlines() or [err], colors_ok)


def _run_monitor(ctx: ModuleContext, binary: str, title: str,
                 needs_root: bool = False) -> None:
    """Run an interactive monitor (nvtop/htop/iotop) on the terminal.

    Suspends the ncurses screen, lets the tool own the terminal, then
    restores curses. Missing binaries and missing root privileges are
    reported with an informative message instead of crashing.
    """
    import curses
    import os
    import subprocess
    colors_ok = ctx._colors
    if not have(binary):
        message_box(ctx.stdscr, title,
                    [f"{binary} is not installed.",
                     # monitors run on the GreyADM terminal machine -> local
                     # distro guidance (audit round 2; was hardcoded apt)
                     pkg_install_hint(binary, local=True),
                     "then reopen this menu."], colors_ok)
        return
    argv = [binary]
    if needs_root and os.geteuid() != 0:
        path = shutil.which(binary) or binary
        rc0, _, _err0 = run(["sudo", "-n", path, "--version"])
        if rc0 != 0:
            message_box(ctx.stdscr, title,
                        [f"{title} requires root privileges.",
                         "Start GreyADM with sudo, or ask an administrator to add a",
                         "sudoers rule for this tool."], colors_ok)
            return
        argv = ["sudo", "-n", path]
    curses.endwin()
    try:
        # inherits stdin/stdout/stderr: the tool is fully interactive
        rc = subprocess.run(argv).returncode
    except KeyboardInterrupt:
        rc = 130
    except OSError as e:
        curses.doupdate()
        message_box(ctx.stdscr, title, [f"ERROR: could not run {title}: {e}"],
                    colors_ok)
        return
    curses.doupdate()
    curses.flushinp()


def _disks_info(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    d = ctx.snapshot.get("probes", {}).get("disks", {})
    if not d.get("available"):
        message_box(ctx.stdscr, "Disks", [d.get("reason", "unavailable")], colors_ok)
        return
    cols = [("disk", 14), ("size", 12), ("rota", 6), ("model", 24), ("partitions", 10)]
    rows = []
    for disk in d.get("disks", []):
        rows.append([disk["path"], disk.get("size", ""), str(disk.get("rota", "")),
                     (disk.get("model") or "")[:24], str(len(disk.get("partitions", [])))])
    list_view(ctx.stdscr, "Disks", cols, rows, colors_ok)


def run_hardware(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    idx = 0
    while True:
        # start=idx keeps the selected entry after a monitor exits
        idx = menu(ctx.stdscr, "Hardware", MENU_ITEMS, colors_ok, start=idx)
        if idx in (-1, len(MENU_ITEMS) - 1):
            return
        if idx == 0:
            _hardware_info(ctx)
        elif idx == 1:
            _gpu_info(ctx)
        elif idx == 2:
            _run_monitor(ctx, "nvtop", "NVTOP")
        elif idx == 3:
            _run_monitor(ctx, "htop", "HTOP")
        elif idx == 4:
            _run_monitor(ctx, "iotop", "IOTOP", needs_root=True)
        elif idx == 5:
            _disks_info(ctx)


register_module("hardware", "Hardware", "Hardware",
                "CPU, GPU, USB, PCI, sensors, disks", run_hardware)