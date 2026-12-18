"""Read-only disk usage analysis (MX Cleanup-inspired).

Idea adopted from MX Linux's mx-cleanup (GPL-3.0): show where disk space
goes. STAdmin's version is strictly read-only — it never deletes anything
(per safety constraints, deletion would need explicit approval outside
AI OK). Pure analysis + optional AI explanation.
"""
from __future__ import annotations

import os

from stadmin.core import ai
from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, fmt_bytes, host_label, list_view, menu, message_box, run,
)

SCAN_DIRS = ["~/.cache", "~/.local/share/Trash", "~/Downloads",
             "/var/log", "/var/cache/apt", "/tmp"]


def scan_usage() -> list[list[str]]:
    rows = []
    for d in SCAN_DIRS:
        path = os.path.expanduser(d)
        if not os.path.isdir(path):
            continue
        rc, out, err = run(["du", "-sh", path], timeout=10)
        if rc == 0 and out.strip():
            size = out.split()[0]
            rows.append([path, size])
        elif rc == 124:
            rows.append([path, "(scan timed out)"])
    rc, dfout, _ = run(["df", "-h", "--output=target,size,used,avail,pcent", "/"],
                       timeout=30)
    if rc == 0:
        for ln in dfout.strip().splitlines()[1:]:
            rows.append(["/ (filesystem)", ln.split()[-1] if ln.split() else ""])
    return rows


def run_diskusage(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rows = scan_usage()
    if not rows:
        message_box(ctx.stdscr, "Disk usage", ["no data (du/df failed?)"],
                    colors_ok)
        return
    message_box(ctx.stdscr, "Disk usage (read-only analysis)",
                [f"{r[0]}: {r[1]}" for r in rows] +
                ["", "Analysis only — nothing is deleted by STAdmin."],
                colors_ok)
    items = [("AI analyze (AI OK)", "LLM explains the usage"),
             ("Back", "")]
    idx = menu(ctx.stdscr, "Disk usage", items, colors_ok)
    if idx == 0:
        context = "\n".join(f"{r[0]}: {r[1]}" for r in rows)
        ai.run_ai_ok(ctx.stdscr, ctx,
                     "Explain this disk usage, identify large consumers and "
                     "safer cleanup candidates (explanation only — propose "
                     "no destructive operations).",
                     lambda: context, [], target_label=host_label())


register_module("diskusage", "Storage", "Disk Usage Analysis",
                "Read-only space analysis (MX Cleanup-inspired)", run_diskusage)