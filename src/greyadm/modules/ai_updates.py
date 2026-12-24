"""AI-assisted Software Updates: APT, Flatpak and AppImage.

Discovery is read-only. Conventional OK executes LLM-proposed allow-listed
operations through the existing backend with per-op approval; AI OK runs
the iterative investigate/propose/execute/verify loop. The LLM never
receives a shell.
"""
from __future__ import annotations

import glob
import os

from greyadm.core import ai
from greyadm.modules import register_module
from greyadm.modules import software as _pkgmod
from greyadm.modules.base import (
    ModuleContext, have, host_label, menu, message_box, run_operation,
    search_menu,
)

APPIMAGE_DIRS = ["~/AppImage", "~/.local/bin", "/opt", "/usr/local/bin"]
APT_OPS = ["apt_update", "apt_upgrade", "apt_install", "apt_repair",
           "dpkg_configure", "apt_hold", "apt_unhold"]
# rpm hosts: no apt_repair/dpkg_configure equivalents; update->makecache,
# upgrade, install, holds via versionlock.
DNF_UPDATES_OPS = ["dnf_makecache", "dnf_upgrade", "dnf_install",
                   "dnf_hold", "dnf_unhold"]


def _upd_ops() -> list[str]:
    return DNF_UPDATES_OPS if _pkgmod._pkg_backend() == "rpm" else APT_OPS


def _provider_or_message(ctx: ModuleContext, title: str):
    prov = ai.active_provider()
    if not prov or not prov.get("base_url"):
        message_box(ctx.stdscr, title,
                    ["No LLM provider configured.",
                     "Open Artificial Intelligence > AI Configuration first."],
                    ctx._colors)
        return None
    return prov


def _ask(ctx: ModuleContext, prov: dict, context: str, question: str,
         title: str = "AI analysis") -> None:
    messages = [
        {"role": "system", "content": ai.ops_prompt(
            _upd_ops() + ["flatpak_update", "flatpak_repair"]) +
            " Explain findings in plain text when asked to investigate; "
            "only emit the ops JSON when asked for a plan."},
        {"role": "user", "content":
         f"Target machine: {host_label()}\nSystem information:\n{context}\n\n{question}"},
    ]
    try:
        reply = ai.chat(prov, messages)
    except Exception as e:  # noqa: BLE001
        message_box(ctx.stdscr, title, [f"ERROR: {e}"], ctx._colors)
        return
    ai.audit(title, f"target={host_label()} question={question[:200]}")
    message_box(ctx.stdscr, title, reply.splitlines() or ["(empty reply)"],
                ctx._colors)


def _plan_and_apply(ctx: ModuleContext, prov: dict, context: str,
                    question: str, allowed: list[str]) -> None:
    """Conventional OK: LLM proposes, user approves each op, backend executes."""
    colors_ok = ctx._colors
    messages = [
        {"role": "system", "content": ai.ops_prompt(allowed) +
         " Propose the minimal set of operations. Emit ONLY json in a "
         "```json block: {\"ops\": [{\"op\": \"...\", \"args\": {...}}]}. "
         "Never propose removing packages unless explicitly asked."},
        {"role": "user", "content":
         f"Target machine: {host_label()}\nSystem information:\n{context}\n\n{question}"},
    ]
    try:
        reply = ai.chat(prov, messages, timeout=180)
    except Exception as e:  # noqa: BLE001
        message_box(ctx.stdscr, "AI plan", [f"ERROR: {e}"], colors_ok)
        return
    ops, rejected = ai.extract_ops(reply)
    message_box(ctx.stdscr, "AI plan",
                (reply.splitlines()[:60] or ["(empty reply)"]), colors_ok)
    for r in rejected:
        message_box(ctx.stdscr, "AI plan", [f"REJECTED: {r}"], colors_ok)
    if not ops:
        message_box(ctx.stdscr, "AI plan",
                    ["no valid operations proposed; nothing executed"], colors_ok)
        return
    ai.audit("plan", f"target={host_label()} proposed={[o['op'] for o in ops]}")
    for o in ops:
        run_operation(ctx.stdscr, ctx, o["op"], o["args"], colors_ok)
        ai.audit("executed", f"{o['op']} {o['args']}")


# ---------------------------------------------------------------- APT

def _apt_context() -> str:
    if _pkgmod._pkg_backend() == "rpm":
        return ai.gather({
            "upgradable packages": ["dnf", "repoquery", "--upgrades", "-q"],
            "held packages (versionlock)": ["dnf", "versionlock", "list"],
            "dnf check (broken deps)": ["dnf", "check"],
        })
    return ai.gather({
        "apt list --upgradable": ["sh", "-c",
                                  "apt list --upgradable 2>/dev/null | head -60"],
        "held packages": ["apt-mark", "showhold"],
        "dpkg audit (broken)": ["dpkg", "--audit"],
        "apt-get check": ["apt-get", "check"],
    })


def _apt_flow(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rpm = _pkgmod._pkg_backend() == "rpm"
    title = "Package updates" if rpm else "APT updates"
    state = "Package state" if rpm else "APT state"
    while True:
        items = [("Summarize pending updates", "read-only"),
                 ("Investigate with AI", "explain problems"),
                 ("Plan & execute (OK)", "approved ops, conventional backend"),
                 ("AI OK", "iterative AI investigation + execution"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, title, items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            message_box(ctx.stdscr, state, _apt_context().splitlines(),
                        colors_ok)
        elif idx == 1:
            prov = _provider_or_message(ctx, title)
            if prov:
                _ask(ctx, prov, _apt_context(),
                     "Investigate the package state: summarize pending "
                     "updates, held packages and any broken dependencies.")
        elif idx == 2:
            prov = _provider_or_message(ctx, title)
            if prov:
                _plan_and_apply(ctx, prov, _apt_context(),
                                "Plan the update/repair operations for this "
                                "system.", _upd_ops())
                message_box(ctx.stdscr, "Verification",
                            _apt_context().splitlines(), colors_ok)
        elif idx == 3:
            prov = _provider_or_message(ctx, title)
            if prov:
                ai.run_ai_ok(ctx.stdscr, ctx,
                             "Update the system packages and repair any "
                             "broken dependencies; verify the final package "
                             "state.", _apt_context, _upd_ops(),
                             target_label=host_label())


# ---------------------------------------------------------------- Flatpak

def _flatpak_context() -> str:
    if not have("flatpak"):
        return "flatpak not installed"
    return ai.gather({
        "apps": ["flatpak", "list", "--app", "--columns=name,application,branch"],
        "runtimes": ["flatpak", "list", "--runtime",
                     "--columns=name,application,branch"],
    })


def _flatpak_flow(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    context = _flatpak_context()
    while True:
        items = [("Show installed apps/runtimes", "read-only"),
                 ("Investigate with AI", "dependency/runtime problems"),
                 ("Update all (OK)", "flatpak_update op"),
                 ("AI OK", "iterative AI investigation + execution"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Flatpak updates", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            message_box(ctx.stdscr, "Flatpak", context.splitlines(), colors_ok)
        elif idx == 1:
            prov = _provider_or_message(ctx, "Flatpak")
            if prov:
                _ask(ctx, prov, context,
                     "Investigate Flatpak dependency or runtime problems and "
                     "summarize what needs updating.")
        elif idx == 2:
            run_operation(ctx.stdscr, ctx, "flatpak_update", {}, colors_ok)
            ai.audit("executed", f"target={host_label()} flatpak_update {{}}")
        elif idx == 3:
            prov = _provider_or_message(ctx, "Flatpak")
            if prov:
                ai.run_ai_ok(ctx.stdscr, ctx,
                             "Update Flatpak apps/runtimes and resolve any "
                             "runtime problems.", _flatpak_context,
                             ["flatpak_update", "flatpak_repair",
                              "flatpak_install"], target_label=host_label())


# ---------------------------------------------------------------- AppImage

def _appimage_scan() -> list[list[str]]:
    rows = []
    for d in APPIMAGE_DIRS:
        path = os.path.expanduser(d)
        for f in sorted(glob.glob(os.path.join(path, "*.AppImage"))):
            zsync = os.path.exists(f + ".zsync") or os.path.exists(
                f.replace(".AppImage", ".zsync"))
            sha = os.path.exists(f + ".sha256")
            rows.append([os.path.basename(f), f,
                         f"{os.path.getsize(f) // (1024 * 1024)} MiB",
                         "zsync" if zsync else ("sha256" if sha else "unknown"),
                         f"{zsync}|{sha}"])
    return rows


def _appimage_flow(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rows = _appimage_scan()
    if not rows:
        message_box(ctx.stdscr, "AppImage",
                    ["no .AppImage files found in: " + ", ".join(APPIMAGE_DIRS)],
                    colors_ok)
        return
    items = [(r[0], f"{r[1]}  [{r[3]}]") for r in rows]
    sel = search_menu(ctx.stdscr, "AppImages", items, colors_ok)
    if sel < 0:
        return
    row = rows[sel]
    items = [("Investigate with AI", ""), ("Update via zsync", "keeps .prev backup"),
             ("Back", "")]
    idx = menu(ctx.stdscr, f"AppImage {row[0]}", items, colors_ok)
    if idx == 0:
        prov = _provider_or_message(ctx, "AppImage")
        if not prov:
            return
        context = ai.gather({"appimage": ["ls", "-la", os.path.dirname(row[1])]})
        if os.path.exists(row[1] + ".zsync"):
            context += "\n\n" + ai.gather({"update info": ["cat", row[1] + ".zsync"]})
        _ask(ctx, prov, context,
             f"Investigate compatibility/dependency problems for {row[1]} and "
             "establish whether an update source exists. Do not invent one.")
    elif idx == 1:
        _appimage_zsync_update(ctx, row)


def _appimage_zsync_update(ctx: ModuleContext, row: list[str]) -> None:
    colors_ok = ctx._colors
    path, zsync = row[1], None
    for cand in (path + ".zsync", path.replace(".AppImage", ".zsync")):
        if os.path.exists(cand):
            zsync = cand
            break
    if not zsync or not have("zsync"):
        message_box(ctx.stdscr, "AppImage update",
                    ["zsync metadata or zsync tool unavailable; "
                     "update source cannot be established automatically."],
                    colors_ok)
        return
    import shutil
    import subprocess
    new = path + ".new"
    prev = path + ".prev"
    try:
        p = subprocess.run(["zsync", "-i", path, "-o", new, zsync],
                           capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        message_box(ctx.stdscr, "AppImage update", [f"ERROR: {e}"], colors_ok)
        return
    if p.returncode != 0 or not os.path.exists(new) or os.path.getsize(new) == 0:
        message_box(ctx.stdscr, "AppImage update",
                    [f"zsync failed rc={p.returncode}", p.stderr[:800]], colors_ok)
        return
    sha_file = path + ".sha256"
    if os.path.exists(sha_file):
        import hashlib
        want = open(sha_file).read().split()[0].lower()
        got = hashlib.sha256(open(new, "rb").read()).hexdigest()
        if got != want:
            os.unlink(new)
            message_box(ctx.stdscr, "AppImage update",
                        [f"ERROR: sha256 mismatch (want {want}, got {got})"],
                        colors_ok)
            return
    shutil.copy2(path, prev)          # rollback copy of the working version
    os.replace(new, path)
    os.chmod(path, 0o755)
    ai.audit("appimage-update", f"{path} updated via zsync; backup {prev}")
    message_box(ctx.stdscr, "AppImage update",
                [f"OK: {path} updated; previous version kept at {prev}"],
                colors_ok)


def run_ai_updates(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rpm = _pkgmod._pkg_backend() == "rpm"
    while True:
        items = [("Package updates" if rpm else "APT updates",
                  "packages, holds, broken deps"),
                 ("Flatpak updates", "apps and runtimes"),
                 ("AppImage updates", "discovery, zsync, rollback"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Software Updates", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            _apt_flow(ctx)
        elif idx == 1:
            _flatpak_flow(ctx)
        elif idx == 2:
            _appimage_flow(ctx)


register_module("ai_updates", "Artificial Intelligence", "Software Updates",
                "Package (APT/dnf)/Flatpak/AppImage updates with LLM assistance",
                run_ai_updates)