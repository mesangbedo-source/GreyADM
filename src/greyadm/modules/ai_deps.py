"""AI-assisted Dependency Resolution.

Read-only discovery and simulation by default. Conventional OK and AI OK
execute repairs only through allow-listed ops with explicit approval;
destructive package removal is never executed automatically.
"""
from __future__ import annotations

from greyadm.core import ai
from greyadm.modules import register_module
from greyadm.modules import software as _pkgmod
from greyadm.modules.base import (
    ModuleContext, host_label, menu, message_box, run, run_operation,
)

DEPS_OPS = ["apt_repair", "apt_install", "dpkg_configure"]
# rpm hosts: no apt-style automatic repair op exists; the AI may propose
# installs and metadata refresh only (see the Apply-repair fallback below).
DNF_DEPS_OPS = ["dnf_install", "dnf_makecache"]
# Destructive removals are never executed automatically, on any backend.
DESTRUCTIVE_OPS = frozenset({"apt_remove", "apt_purge", "dnf_remove", "dnf_purge"})


def _backend() -> str:
    return _pkgmod._pkg_backend()


def _deps_ops() -> list[str]:
    return DNF_DEPS_OPS if _backend() == "rpm" else DEPS_OPS


def _deps_context() -> str:
    if _backend() == "rpm":
        return ai.gather({
            "dnf check (broken deps)": ["dnf", "check"],
            "held packages (versionlock)": ["dnf", "versionlock", "list"],
        })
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
        {"role": "system", "content": ai.ops_prompt(_deps_ops()) +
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
        if o["op"] in DESTRUCTIVE_OPS:
            message_box(ctx.stdscr, "AI analysis",
                        [f"REJECTED: destructive op {o['op']} is not executed "
                         "automatically"], colors_ok)
            continue
        run_operation(ctx.stdscr, ctx, o["op"], o["args"], colors_ok)
        ai.audit("executed", f"{o['op']} {o['args']}")


def run_ai_deps(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rpm = _backend() == "rpm"
    while True:
        items = [("Report problems", "read-only discovery"),
                 ("Simulate repair", "dnf check, read-only" if rpm
                  else "apt-get -s, no changes"),
                 ("Investigate with AI", "explain + proposed fixes"),
                 ("AI OK", "iterative AI investigation + execution"),
                 ("Apply repair (OK)", "read-only check fallback" if rpm
                  else "apt_repair op"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Dependency Resolution", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            message_box(ctx.stdscr, "Package state", _deps_context().splitlines(),
                        colors_ok)
        elif idx == 1:
            if rpm:
                # dnf has no apt-get -s repair simulation; the read-only
                # dependency check is the closest analog.
                rc, out, err = run(["dnf", "check"], timeout=60)
                message_box(ctx.stdscr, "Simulated repair",
                            ["(dnf: no simulation; read-only check)",
                             (out or err).strip() or "(no problems found)"],
                            colors_ok)
            else:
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
                             _deps_context, _deps_ops(),
                             target_label=host_label())
        elif idx == 4:
            if rpm:
                # Explicit backend-aware fallback: rpm has no apt-style
                # automatic repair; run the read-only check instead.
                rc, out, err = run(["dnf", "check"], timeout=60)
                lines = ["rpm backend: no apt-style automatic repair op;",
                         "read-only dependency check instead:", ""]
                lines += (out or err).splitlines() or ["(no problems found)"]
                message_box(ctx.stdscr, "Repair (rpm fallback)", lines,
                            colors_ok)
            else:
                run_operation(ctx.stdscr, ctx, "apt_repair", {}, colors_ok)
                ai.audit("executed", f"target={host_label()} apt_repair {{}}")
                message_box(ctx.stdscr, "Verification",
                            ai.gather({"dpkg audit": ["dpkg", "--audit"],
                                       "apt-get check": ["apt-get", "check"]})
                            .splitlines(), colors_ok)


register_module("ai_deps", "Artificial Intelligence", "Dependency Resolution",
                "Broken/held packages, simulated repairs", run_ai_deps)