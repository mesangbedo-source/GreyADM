"""Software management operations: APT, dnf/rpm, package holds, repositories,
PPA, signing keys, local package files and Flatpak."""
from __future__ import annotations

import os
import re

from greyadm.core.ops import Cmd, FileEdit, Prepared, register
from greyadm.core.util import (
    ValidationError, safe_read, v_choice, v_name, v_no_shell_meta, v_opt,
    v_package, v_package_list, v_req,
)

APT_ENV = {"DEBIAN_FRONTEND": "noninteractive", "LC_ALL": "C"}
DNF_ENV = {"LC_ALL": "C"}
REPO_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
PPA_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]*(?:/[a-z0-9][a-z0-9+.-]*)?$")
FLATPAK_ID_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*(\.[A-Za-z0-9_.-]+)+$")
URL_RE = re.compile(r"^https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+$")


def v_repo_name(value: str) -> str:
    if not value or not REPO_NAME_RE.match(value) or value in (".", ".."):
        raise ValidationError(f"invalid repository file name: {value!r}")
    return value


def v_url(value: str) -> str:
    value = v_opt({"u": value}, "u", maxlen=512)
    if not URL_RE.match(value) or " " in value:
        raise ValidationError(f"invalid URL: {value!r}")
    return value


def _validate_sources_content(content: str, kind: str) -> str:
    if not content or len(content) > 32768:
        raise ValidationError("repository content is empty or too large")
    for line in content.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if kind == "deb822":
            if not re.match(r"^[A-Za-z][A-Za-z0-9-]*:\s*[^\n\x00`$;]*$", s):
                raise ValidationError(f"invalid DEB822 line: {s[:80]}")
        else:
            if not re.match(r"^(deb|deb-src)\s+[A-Za-z0-9./:?=&%_+~\[\]-]+", s):
                raise ValidationError(f"invalid sources.list line: {s[:80]}")
    return content


@register("sources_write")
def op_sources_write(a):
    kind = v_choice(v_req(a, "kind"), ("deb822", "list"), "sources format")
    name = v_repo_name(v_req(a, "name"))
    content = _validate_sources_content(str(a.get("content", "")), kind)
    ext = ".sources" if kind == "deb822" else ".list"
    path = f"/etc/apt/sources.list.d/{name}{ext}"
    if not content.endswith("\n"):
        content += "\n"
    edit = FileEdit(path=path, content=content, mode=0o644,
                    description=f"write repository definition {name}")
    return Prepared("sources_write", a, f"Write repository {name}{ext}", [edit],
                    rollback_hint=f"Remove or restore {path} from backup.")


@register("sources_remove", irreversible=True)
def op_sources_remove(a):
    name = v_repo_name(v_req(a, "name"))
    kind = v_opt(a, "kind")
    candidates = []
    if kind == "deb822":
        candidates.append(f"/etc/apt/sources.list.d/{name}.sources")
    elif kind == "list":
        candidates.append(f"/etc/apt/sources.list.d/{name}.list")
    else:
        candidates = [f"/etc/apt/sources.list.d/{name}.sources",
                      f"/etc/apt/sources.list.d/{name}.list"]
    existing = [p for p in candidates if os.path.exists(p)]
    if not existing:
        raise ValidationError(f"repository file not found for {name}")
    prep = Prepared("sources_remove", a, f"Remove repository definition {name}",
                    [], irreversible=True, rollback_hint="Restore from /var/backups/greyadm.")
    # back up by copying content via FileEdit would leave empty file; use remove with backup
    prep.remove_paths = existing
    return prep


@register("ppa_add")
def op_ppa_add(a):
    ppa = v_req(a, "ppa")
    ppa = ppa[4:] if ppa.startswith("ppa:") else ppa
    if not PPA_RE.match(ppa):
        raise ValidationError(f"invalid PPA specification: {ppa!r}")
    return Prepared("ppa_add", a, f"Add PPA ppa:{ppa}",
                    [Cmd(["add-apt-repository", "-y", f"ppa:{ppa}"], env=APT_ENV)],
                    rollback_hint=f"add-apt-repository -y --remove ppa:{ppa}")


@register("ppa_remove", irreversible=True)
def op_ppa_remove(a):
    ppa = v_req(a, "ppa")
    ppa = ppa[4:] if ppa.startswith("ppa:") else ppa
    if not PPA_RE.match(ppa):
        raise ValidationError(f"invalid PPA specification: {ppa!r}")
    return Prepared("ppa_remove", a, f"Remove PPA ppa:{ppa}",
                    [Cmd(["add-apt-repository", "-y", "--remove", f"ppa:{ppa}"], env=APT_ENV)],
                    irreversible=True)


@register("apt_key_add")
def op_apt_key_add(a):
    name = v_repo_name(v_req(a, "name"))
    url = v_url(v_req(a, "url"))
    keyring = f"/usr/share/keyrings/{name}.gpg"
    tmp = f"/run/greyadm-keys/key-{name}.asc"
    prep = Prepared("apt_key_add", a, f"Download and install repository key {name}",
                    [Cmd(["curl", "-fsSL", "-o", tmp, url], env=APT_ENV),
                     Cmd(["gpg", "--batch", "--yes", "--dearmor", "-o", keyring, tmp]),
                     Cmd(["chmod", "0644", keyring])])
    prep.mkdirs.append("/run/greyadm-keys")
    prep.remove_paths.append(tmp)
    return prep


@register("apt_key_remove", irreversible=True)
def op_apt_key_remove(a):
    name = v_repo_name(v_req(a, "name"))
    path = f"/usr/share/keyrings/{name}.gpg"
    if not os.path.exists(path):
        raise ValidationError(f"keyring not found: {path}")
    prep = Prepared("apt_key_remove", a, f"Remove repository key {name}", [],
                    irreversible=True, rollback_hint="Re-add the key from its source.")
    prep.remove_paths.append(path)
    return prep


@register("apt_update")
def op_apt_update(a):
    return Prepared("apt_update", a, "Refresh APT package indexes",
                    [Cmd(["apt-get", "update"], env=APT_ENV)])


@register("apt_install")
def op_apt_install(a):
    pkgs = v_package_list(a.get("packages"))
    args = ["apt-get", "install", "-y"]
    if a.get("no_recommends", True):
        args.append("--no-install-recommends")
    if a.get("allow_downgrade"):
        args.append("--allow-downgrades")
    args += pkgs
    return Prepared("apt_install", a, f"Install packages: {', '.join(pkgs)}",
                    [Cmd(args, env=APT_ENV)], rollback_hint=f"apt-get remove {', '.join(pkgs)}")


@register("apt_remove")
def op_apt_remove(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("apt_remove", a, f"Remove packages: {', '.join(pkgs)}",
                    [Cmd(["apt-get", "remove", "-y"] + pkgs, env=APT_ENV)],
                    rollback_hint=f"apt-get install {', '.join(pkgs)}")


@register("apt_purge", irreversible=True)
def op_apt_purge(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("apt_purge", a, f"Purge packages and their configuration: {', '.join(pkgs)}",
                    [Cmd(["apt-get", "purge", "-y"] + pkgs, env=APT_ENV)],
                    irreversible=True, rollback_hint="Package configuration is deleted.")


@register("apt_upgrade")
def op_apt_upgrade(a):
    pkgs = a.get("packages")
    args = ["apt-get", "upgrade", "-y"]
    if pkgs:
        pkgs = v_package_list(pkgs)
        args += pkgs
        desc = f"Upgrade packages: {', '.join(pkgs)}"
    else:
        desc = "Upgrade all installed packages"
    if a.get("with_new"):
        args.insert(2, "--with-new-pkgs")
    return Prepared("apt_upgrade", a, desc, [Cmd(args, env=APT_ENV)])


@register("apt_autoremove")
def op_apt_autoremove(a):
    return Prepared("apt_autoremove", a, "Remove automatically installed unused packages",
                    [Cmd(["apt-get", "autoremove", "-y"], env=APT_ENV)])


@register("apt_clean")
def op_apt_clean(a):
    action = v_choice(v_opt(a, "action", "clean"), ("clean", "autoclean"), "cache action")
    return Prepared("apt_clean", a, f"APT cache {action}",
                    [Cmd(["apt-get", action], env=APT_ENV)])


@register("apt_hold")
def op_apt_hold(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("apt_hold", a, f"Hold packages at current version: {', '.join(pkgs)}",
                    [Cmd(["apt-mark", "hold"] + pkgs, env=APT_ENV)])


@register("apt_unhold")
def op_apt_unhold(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("apt_unhold", a, f"Release package holds: {', '.join(pkgs)}",
                    [Cmd(["apt-mark", "unhold"] + pkgs, env=APT_ENV)])


@register("apt_mark_auto")
def op_apt_mark_auto(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("apt_mark_auto", a, f"Mark packages automatic: {', '.join(pkgs)}",
                    [Cmd(["apt-mark", "auto"] + pkgs, env=APT_ENV)])


@register("apt_mark_manual")
def op_apt_mark_manual(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("apt_mark_manual", a, f"Mark packages manual: {', '.join(pkgs)}",
                    [Cmd(["apt-mark", "manual"] + pkgs, env=APT_ENV)])


# ---------------------------------------------------------------- dnf/rpm backend
# Fedora-compatibility ops (F45-D02 follow-up).  Same framing conventions as
# the apt ops: validated argv lists, no shell, LC_ALL=C for stable output.
# Concept mapping: install/remove/upgrade/autoremove/clean/makecache are 1:1;
# apt-mark hold/unhold -> dnf versionlock add/delete; apt-mark manual/auto ->
# dnf mark user/dependency.

@register("dnf_install")
def op_dnf_install(a):
    pkgs = v_package_list(a.get("packages"))
    args = ["dnf", "install", "-y"]
    if a.get("allow_downgrade"):
        args.append("--allow-downgrade")
    args += pkgs
    return Prepared("dnf_install", a, f"Install packages: {', '.join(pkgs)}",
                    [Cmd(args, env=DNF_ENV)],
                    rollback_hint=f"dnf remove {', '.join(pkgs)}")


@register("dnf_remove")
def op_dnf_remove(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("dnf_remove", a, f"Remove packages: {', '.join(pkgs)}",
                    [Cmd(["dnf", "remove", "-y"] + pkgs, env=DNF_ENV)],
                    rollback_hint=f"dnf install {', '.join(pkgs)}")


@register("dnf_purge", irreversible=True)
def op_dnf_purge(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared(
        "dnf_purge", a,
        f"Remove packages and their configuration: {', '.join(pkgs)}",
        [Cmd(["dnf", "remove", "-y"] + pkgs, env=DNF_ENV)],
        irreversible=True,
        rollback_hint="Package configuration is deleted.",
        warnings=["rpm has no apt-style purge: modified configuration files "
                  "are kept as .rpmsave by rpm after removal"])


@register("dnf_upgrade")
def op_dnf_upgrade(a):
    pkgs = a.get("packages")
    args = ["dnf", "upgrade", "-y"]
    if pkgs:
        pkgs = v_package_list(pkgs)
        args += pkgs
        desc = f"Upgrade packages: {', '.join(pkgs)}"
    else:
        desc = "Upgrade all installed packages"
    # apt's --with-new-pkgs has no dnf counterpart: dnf upgrade installs
    # new dependency packages by default.
    return Prepared("dnf_upgrade", a, desc, [Cmd(args, env=DNF_ENV)])


@register("dnf_autoremove")
def op_dnf_autoremove(a):
    return Prepared("dnf_autoremove", a,
                    "Remove automatically installed unused packages",
                    [Cmd(["dnf", "autoremove", "-y"], env=DNF_ENV)])


@register("dnf_clean")
def op_dnf_clean(a):
    action = v_choice(v_opt(a, "action", "clean"), ("clean", "autoclean"),
                      "cache action")
    # apt clean wipes the whole package cache -> dnf clean all; autoclean
    # is the lighter sweep of cached downloads -> dnf clean packages.
    cache_types = "all" if action == "clean" else "packages"
    return Prepared("dnf_clean", a, f"DNF cache {action}",
                    [Cmd(["dnf", "clean", cache_types], env=DNF_ENV)])


@register("dnf_hold")
def op_dnf_hold(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("dnf_hold", a, f"Hold packages at current version: {', '.join(pkgs)}",
                    [Cmd(["dnf", "versionlock", "add"] + pkgs, env=DNF_ENV)])


@register("dnf_unhold")
def op_dnf_unhold(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("dnf_unhold", a, f"Release package holds: {', '.join(pkgs)}",
                    [Cmd(["dnf", "versionlock", "delete"] + pkgs, env=DNF_ENV)])


@register("dnf_makecache")
def op_dnf_makecache(a):
    return Prepared("dnf_makecache", a, "Refresh DNF repository metadata",
                    [Cmd(["dnf", "makecache"], env=DNF_ENV)])


@register("dnf_mark_manual")
def op_dnf_mark_manual(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("dnf_mark_manual", a,
                    f"Mark packages user-installed: {', '.join(pkgs)}",
                    [Cmd(["dnf", "mark", "user"] + pkgs, env=DNF_ENV)])


@register("dnf_mark_auto")
def op_dnf_mark_auto(a):
    pkgs = v_package_list(a.get("packages"))
    return Prepared("dnf_mark_auto", a,
                    f"Mark packages as dependencies: {', '.join(pkgs)}",
                    [Cmd(["dnf", "mark", "dependency"] + pkgs, env=DNF_ENV)])


@register("dpkg_install_local")
def op_dpkg_install_local(a):
    path = v_req(a, "path")
    if not path.startswith("/") or ".." in path.split("/") or not path.endswith(".deb"):
        raise ValidationError(f"local package must be an absolute .deb path: {path!r}")
    if not os.path.isfile(path):
        raise ValidationError(f"package file not found: {path}")
    return Prepared("dpkg_install_local", a, f"Install local package {path}",
                    [Cmd(["apt-get", "install", "-y", path], env=APT_ENV)])


@register("dpkg_configure")
def op_dpkg_configure(a):
    return Prepared("dpkg_configure", a, "Configure pending packages",
                    [Cmd(["dpkg", "--configure", "-a"], env=APT_ENV)])


@register("rpm_install_local")
def op_rpm_install_local(a):
    path = v_req(a, "path")
    if not path.startswith("/") or ".." in path.split("/") or not path.endswith(".rpm"):
        raise ValidationError(f"local package must be an absolute .rpm path: {path!r}")
    if not os.path.isfile(path):
        raise ValidationError(f"package file not found: {path}")
    return Prepared("rpm_install_local", a, f"Install local package {path}",
                    [Cmd(["dnf", "install", "-y", path], env=DNF_ENV)])


@register("apt_repair")
def op_apt_repair(a):
    return Prepared("apt_repair", a, "Repair broken dependencies",
                    [Cmd(["apt-get", "install", "-f", "-y"], env=APT_ENV)])


@register("flatpak_install")
def op_flatpak_install(a):
    app = v_req(a, "app")
    if not FLATPAK_ID_RE.match(app):
        raise ValidationError(f"invalid Flatpak application id: {app!r}")
    remote = v_opt(a, "remote", "flathub")
    v_name(remote, "remote")
    args = ["flatpak", "install", "-y", "--noninteractive", remote, app]
    return Prepared("flatpak_install", a, f"Install Flatpak {app} from {remote}",
                    [Cmd(args, env=APT_ENV)], rollback_hint=f"flatpak uninstall -y {app}")


@register("flatpak_uninstall")
def op_flatpak_uninstall(a):
    app = v_req(a, "app")
    if not FLATPAK_ID_RE.match(app):
        raise ValidationError(f"invalid Flatpak application id: {app!r}")
    args = ["flatpak", "uninstall", "-y", "--noninteractive", app]
    return Prepared("flatpak_uninstall", a, f"Uninstall Flatpak {app}", [Cmd(args, env=APT_ENV)])


@register("flatpak_update")
def op_flatpak_update(a):
    app = v_opt(a, "app")
    if app and not FLATPAK_ID_RE.match(app):
        raise ValidationError(f"invalid Flatpak application id: {app!r}")
    args = ["flatpak", "update", "-y", "--noninteractive"] + ([app] if app else [])
    return Prepared("flatpak_update", a, f"Update Flatpak {app or '(all)'}",
                    [Cmd(args, env=APT_ENV)])


@register("flatpak_remote_add")
def op_flatpak_remote_add(a):
    name = v_name(v_req(a, "name"), "remote name")
    url = v_url(v_req(a, "url"))
    return Prepared("flatpak_remote_add", a, f"Add Flatpak remote {name} ({url})",
                    [Cmd(["flatpak", "remote-add", "--if-not-exists", name, url], env=APT_ENV)])


@register("flatpak_remote_remove", irreversible=True)
def op_flatpak_remote_remove(a):
    name = v_name(v_req(a, "name"), "remote name")
    return Prepared("flatpak_remote_remove", a, f"Remove Flatpak remote {name}",
                    [Cmd(["flatpak", "remote-delete", "-y", name], env=APT_ENV)],
                    irreversible=True)


@register("flatpak_repair")
def op_flatpak_repair(a):
    return Prepared("flatpak_repair", a, "Repair Flatpak installation",
                    [Cmd(["flatpak", "repair", "-y"], env=APT_ENV)])
