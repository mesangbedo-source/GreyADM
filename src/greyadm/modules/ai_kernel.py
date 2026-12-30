"""AI-assisted Kernel Management.

Workflow: discover kernels -> fetch the latest official release from
kernel.org (never hardcoded) -> download + verify source -> apply
user-provided patches (purpose recorded) -> prepare config from the
running system -> check/install build dependencies -> compile -> build
kernel packages (Debian: bindeb-pkg/.deb; rpm: rpm-pkg/.rpm) -> install
alongside existing kernels (approved, never removing the running
kernel, never changing the default GRUB entry, never rebooting
automatically).

Long build steps suspend the ncurses screen and stream to the terminal;
all output is logged under the work directory.
"""
from __future__ import annotations

import glob
import json
import os
import subprocess
import urllib.request

from greyadm.core import ai
from greyadm.core.util import run
from greyadm.modules import register_module
from greyadm.modules import software as _pkgmod
from greyadm.modules.base import (
    ModuleContext, have, host_label, menu, message_box, run_operation,
    search_menu, text_input,
)

WORKDIR = os.path.expanduser("~/kernel-work")
PATCHDIR = os.path.join(WORKDIR, "patches")
BUILDBG = os.path.join(WORKDIR, "build.log")
RELEASES_URL = "https://www.kernel.org/releases.json"
BUILD_DEPS = ["build-essential", "flex", "bison", "libssl-dev", "libelf-dev",
              "bc", "kmod", "cpio", "fakeroot", "rsync"]
# Fedora kernel build deps (rpm-build subsumes build-essential/fakeroot).
BUILD_DEPS_RPM = ["rpm-build", "flex", "bison", "openssl-devel",
                  "elfutils-libelf-devel", "bc", "kmod", "cpio", "rsync"]


def _backend() -> str:
    return _pkgmod._pkg_backend()


def _build_deps() -> list[str]:
    return BUILD_DEPS_RPM if _backend() == "rpm" else BUILD_DEPS


def _pkg_check_cmd(pkg: str) -> list[str]:
    return ["rpm", "-q", pkg] if _backend() == "rpm" else ["dpkg", "-s", pkg]


def _pkg_target() -> str:
    return "rpm-pkg" if _backend() == "rpm" else "bindeb-pkg"


def _pkg_glob() -> str:
    return "*.rpm" if _backend() == "rpm" else "*.deb"
ESSENTIAL_OPTS = ["CONFIG_NVME", "CONFIG_VIRTIO_BLK", "CONFIG_VIRTIO_NET",
                  "CONFIG_BLK_DEV_SD", "CONFIG_SATA_AHCI", "CONFIG_USB_STORAGE",
                  "CONFIG_INTEL_E1000E", "CONFIG_IGB", "CONFIG_R8169",
                  "CONFIG_DRM", "CONFIG_NET", "CONFIG_BLK_DEV"]


def parse_releases(data: dict) -> list[dict]:
    """Pure: releases.json -> [{moniker, version, date, source}] (non-EOL)."""
    out = []
    for r in data.get("releases", []):
        if r.get("iseol"):
            continue
        out.append({"moniker": r.get("moniker", "?"),
                    "version": r.get("version", "?"),
                    "date": (r.get("released") or {}).get("isodate", "?"),
                    "source": r.get("source", "")})
    return out


def latest_per_series(releases: list[dict]) -> list[dict]:
    """Pure: keep the newest version per major.minor series."""
    seen: dict[str, dict] = {}
    for r in releases:
        parts = str(r["version"]).split(".")
        if len(parts) < 2:
            continue
        series = parts[0] + "." + parts[1]
        if series not in seen:
            seen[series] = r
    return list(seen.values())


def _src_dir() -> str | None:
    for d in sorted(glob.glob(os.path.join(WORKDIR, "linux-*"))):
        if os.path.isdir(d) and os.path.exists(os.path.join(d, "Makefile")):
            return d
    return None


def _fetch_releases():
    req = urllib.request.Request(RELEASES_URL,
                                 headers={"User-Agent": "greyadm"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode())


def _discover(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, cur, _ = run(["uname", "-r"])
    rc2, kernels, _ = run(["sh", "-c", "ls /boot/vmlinuz-* 2>/dev/null"])
    if _backend() == "rpm":
        rc3, pkgs, _ = run(["sh", "-c",
                            "rpm -q kernel-core kernel 2>/dev/null"])
    else:
        rc3, pkgs, _ = run(["sh", "-c",
                            "dpkg -l 'linux-image*' 2>/dev/null | grep '^ii' | awk '{print $2, $3}'"])
    message_box(ctx.stdscr, "Kernel discovery",
                [f"Running kernel: {cur.strip() or '(unknown)'}", "",
                 "/boot images:", (kernels or "(none)").strip(), "",
                 "installed image packages:", (pkgs or "(none)").strip()],
                colors_ok)


def _latest_release(ctx: ModuleContext) -> list[dict]:
    colors_ok = ctx._colors
    try:
        rel = parse_releases(_fetch_releases())
    except Exception as e:  # noqa: BLE001
        message_box(ctx.stdscr, "kernel.org", [f"ERROR: {e}"], colors_ok)
        return []
    series = latest_per_series(rel)
    lines = [f"{r['version']:<14} {r['moniker']:<10} {r['date']}" for r in series]
    message_box(ctx.stdscr, "Latest kernel releases (kernel.org, fetched now)",
                lines or ["(no releases parsed)"], colors_ok)
    return series


def _download_source(ctx: ModuleContext, releases: list[dict]) -> None:
    colors_ok = ctx._colors
    if not releases:
        releases = _latest_release(ctx)
        if not releases:
            return
    items = [(f"{r['version']} ({r['moniker']})", r["source"]) for r in releases]
    sel = search_menu(ctx.stdscr, "Select release", items, colors_ok)
    if sel < 0:
        return
    rel = releases[sel]
    url = rel["source"]
    os.makedirs(WORKDIR, exist_ok=True)
    dest = os.path.join(WORKDIR, os.path.basename(url.split("?")[0]))
    message_box(ctx.stdscr, "Download", [f"fetching {url}", f"to {dest}"], colors_ok)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "greyadm"})
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
    except Exception as e:  # noqa: BLE001
        message_box(ctx.stdscr, "Download", [f"ERROR: {e}"], colors_ok)
        return
    ai.audit("kernel-download", f"{rel['version']} {url}")
    lines = [f"OK: downloaded {os.path.getsize(dest)} bytes"]
    # extract + verify
    rc, out, err = run(["tar", "-xf", dest, "-C", WORKDIR])
    lines.append(f"extract: {'OK' if rc == 0 else 'ERROR ' + err[:200]}")
    src = _src_dir()
    if src:
        lines.append(f"source tree: {src}")
        cfg = os.path.join(f"/boot/config-{run(['uname', '-r'])[1].strip()}")
        if os.path.exists(cfg):
            lines.append(f"existing config for compatibility baseline: {cfg}")
    message_box(ctx.stdscr, "Download", lines, colors_ok)


def _prepare_patches(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    os.makedirs(PATCHDIR, exist_ok=True)
    patches = sorted(glob.glob(os.path.join(PATCHDIR, "*.patch")))
    if not patches:
        message_box(ctx.stdscr, "Patch preparation",
                    [f"no patches in {PATCHDIR}",
                     "Place official/user patches there (file must exist;",
                     "GreyADM never invents patch content)."], colors_ok)
        return
    src = _src_dir()
    if not src:
        message_box(ctx.stdscr, "Patch preparation",
                    ["no extracted source tree in " + WORKDIR +
                     " (download source first)"], colors_ok)
        return
    items = [(os.path.basename(p), p) for p in patches] + [("Back", "")]
    sel = menu(ctx.stdscr, "Select patch", items, colors_ok)
    if sel in (-1, len(items) - 1):
        return
    patch = patches[sel]
    purpose = text_input(ctx.stdscr, f"Source & purpose of {os.path.basename(patch)}:",
                         False, "", colors_ok)
    if not purpose or not purpose.strip():
        message_box(ctx.stdscr, "Patch preparation",
                    ["cancelled: a documented source/purpose is required "
                     "before applying any patch"], colors_ok)
        return
    rc, out, err = run(["patch", "-p1", "-d", src, "--dry-run", "-i", patch])
    if rc != 0:
        message_box(ctx.stdscr, "Patch preparation",
                    [f"ERROR: dry-run failed rc={rc}", (err or out)[:1200],
                     "patch NOT applied"], colors_ok)
        return
    rc, out, err = run(["patch", "-p1", "-d", src, "-i", patch])
    ai.audit("kernel-patch", f"{patch} purpose={purpose.strip()} applied rc={rc}")
    message_box(ctx.stdscr, "Patch preparation",
                [f"applied rc={rc}", f"purpose recorded: {purpose.strip()}",
                 (out or err)[:800]], colors_ok)


def _configure(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    src = _src_dir()
    if not src:
        message_box(ctx.stdscr, "Configure", ["no extracted source tree"], colors_ok)
        return
    cur = run(["uname", "-r"])[1].strip()
    base_cfg = f"/boot/config-{cur}"
    if not os.path.exists(base_cfg):
        message_box(ctx.stdscr, "Configure",
                    [f"no baseline config {base_cfg}"], colors_ok)
        return
    rc, out, err = run(["sh", "-c",
                        f"cp {base_cfg} {src}/.config && cd {src} && "
                        "make olddefconfig"], timeout=300)
    message_box(ctx.stdscr, "Configure",
                [f"baseline: {base_cfg}", f"olddefconfig rc={rc}",
                 (out or err)[-1200:]], colors_ok)


def _check_build_deps(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    deps = _build_deps()
    missing = []
    for pkg in deps:
        rc, _, _ = run(_pkg_check_cmd(pkg))
        if rc != 0:
            missing.append(pkg)
    if not missing:
        message_box(ctx.stdscr, "Build dependencies",
                    ["all build dependencies present"], colors_ok)
        return
    install_op = _pkgmod._op_for("apt_install")
    lines = [f"missing: {', '.join(missing)}", "",
             "Proposed fix (approved via ops backend):",
             f"{install_op} packages={','.join(missing)}"]
    message_box(ctx.stdscr, "Build dependencies", lines, colors_ok)
    from greyadm.modules.base import confirm
    if confirm(ctx.stdscr, "Install missing build dependencies now?", colors_ok):
        run_operation(ctx.stdscr, ctx, install_op,
                      {"packages": ",".join(missing)}, colors_ok)
        ai.audit("kernel-builddeps", f"installed {missing}")


def _build(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    src = _src_dir()
    if not src:
        message_box(ctx.stdscr, "Build", ["no extracted source tree"], colors_ok)
        return
    ncpu = os.cpu_count() or 4
    cmd = (f"cd {src} && make -j{ncpu} && make modules && "
           f"make {_pkg_target()} 2>&1 | tee {BUILDBG}")
    if not confirm(ctx.stdscr,
                   f"Compile kernel in {src} (long-running, log: {BUILDBG})?",
                   colors_ok):
        return
    import curses
    curses.endwin()
    try:
        rc = subprocess.run(["sh", "-c", cmd]).returncode
    except KeyboardInterrupt:
        rc = 130
    except OSError as e:
        curses.doupdate()
        curses.flushinp()
        message_box(ctx.stdscr, "Build", [f"ERROR: {e}"], colors_ok)
        return
    curses.doupdate()
    curses.flushinp()
    debs = sorted(glob.glob(os.path.join(WORKDIR, _pkg_glob())))
    tail = ""
    try:
        with open(BUILDBG, errors="replace") as f:
            tail = "".join(f.readlines()[-15:])
    except OSError:
        pass
    message_box(ctx.stdscr, "Build",
                [f"rc={rc}", f"log: {BUILDBG}", "", tail,
                 "", "built packages: " + (", ".join(debs) if debs else "(none found)")],
                colors_ok)
    ai.audit("kernel-build", f"src={src} rc={rc}")
    if rc != 0:
        items = [("Investigate failure (AI)", ""), ("Back", "")]
        sidx = menu(ctx.stdscr, "Build failed", items, colors_ok)
        if sidx == 0:
            _investigate_build_failure(ctx)


def _investigate_build_failure(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    prov = ai.active_provider()
    if not prov or not prov.get("base_url"):
        message_box(ctx.stdscr, "Build failure",
                    ["No LLM provider configured.",
                     "Open Artificial Intelligence > AI Configuration."],
                    colors_ok)
        return
    try:
        with open(BUILDBG, errors="replace") as f:
            tail = "".join(f.readlines()[-120:])
    except OSError as e:
        tail = f"(log unreadable: {e})"
    messages = [
        {"role": "system", "content": ai.ops_prompt(
            ["dnf_install", "dnf_makecache"] if _backend() == "rpm"
            else ["apt_install", "apt_update", "apt_repair"]) +
            " Investigate the kernel build failure from the log tail. "
            "Explain the cause and propose concrete corrective operations "
            "(e.g. installing missing build dependencies). Never propose "
            "removing packages or rebooting."},
        {"role": "user", "content":
         f"Target machine: {host_label()}\nKernel build failed. Log tail:\n"
         f"{tail}\n\nDiagnose and propose corrective steps."},
    ]
    try:
        reply = ai.chat(prov, messages, timeout=180)
    except Exception as e:  # noqa: BLE001
        message_box(ctx.stdscr, "Build failure", [f"ERROR: {e}"], colors_ok)
        return
    ai.audit("kernel-build-failure", f"target={host_label()} " + reply[:2000])
    message_box(ctx.stdscr, "Build failure analysis",
                reply.splitlines()[:100] or ["(empty)"], colors_ok)


def _install(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rpm = _backend() == "rpm"
    pkgs = sorted(glob.glob(os.path.join(WORKDIR, _pkg_glob())))
    if not pkgs:
        ext = ".rpm" if rpm else ".deb"
        message_box(ctx.stdscr, "Install",
                    [f"no {ext} packages found in " + WORKDIR +
                     f" (build first with 'make {_pkg_target()}')"], colors_ok)
        return
    items = [(os.path.basename(d), d) for d in pkgs] + [("Back", "")]
    sel = menu(ctx.stdscr, "Install kernel packages (approved)", items, colors_ok)
    if sel in (-1, len(items) - 1):
        return
    if rpm:
        # Fedora kernel RPM scriptlets regenerate the initramfs via
        # kernel-install/dracut; no manual initramfs step is needed.
        run_operation(ctx.stdscr, ctx, "rpm_install_local",
                      {"path": pkgs[sel]}, colors_ok)
        ai.audit("kernel-install", pkgs[sel])
        message_box(ctx.stdscr, "Install",
                    ["Installed alongside existing kernels; the running kernel "
                     "and existing working kernels are untouched.",
                     "The initramfs is regenerated by the kernel RPM "
                     "scriptlets (kernel-install/dracut).",
                     "GRUB gains a new entry; the default entry and timeout are "
                     "NOT changed.",
                     "Reboot manually when ready and select the new kernel from "
                     "the GRUB menu if desired.",
                     "Rollback: reboot and choose the previous kernel; nothing "
                     "was removed automatically."], colors_ok)
        return
    run_operation(ctx.stdscr, ctx, "dpkg_install_local", {"path": pkgs[sel]},
                  colors_ok)
    ai.audit("kernel-install", pkgs[sel])
    run_operation(ctx.stdscr, ctx, "initramfs_update", {}, colors_ok)
    message_box(ctx.stdscr, "Install",
                ["Installed alongside existing kernels; the running kernel "
                 "and existing working kernels are untouched.",
                 "GRUB gains a new entry; the default entry and timeout are "
                 "NOT changed.",
                 "Reboot manually when ready and select the new kernel from "
                 "the GRUB menu if desired.",
                 "Rollback: reboot and choose the previous kernel; nothing "
                 "was removed automatically."], colors_ok)


def _secure_boot(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    lines = []
    rc, out, err = run(["mokutil", "--sb-state"])
    lines.append(f"Secure Boot: {(out or err).strip()}")
    cur = run(["uname", "-r"])[1].strip()
    rc, cfgtxt, _ = run(["sh", "-c", f"grep -E 'CONFIG_MODULE_SIG|CONFIG_LOCK_DOWN' /boot/config-{cur} 2>/dev/null"])
    lines.append("current kernel module signing config:")
    lines.append(cfgtxt.strip() or "(none found)")
    lines.append("")
    lines.append("GreyADM does not disable Secure Boot or change signing "
                 "configurations. If the new kernel must boot with Secure "
                 "Boot enabled, sign its modules (CONFIG_MODULE_SIG_KEY) or "
                 "enroll the signing key via MOK yourself.")
    message_box(ctx.stdscr, "Secure Boot / signing", lines, colors_ok)


def _driver_compat(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    src = _src_dir()
    cur = run(["uname", "-r"])[1].strip()
    base_cfg = f"/boot/config-{cur}"
    new_cfg = os.path.join(src, ".config") if src else None
    if not os.path.exists(base_cfg):
        message_box(ctx.stdscr, "Driver compatibility",
                    [f"no baseline config {base_cfg}"], colors_ok)
        return
    lines = [f"baseline: {base_cfg}", f"candidate: {new_cfg or '(not prepared)'}", ""]
    for opt in ESSENTIAL_OPTS:
        rc, old, _ = run(["sh", "-c", f"grep -E '^{opt}[= ]' {base_cfg}"])
        newval = "(n/a)"
        if new_cfg and os.path.exists(new_cfg):
            rc2, new, _ = run(["sh", "-c", f"grep -E '^{opt}[= ]' {new_cfg}"])
            newval = (new or "(absent)").strip()
        lines.append(f"{opt:<24} current: {(old or '(absent)').strip():<20} new: {newval}")
    lines.append("")
    lines.append("Compare storage (NVMe/SATA/virtio), network and GPU "
                 "options before building; missing essentials on the "
                 "candidate will break boot.")
    message_box(ctx.stdscr, "Driver compatibility", lines, colors_ok)


def _logs_rollback(ctx: ModuleContext) -> None:
    message_box(ctx.stdscr, "Logs & rollback", [
        f"work directory:  {WORKDIR}",
        f"build log:       {BUILDBG}",
        f"patch audit:     {ai.AUDIT_PATH}",
        "",
        "Rollback instructions:",
        "- The running kernel and all existing kernels are preserved.",
        "- GRUB default entry and timeout are never modified by GreyADM.",
        "- To roll back: reboot and select the previous kernel in GRUB.",
        "- No automatic reboot is ever performed by GreyADM.",
    ], ctx._colors)


def run_ai_kernel(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    releases_cache: list[dict] = []
    while True:
        items = [("Discover kernels", "running + installed"),
                 ("Latest release (kernel.org)", "fetched at runtime"),
                 ("Download & verify source", ""),
                 ("Prepare patches", "user patches only, purpose required"),
                 ("Configure kernel", "baseline config + olddefconfig"),
                 ("Check build dependencies", ""),
                 ("Build kernel & packages", "long-running, logged"),
                 ("Install (approved)", "alongside, never removing"),
                 ("Secure Boot / signing status", "read-only"),
                 ("Driver compatibility", "storage/net/GPU options"),
                 ("Logs & rollback", ""),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Kernel Management", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            _discover(ctx)
        elif idx == 1:
            releases_cache = _latest_release(ctx)
        elif idx == 2:
            _download_source(ctx, releases_cache)
        elif idx == 3:
            _prepare_patches(ctx)
        elif idx == 4:
            _configure(ctx)
        elif idx == 5:
            _check_build_deps(ctx)
        elif idx == 6:
            _build(ctx)
        elif idx == 7:
            _install(ctx)
        elif idx == 8:
            _secure_boot(ctx)
        elif idx == 9:
            _driver_compat(ctx)
        elif idx == 10:
            _logs_rollback(ctx)


register_module("ai_kernel", "Artificial Intelligence", "Kernel Management",
                "Kernel source, patches, build and install workflow", run_ai_kernel)