"""AI-assisted Dependency Resolution.

Read-only discovery and simulation by default. Repairs execute only
through the allow-listed apt_repair op with explicit approval; destructive
package removal is never proposed automatically.
"""
from __future__ import annotations

from stadmin.core import ai
from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, menu, message_box, run, run_operation,
)

DEPS_OPS = ["apt_repair", "apt_install", "dpkg_configure"]


def _deps_context() -> str:
    return ai.gather({
        "dpkg audit": ["dpkg", "--audit"],
        "apt-get check": ["apt-get", "check"],
        "simulate repair (non-destructive)": ["apt-get", "-s", "install", "-f"],
        "held packages": ["apt-mark", "showhold"],
    })


def run_ai_deps(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    cfg = ai.load_config()
    while True:
        items = [("Report problems", "read-only discovery"),
                 ("Simulate repair", "apt-get -s, no changes"),
                 ("Investigate with AI", "explain + proposed fixes"),
                 ("Apply repair (approved)", "apt_repair op"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Dependency Resolution", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            message_box(ctx.stdscr, "Package state", _deps_context().splitlines(),
                        colors_ok)
        elif idx == 1:
            rc, out, err = run(["apt-get", "-s", "install", "-f"])
            message_box(ctx.stdscr, "Simulated repair",
                        (out or err).splitlines(), colors_ok)
        elif idx == 2:
            if not cfg.get("base_url"):
                message_box(ctx.stdscr, "Dependency Resolution",
                            ["No LLM endpoint configured.",
                             "Open Artificial Intelligence > AI Configuration."],
                            colors_ok)
                continue
            messages = [
                {"role": "system", "content": ai.ops_prompt(DEPS_OPS) +
                 " Investigate and explain. Only emit ops JSON when a plan is "
                 "requested. Never propose removing packages automatically."},
                {"role": "user", "content":
                 f"System information:\n{_deps_context()}\n\n"
                 "Investigate the dependency problems and explain proposed "
                 "corrections. If a minimal repair plan is appropriate, emit "
                 "it as the ops JSON."},
            ]
            try:
                reply = ai.chat(cfg, messages, timeout=180)
            except Exception as e:  # noqa: BLE001
                message_box(ctx.stdscr, "AI analysis", [f"ERROR: {e}"], colors_ok)
                continue
            ai.audit("deps-investigate", reply[:2000])
            message_box(ctx.stdscr, "AI analysis",
                        reply.splitlines()[:80] or ["(empty)"], colors_ok)
            ops, rejected = ai.extract_ops(reply)
            for r in rejected:
                message_box(ctx.stdscr, "AI analysis", [f"REJECTED: {r}"],
                            colors_ok)
            for o in ops:
                if o["op"] in ("apt_remove", "apt_purge"):
                    message_box(ctx.stdscr, "AI analysis",
                                [f"REJECTED: destructive op {o['op']} is not "
                                 "executed automatically"], colors_ok)
                    continue
                run_operation(ctx.stdscr, ctx, o["op"], o["args"], colors_ok)
                ai.audit("executed", f"{o['op']} {o['args']}")
        elif idx == 3:
            run_operation(ctx.stdscr, ctx, "apt_repair", {}, colors_ok)
            ai.audit("executed", "apt_repair {}")
            message_box(ctx.stdscr, "Verification",
                        ai.gather({"dpkg audit": ["dpkg", "--audit"],
                                   "apt-get check": ["apt-get", "check"]})
                        .splitlines(), colors_ok)


register_module("ai_deps", "Artificial Intelligence", "Dependency Resolution",
                "Broken/held packages, simulated repairs", run_ai_deps)