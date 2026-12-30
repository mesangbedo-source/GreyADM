"""Software management module: package browser (APT/dpkg or rpm/dnf),
installs, removals, holds, repository management, and Flatpak."""
from __future__ import annotations

import json
import os
import re

from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, confirm, fmt_bytes, have, list_view, menu, message_box,
    run, run_operation, search_menu, text_input,
)


def _apt_cache(ctx: ModuleContext):
    """Try python-apt first; fall back to apt-cache command line."""
    try:
        import apt
        cache = apt.Cache()
        return cache
    except ImportError:
        return None


def _pkg_backend() -> str:
    """Package backend of this host: 'apt' (python-apt or dpkg-query),
    'rpm' (rpm/dnf), or 'none'.  Selection mirrors the dpkg-query
    fallback pattern: by available tooling, never by hardcoded distro."""
    try:
        import apt  # noqa: F401
        return "apt"
    except ImportError:
        pass
    if have("dpkg-query"):
        return "apt"
    if have("rpm"):
        return "rpm"
    return "none"


# apt/system op -> rpm-equivalent routing for rpm hosts (F45-D02
# follow-up + F45-D04): every op the modules offer has a backend
# equivalent, selected by tooling.
_OP_ROUTE = {
    "apt_install": "dnf_install",
    "apt_remove": "dnf_remove",
    "apt_purge": "dnf_purge",
    "apt_hold": "dnf_hold",
    "apt_unhold": "dnf_unhold",
    "apt_update": "dnf_makecache",
    "apt_upgrade": "dnf_upgrade",
    "apt_clean": "dnf_clean",
    "apt_autoremove": "dnf_autoremove",
    "apt_proxy_set": "dnf_proxy_set",
    "apt_proxy_remove": "dnf_proxy_remove",
    "initramfs_update": "initramfs_update_dracut",
}


def _op_for(apt_op: str) -> str:
    """The op to run for an apt operation on this host's backend."""
    if _pkg_backend() == "rpm":
        return _OP_ROUTE.get(apt_op, apt_op)
    return apt_op


def _section(pkg) -> str:
    """Package section. Current python-apt exposes it on the candidate
    version, not on Package itself; candidate may be None."""
    try:
        cand = pkg.candidate
        return (getattr(cand, "section", "") or "") if cand is not None else ""
    except Exception:
        return ""


def _candidate(pkg):
    """Candidate version object, or None when the package has no candidate."""
    try:
        return pkg.candidate
    except Exception:
        return None


def _rpm_packages(ctx: ModuleContext, mode: str):
    """Package listing on rpm hosts (F45-D02): rpm -qa for the installed
    set, dnf repoquery for the available set.  Same control-character
    framing as the dpkg-query path (argv cannot carry NUL; 0x01/0x02)."""
    cols = [("name", 24), ("version", 16), ("status", 12), ("section", 20)]
    rows = []
    if mode in ("installed", "all"):
        fmt = "%{NAME}\x01%{VERSION}-%{RELEASE}\x01%{GROUP}\x02"
        rc, out, err = run(["rpm", "-qa", "--qf", fmt])
        if rc != 0:
            return [], [], "rpm -qa failed: " + err
        for rec in out.split("\x02"):
            fields = rec.split("\x01")
            if len(fields) < 2 or not fields[0]:
                continue
            section = fields[2] if len(fields) > 2 else ""
            # Fedora leaves GROUP "Unspecified" for nearly everything.
            rows.append([fields[0], fields[1], "installed",
                         "" if section == "Unspecified" else section])
    if mode in ("available", "all"):
        if not have("dnf"):
            return [], [], ("dnf not available: cannot list available "
                            "packages on this rpm host")
        qfmt = "%{name}\x01%{version}-%{release}\x02"
        rc, out, err = run(["dnf", "repoquery", "--available", "-q",
                            "--qf", qfmt], timeout=120)
        if rc != 0:
            return [], [], "dnf repoquery failed: " + err
        for rec in out.split("\x02"):
            fields = rec.split("\x01")
            if len(fields) < 2 or not fields[0]:
                continue
            rows.append([fields[0], fields[1], "available", ""])
    return cols, rows, ""


def _packages(ctx: ModuleContext, mode: str = "installed"):
    """Return (cols, rows, err) for package list. mode: installed|available|all.
    Backend selected by available tooling, mirroring the dpkg-query
    fallback: python-apt, then dpkg-query, then rpm/dnf (F45-D02)."""
    cache = _apt_cache(ctx)
    if cache is not None:
        cols = [("name", 24), ("version", 16), ("status", 12), ("section", 20)]
        rows = []
        for pkg in cache:
            cand = _candidate(pkg)
            if cand is None:
                # No candidate version: not installable, skip in every mode.
                continue
            if mode == "installed" and not pkg.is_installed:
                continue
            if mode == "available" and pkg.is_installed:
                continue
            rows.append([pkg.name, str(cand.version),
                         "installed" if pkg.is_installed else "available",
                         _section(pkg)])
        return cols, rows, ""
    if have("dpkg-query"):
        # fallback: dpkg-query (always present when dpkg is).  Real control
        # characters are passed through argv, never via a shell.  The record
        # separator must be non-null: subprocess argv cannot carry a NUL byte
        # (ValueError: embedded null byte), so use 0x02 (STX) not 0x00.
        fmt = "${Package}\x01${Version}\x01${Status}\x02"
        rc, out, err = run(["dpkg-query", "-W", "-f=" + fmt])
        if rc != 0:
            return [], [], "dpkg-query failed: " + err
        cols = [("name", 24), ("version", 16), ("status", 12), ("section", 20)]
        rows = []
        for rec in out.split("\x02"):
            fields = rec.split("\x01")
            if len(fields) < 3:
                continue
            installed = fields[2].startswith("install ok installed")
            if mode == "installed" and not installed:
                continue
            if mode == "available" and installed:
                continue
            rows.append([fields[0], fields[1],
                         "installed" if installed else fields[2].strip(), ""])
        return cols, rows, ""
    if have("rpm"):
        return _rpm_packages(ctx, mode)
    return [], [], "no package backend on this host (apt/dpkg/rpm not found)"


def _pkg_detail(ctx: ModuleContext, name: str) -> None:
    cache = _apt_cache(ctx)
    if cache is not None:
        try:
            pkg = cache[name]
            lines = [f"Package: {pkg.name}", f"Version: {pkg.candidate.version}",
                     f"Installed: {pkg.is_installed}", f"Section: {_section(pkg)}",
                     f"Maintainer: {pkg.candidate.maintainer or ''}",
                     f"Description:", str(pkg.candidate.summary or ""),
                     "", str(pkg.candidate.description or "")]
            message_box(ctx.stdscr, f"Package {name}", lines, ctx._colors)
        except Exception as e:
            message_box(ctx.stdscr, "Package detail", [f"error: {e}"], ctx._colors)
    elif have("apt-cache"):
        rc, out, err = run(["apt-cache", "show", name])
        message_box(ctx.stdscr, f"Package {name}", out.splitlines() or [err], ctx._colors)
    else:
        # rpm host: installed metadata from the rpmdb, else dnf repo
        # metadata for packages that are not installed (F45-D02).
        rc, out, err = run(["rpm", "-qi", name])
        if rc == 0:
            lines = out.splitlines()
        else:
            lines = []
            if have("dnf"):
                rc, out, err = run(["dnf", "info", name], timeout=60)
                if rc == 0:
                    lines = out.splitlines()
        if not lines:
            lines = [f"no package information for {name}", (err or "").strip()]
        message_box(ctx.stdscr, f"Package {name}", lines, ctx._colors)


def _repo_list(ctx: ModuleContext) -> list[dict]:
    """List repository definitions: APT sources (apt hosts) or DNF .repo
    files (rpm hosts, /etc/yum.repos.d)."""
    import os
    repos = []
    if _pkg_backend() == "rpm":
        d = "/etc/yum.repos.d"
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".repo"):
                    repos.append({"name": f, "path": os.path.join(d, f)})
        return repos
    for d in ("/etc/apt/sources.list.d",):
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f.endswith(".list") or f.endswith(".sources"):
                repos.append({"name": f, "path": os.path.join(d, f)})
    if os.path.exists("/etc/apt/sources.list"):
        repos.append({"name": "sources.list", "path": "/etc/apt/sources.list"})
    return repos


# ------------------------------------------------- package profile (MX uip idea)

PROFILE_CHUNK = 100  # ops validation limit is 200 packages per operation


def export_profile_lines(names: list[str], host: str = "") -> str:
    import time
    header = [f"# GreyADM package profile",
              f"# host: {host or '(local)'}",
              f"# date: {time.strftime('%Y-%m-%d %H:%M:%S')}",
              "# format: one package name per line; '#' comments ignored"]
    return "\n".join(header + sorted(names)) + "\n"


def parse_profile(text: str) -> list[str]:
    names = []
    for ln in text.splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            names.append(ln)
    return names


def chunk_packages(names: list[str], size: int = PROFILE_CHUNK) -> list[list[str]]:
    return [names[i:i + size] for i in range(0, len(names), size)]


def codec_packages(distro_id: str, id_like: str = "") -> list[str]:
    """Codec package set; Mint/Ubuntu, Debian and Fedora differ (portability)."""
    base = ["gstreamer1.0-plugins-base", "gstreamer1.0-plugins-good",
            "gstreamer1.0-plugins-bad", "gstreamer1.0-plugins-ugly",
            "ffmpeg", "libavcodec-extra"]
    did = f"{distro_id} {id_like}".lower()
    if "mint" in did or "ubuntu" in did:
        return ["ubuntu-restricted-extras"] + base
    if "fedora" in did or "rhel" in did:
        # Fedora ships the free variants only; encumbered codecs (ffmpeg,
        # ugly plugins) live in RPM Fusion, which is not enabled by default.
        return ["gstreamer1-plugins-base", "gstreamer1-plugins-good",
                "gstreamer1-plugins-bad-free", "gstreamer1-plugins-ugly-free",
                "ffmpeg-free"]
    return base


def _profile_flow(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rpm = _pkg_backend() == "rpm"
    # apt-mark showmanual <-> dnf repoquery --userinstalled (same shape:
    # one user-installed package name per line).
    export_argv = (["dnf", "repoquery", "--userinstalled", "-q", "--qf", "%{name}\n"]
                   if rpm else ["apt-mark", "showmanual"])
    export_tool = "dnf repoquery --userinstalled" if rpm else "apt-mark showmanual"
    install_op = _op_for("apt_install")
    items = [("Export profile", f"{export_tool} -> file"),
             ("Import & reinstall (OK)", f"approved {install_op} chunks"),
             ("Import & reinstall (AI OK)", "iterative AI execution"),
             ("Back", "")]
    idx = menu(ctx.stdscr, "Package profile", items, colors_ok)
    if idx in (-1, 3):
        return
    if idx == 0:
        rc, out, err = run(export_argv, timeout=120 if rpm else 20)
        if rc != 0:
            message_box(ctx.stdscr, "Export profile",
                        [f"{export_tool} failed: {err or out}"], colors_ok)
            return
        names = [n for n in out.split() if n]
        from greyadm.modules.base import host_label
        default = f"~/greyadm-package-profile.txt"
        path = text_input(ctx.stdscr, "Export to:", False, default, colors_ok)
        if not path:
            return
        path = os.path.expanduser(path.strip())
        try:
            with open(path, "w") as f:
                f.write(export_profile_lines(names, host_label()))
            message_box(ctx.stdscr, "Export profile",
                        [f"OK: {len(names)} packages written to {path}"],
                        colors_ok)
        except OSError as e:
            message_box(ctx.stdscr, "Export profile", [f"ERROR: {e}"], colors_ok)
    else:
        path = text_input(ctx.stdscr, "Profile file to import:", False, "",
                          colors_ok)
        if not path:
            return
        path = os.path.expanduser(path.strip())
        try:
            names = parse_profile(open(path, errors="replace").read())
        except OSError as e:
            message_box(ctx.stdscr, "Import profile", [f"ERROR: {e}"], colors_ok)
            return
        if not names:
            message_box(ctx.stdscr, "Import profile", ["profile is empty"],
                        colors_ok)
            return
        chunks = chunk_packages(names)
        if idx == 1:
            for i, chunk in enumerate(chunks):
                if not confirm(ctx.stdscr,
                               f"Install chunk {i + 1}/{len(chunks)} "
                               f"({len(chunk)} packages)?", colors_ok):
                    break
                run_operation(ctx.stdscr, ctx, install_op,
                              {"packages": ",".join(chunk)}, colors_ok)
        else:
            from greyadm.core import ai
            context = "\n".join(names[:500])
            ai.run_ai_ok(ctx.stdscr, ctx,
                         f"Reinstall the packages listed in this profile via "
                         f"{install_op} operations (chunk <= 100 packages).",
                         lambda: context, [install_op],
                         target_label=host_label())


def _codecs(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    rc, osr, _ = run(["sh", "-c", "cat /etc/os-release 2>/dev/null"])
    distro_id, id_like = "", ""
    for ln in (osr or "").splitlines():
        if ln.startswith("ID="):
            distro_id = ln.split("=", 1)[1].strip('"')
        elif ln.startswith("ID_LIKE="):
            id_like = ln.split("=", 1)[1].strip('"')
    pkgs = codec_packages(distro_id, id_like)
    lines = [f"distribution: {distro_id or '?' } (like: {id_like or '-'})",
             "proposed packages:", ", ".join(pkgs)]
    did = f"{distro_id} {id_like}".lower()
    if "fedora" in did or "rhel" in did:
        lines += ["", "note: Fedora ships the free codec variants only;",
                  "encumbered codecs (ffmpeg, ugly plugins) require RPM Fusion."]
    lines += ["", "Installation happens on the local GreyADM host via "
              "the approved ops backend."]
    message_box(ctx.stdscr, "Multimedia codecs", lines, colors_ok)
    if confirm(ctx.stdscr, "Install codec packages now?", colors_ok):
        run_operation(ctx.stdscr, ctx, _op_for("apt_install"),
                      {"packages": ",".join(pkgs)}, colors_ok)


def run_software(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    rpm = _pkg_backend() == "rpm"
    while True:
        items = [("Installed packages", "Browse installed software"),
                 ("Available packages", "Browse available packages"),
                 ("Package search", "Search by name/description"),
                 ("Package holds", "Show/set package holds"),
                 ("Repositories", "Manage DNF repositories" if rpm
                  else "Manage APT sources"),
                 ("Update package lists", "dnf makecache" if rpm
                  else "apt-get update"),
                 ("Upgrade packages", "dnf upgrade" if rpm
                  else "apt-get upgrade"),
                 ("Clean cache", "dnf clean" if rpm
                  else "apt-get clean/autoclean"),
                 ("Flatpak", "Flatpak application management"),
                 ("Package profile", "Export/import user-installed list"),
                 ("Multimedia codecs", "Install codec packages (approved)"),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "Software Management", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 9:
            _profile_flow(ctx)
            continue
        if idx == 10:
            _codecs(ctx)
            continue
        if idx in (0, 1, 2):
            mode = ["installed", "available", "all"][idx]
            cols, rows, err = _packages(ctx, mode)
            if err:
                message_box(ctx.stdscr, "Software", [err], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, f"Packages ({mode})",
                              [(r[0], r[1]) for r in rows], colors_ok)
            if sel >= 0:
                _pkg_detail(ctx, rows[sel][0])
                action = menu(ctx.stdscr, "Action",
                              [("Remove", ""), ("Purge", "irreversible"), ("Hold", ""),
                               ("Unhold", ""), ("Back", "")], colors_ok)
                if action == 0:
                    run_operation(ctx.stdscr, ctx, _op_for("apt_remove"),
                                  {"packages": [rows[sel][0]]}, colors_ok)
                elif action == 1:
                    run_operation(ctx.stdscr, ctx, _op_for("apt_purge"),
                                  {"packages": [rows[sel][0]]}, colors_ok)
                elif action == 2:
                    run_operation(ctx.stdscr, ctx, _op_for("apt_hold"),
                                  {"packages": [rows[sel][0]]}, colors_ok)
                elif action == 3:
                    run_operation(ctx.stdscr, ctx, _op_for("apt_unhold"),
                                  {"packages": [rows[sel][0]]}, colors_ok)
        elif idx == 3:
            if rpm:
                rc, out, err = run(["dnf", "versionlock", "list"], timeout=60)
                # dnf prints nothing when there are no locks; say so
                # explicitly instead of an empty box.
                lines = out.splitlines() or ["no version locks (holds) defined"]
            else:
                rc, out, err = run(["apt-mark", "showholds"])
                lines = out.splitlines() or [err]
            message_box(ctx.stdscr, "Package holds", lines, colors_ok)
        elif idx == 4:
            repos = _repo_list(ctx)
            items = [(r["name"], r["path"]) for r in repos] + [("Back", "")]
            sel = menu(ctx.stdscr, "Repositories", items, colors_ok)
            if 0 <= sel < len(repos):
                rc, out, err = run(["cat", repos[sel]["path"]])
                message_box(ctx.stdscr, repos[sel]["name"], out.splitlines() or [err], colors_ok)
        elif idx == 5:
            run_operation(ctx.stdscr, ctx, _op_for("apt_update"), {}, colors_ok)
        elif idx == 6:
            run_operation(ctx.stdscr, ctx, _op_for("apt_upgrade"), {}, colors_ok)
        elif idx == 7:
            action = menu(ctx.stdscr, "Cache action", [("clean", ""), ("autoclean", "")], colors_ok)
            if action >= 0:
                run_operation(ctx.stdscr, ctx, _op_for("apt_clean"),
                              {"action": ["clean", "autoclean"][action]}, colors_ok)
        elif idx == 8:
            _flatpak_menu(ctx)


def _flatpak_menu(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    while True:
        items = [("Installed apps", ""), ("Update all", ""), ("Back", "")]
        idx = menu(ctx.stdscr, "Flatpak", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            rc, out, err = run(["flatpak", "list", "--app", "--columns=name,application,branch"])
            if rc != 0:
                message_box(ctx.stdscr, "Flatpak", [err], colors_ok)
                continue
            lines = out.splitlines()
            message_box(ctx.stdscr, "Installed Flatpaks", lines, colors_ok)
        elif idx == 1:
            run_operation(ctx.stdscr, ctx, "flatpak_update", {}, colors_ok)


register_module("software", "Software", "Software Management",
                "APT/rpm packages, repositories, holds, Flatpak", run_software)
