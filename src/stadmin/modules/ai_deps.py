"""AI-assisted Dependency Resolution.

Read-only discovery and simulation by default. Conventional OK and AI OK
execute repairs only through allow-listed ops with explicit approval;
destructive package removal is never executed automatically.
"""
from __future__ import annotations

from stadmin.core import ai
from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, host_label, menu, message_box, run, run_operation,
)

DEPS_OPS = ["apt_repair", "apt_install", "dpkg_configure"]


def _deps_context() -> str:
    return ai.gather({
        "dpkg audit": ["dpkg", "--audit"],
        "apt-get check": ["apt-get", "check"],
        "simulate repair (non-destructive)": ["apt-get", "-s", "install", "-f"],
        "held packages": ["apt-mark", "showhold"],
    })


def _investigate(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    prov = ai.active_provider()
    if not prov or not prov.get("base_url"):
        message_box(ctx.stdscr, "Dependency Resolution",
                    ["No LLM provider configured.",
                     "Open Artificial Intelligence > AI Configuration."],
                    colors_ok)
        return
    messages = [
        {"role": "system", "content": ai.ops_prompt(DEPS_OPS) +
         " Investigate and explain. Only emit ops JSON when a plan is "
         "requested. Never propose removing packages automatically."},
        {"role": "user", "content":
         f"Target machine: {host_label()}\nSystem information:\n"
         f"{_deps_context()}\n\n"
         "Investigate the dependency problems and explain proposed "
         "corrections. If a minimal repair plan is appropriate, emit it as "
         "the ops JSON."},
    ]
    try:
        reply = ai.chat(prov, messages, timeout=180)
    except Exception as e:  # noqa: BLE001
        message_box(ctx.stdscr, "AI analysis", [f"ERROR: {e}"], colors_ok)
        return
    ai.audit("deps-investigate", f"target={host_label()} " + reply[:2000])
    message_box(ctx.stdscr, "AI analysis",
                reply.splitlines()[:80] or ["(empty)"], colors_ok)
    ops, rejected = ai.extract_ops(reply)
    for r in rejected:
        message_box(ctx.stdscr, "AI analysis", [f"REJECTED: {r}"], colors_ok)
    for o in ops:
        if o["op"] in ("apt_remove", "apt_purge"):
            message_box(ctx.stdscr, "AI analysis",
                        [f"REJECTED: destructive op {o['op']} is not executed "
                         "automatically"], colors_ok)
            continue
        run_operation(ctx.stdscr, ctx, o["op"], o["args"], colors_ok)
        ai.audit("executed", f"{o['op']} {o['args']}")


def run_ai_deps(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    while True:
        items = [("Report problems", "read-only discovery"),
                 ("Simulate repair", "apt-get -s, no changes"),
                 ("Investigate with AI", "explain + proposed fixes"),
                 ("AI OK", "iterative AI investigation + execution"),
                 ("Apply repair (OK)", "apt_repair op"),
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
            _investigate(ctx)
        elif idx == 3:
            if ai.active_provider():
                ai.run_ai_ok(ctx.stdscr, ctx,
                             "Resolve broken/held package dependencies on "
                             "this machine and verify the package state.",
                             _deps_context, DEPS_OPS,
                             target_label=host_label())
        elif idx == 4:
            run_operation(ctx.stdscr, ctx, "apt_repair", {}, colors_ok)
            ai.audit("executed", f"target={host_label()} apt_repair {{}}")
            message_box(ctx.stdscr, "Verification",
                        ai.gather({"dpkg audit": ["dpkg", "--audit"],
                                   "apt-get check": ["apt-get", "check"]})
                        .splitlines(), colors_ok)


register_module("ai_deps", "Artificial Intelligence", "Dependency Resolution",
                "Broken/held packages, simulated repairs", run_ai_deps)