"""Hardware and GPU information module."""
from __future__ import annotations

from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, list_view, menu, message_box, run, search_menu, text_input,
)


def _hardware_info(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    lines = []
    rc, out, err = run(["lscpu"])
    if rc == 0:
        lines.extend(["CPU:", out[:2000]])
    rc, out, err = run(["lsusb"])
    if rc == 0:
        lines.extend(["", "USB:", out[:1000]])
    rc, out, err = run(["lspci"])
    if rc == 0:
        lines.extend(["", "PCI:", out[:2000]])
    rc, out, err = run(["sensors"])
    if rc == 0:
        lines.extend(["", "Sensors:", out])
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
    while True:
        items = [("Hardware information", "CPU, USB, PCI, sensors"),
                 ("GPU", "nvidia-smi"),
                 ("Disks", "Block device list"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Hardware", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            _hardware_info(ctx)
        elif idx == 1:
            _gpu_info(ctx)
        elif idx == 2:
            _disks_info(ctx)


register_module("hardware", "Hardware", "Hardware",
                "CPU, GPU, USB, PCI, sensors, disks", run_hardware)
