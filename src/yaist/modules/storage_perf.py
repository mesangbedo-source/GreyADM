"""Storage performance module: read-only per-device I/O statistics.

Uses `iostat -x` (sysstat).  Strictly read-only — the op samples device
I/O counters and never touches data.  The first iostat report is the
since-boot average; the UI shows all reports so the user can compare.
"""
from __future__ import annotations

import json

from yaist.modules import register_module
from yaist.modules.base import ModuleContext, have, message_box


def _sample(ctx: ModuleContext, interval: int, count: int):
    """Run the read-only storage_perf op via the helper; return (lines, err)."""
    from yaist.core.execute import run_helper
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": "storage_perf",
                                    "args": {"interval": interval,
                                             "count": count}}]})
    res = run_helper(["--execute"], stdin=payload)
    results = res.get("results") or [{}]
    r0 = results[0]
    if res.get("ok"):
        out = (r0.get("stdout") or "").strip()
        return (out.splitlines() if out else ["(no output)"]), ""
    err = r0.get("error") or res.get("error") or "helper failed"
    return [f"ERROR: {err}"], err


def run_perf(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    if not have("iostat"):
        message_box(ctx.stdscr, "Storage Performance",
                    ["iostat not found — install sysstat"], colors_ok)
        return
    lines, err = _sample(ctx, 2, 3)
    if err and len(lines) == 1:
        message_box(ctx.stdscr, "Storage Performance", lines, colors_ok)
        return
    header = ["iostat -x (2s x 3 reports) — last report is the delta;",
              "first report averages since boot.", ""]
    message_box(ctx.stdscr, "Storage Performance", header + lines, colors_ok)


register_module("perf", "Storage", "Storage Performance",
                "Per-device I/O statistics (iostat, read-only)", run_perf)