"""Quick System Info module.

Idea adopted from MX Linux's quick-system-info-gui (GPL-3.0, MX-Linux):
inxi-based comprehensive system reporting. STAdmin's implementation is
original Python/ncurses; no MX code is copied. inxi is used when present
(it is packaged for Debian/Mint); a pure read-only command fallback keeps
the feature portable. Sensitive data policy: no environment variables,
credential files or API keys are ever collected. inxi -F includes network
identifiers (IP/MAC) like the MX tool; use the narrower views when sharing.

The report doubles as AI diagnostic context (credentials excluded).
"""
from __future__ import annotations

from stadmin.core import ai
from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, have, host_label, menu, message_box, run,
)


def collect_full_report() -> list[str]:
    """Comprehensive read-only report; inxi when available, else commands."""
    lines: list[str] = []
    if have("inxi"):
        rc, out, err = run(["inxi", "--tty", "-c", "0", "-F"], timeout=60)
        if rc == 0 and out.strip():
            return out.splitlines()
    lines.append(f"### uname\n{run(['uname', '-a'])[1].strip()}")
    for label, argv in [("lscpu", ["lscpu"]), ("memory", ["free", "-h"]),
                        ("block devices", ["lsblk", "-o", "NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS"]),
                        ("filesystems", ["df", "-h", "-x", "tmpfs", "-x", "devtmpfs"]),
                        ("pci", ["lspci"]), ("usb", ["lsusb"])]:
        rc, out, err = run(argv, timeout=30)
        body = (out or err).strip()
        if len(body) > 3000:
            body = body[:3000] + "\n... [truncated]"
        lines.append(f"### {label}\n{body}")
    return lines


def collect_services_logs() -> list[str]:
    return ai.gather({
        "failed units": ["systemctl", "--failed", "--no-pager", "--plain"],
        "running services": ["sh", "-c",
                             "systemctl list-units --type=service --state=running "
                             "--no-pager --no-legend | head -40"],
        "recent errors": ["sh", "-c",
                          "journalctl -p err -n 15 --no-pager 2>/dev/null"],
    }).splitlines()


def collect_storage() -> list[str]:
    return ai.gather({
        "lsblk": ["lsblk", "-o", "NAME,SIZE,ROTA,TYPE,FSTYPE,MOUNTPOINTS"],
        "df": ["df", "-h", "-x", "tmpfs", "-x", "devtmpfs"],
    }).splitlines()


def _show(ctx: ModuleContext, title: str, lines: list[str]) -> None:
    message_box(ctx.stdscr, title, lines or ["(no data)"], ctx._colors)


def run_sysinfo(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    while True:
        items = [("Full report", "inxi -F (or fallback commands)"),
                 ("Services & logs", "failed units, errors"),
                 ("Storage summary", "lsblk, df"),
                 ("AI diagnose (AI OK)", "LLM investigates the report"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Quick System Info", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            _show(ctx, "Quick system info", collect_full_report())
        elif idx == 1:
            _show(ctx, "Services & logs", collect_services_logs())
        elif idx == 2:
            _show(ctx, "Storage", collect_storage())
        elif idx == 3:
            report = "\n".join(collect_full_report())[:8000]
            ai.run_ai_ok(
                ctx.stdscr, ctx,
                "Investigate this system report for problems (failed "
                "services, kernel errors, resource exhaustion, suspicious "
                "state) and explain them. Propose operations only when "
                "clearly necessary.",
                lambda: report, [], target_label=host_label())


register_module("sysinfo", "System", "Quick System Info",
                "inxi-based system report, AI diagnostics", run_sysinfo)