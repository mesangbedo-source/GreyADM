"""User, group, privilege, ACL, firewall, AppArmor, Secure Boot and
certificate operations."""
from __future__ import annotations

import os
import re

from greyadm.core.ops import Cmd, FileEdit, Prepared, register
from greyadm.core.util import (
    ValidationError, safe_read, v_choice, v_device, v_iface, v_int, v_opt,
    v_req, v_user,
)

SAFE_SHELLS = ("/bin/bash", "/bin/sh", "/bin/dash", "/bin/zsh", "/usr/bin/zsh",
               "/bin/fish", "/usr/bin/fish", "/usr/sbin/nologin", "/bin/false",
               "/usr/bin/bash")
GROUP_LIST_RE = re.compile(r"^[a-z_][a-z0-9_-]*$")
TEXT_NO_CTRL = re.compile(r"^[^:\n\r\x00]{0,128}$")


def v_shell(shell: str) -> str:
    if shell not in SAFE_SHELLS and shell not in safe_read("/etc/shells").split():
        raise ValidationError(f"shell is not listed in /etc/shells: {shell!r}")
    return shell


def v_groups(groups) -> list[str]:
    if not groups:
        return []
    if isinstance(groups, str):
        groups = [g for g in re.split(r"[,\s]+", groups) if g]
    if not isinstance(groups, list):
        raise ValidationError("groups must be a list")
    out = []
    for g in groups:
        if not GROUP_LIST_RE.match(str(g)):
            raise ValidationError(f"invalid group name: {g!r}")
        out.append(str(g))
    return out


def v_abs_existing_or_parent(path: str, what: str = "path") -> str:
    if not path.startswith("/") or ".." in path.split("/") or any(
            c in path for c in "\n\r\x00;`$|&"):
        raise ValidationError(f"invalid {what}: {path!r}")
    return path


@register("user_add")
def op_user_add(a):
    user = v_user(v_req(a, "username"))
    shell = v_shell(v_opt(a, "shell", "/bin/bash"))
    groups = v_groups(a.get("groups"))
    home = v_opt(a, "home")
    if home:
        v_abs_existing_or_parent(home, "home directory")
    full = v_opt(a, "full_name", "", 128)
    if not TEXT_NO_CTRL.match(full):
        raise ValidationError("invalid full name")
    argv = ["useradd"]
    if a.get("create_home", True):
        argv.append("-m")
    if home:
        argv += ["-d", home]
    argv += ["-s", shell]
    if full:
        argv += ["-c", full]
    if groups:
        argv += ["-G", ",".join(groups)]
    argv.append(user)
    cmds = [Cmd(argv)]
    if a.get("password"):
        pw = str(a["password"])
        if "\n" in pw or "\r" in pw or ":" in pw:
            raise ValidationError("password contains invalid characters")
        cmds.append(Cmd(["chpasswd"], stdin=f"{user}:{pw}\n"))
    return Prepared("user_add", a, f"Create user {user}", cmds,
                    rollback_hint=f"userdel {user}")


@register("user_modify")
def op_user_modify(a):
    user = v_user(v_req(a, "username"))
    argv = ["usermod"]
    changed = []
    if a.get("shell"):
        argv += ["-s", v_shell(str(a["shell"]))]
        changed.append("shell")
    if a.get("full_name") is not None and str(a.get("full_name")) != "":
        full = v_opt(a, "full_name", "", 128)
        if not TEXT_NO_CTRL.match(full):
            raise ValidationError("invalid full name")
        argv += ["-c", full]
        changed.append("full name")
    if a.get("groups") is not None:
        groups = v_groups(a.get("groups"))
        argv += ["-G", ",".join(groups)]
        changed.append("supplementary groups")
    if a.get("append_groups"):
        groups = v_groups(a.get("append_groups"))
        if not groups:
            raise ValidationError("append_groups is empty")
        argv += ["-aG", ",".join(groups)]
        changed.append("append groups")
    if a.get("home"):
        home = v_abs_existing_or_parent(str(a["home"]), "home")
        if a.get("move_home"):
            argv.append("-m")
        argv += ["-d", home]
        changed.append("home")
    if a.get("lock") is True:
        argv += ["-L"]
        changed.append("lock")
    elif a.get("lock") is False:
        argv += ["-U"]
        changed.append("unlock")
    if not changed:
        raise ValidationError("no user changes specified")
    argv.append(user)
    cmds = [Cmd(argv)]
    if a.get("password"):
        pw = str(a["password"])
        if "\n" in pw or "\r" in pw or ":" in pw:
            raise ValidationError("password contains invalid characters")
        cmds.append(Cmd(["chpasswd"], stdin=f"{user}:{pw}\n"))
    return Prepared("user_modify", a, f"Modify user {user}: {', '.join(changed)}", cmds)


@register("user_delete", irreversible=True)
def op_user_delete(a):
    user = v_user(v_req(a, "username"))
    argv = ["userdel"]
    if a.get("remove_home"):
        argv.append("-r")
    argv.append(user)
    return Prepared("user_delete", a, f"Delete user {user}" + (" and home" if a.get("remove_home") else ""),
                    [Cmd(argv)], irreversible=True,
                    rollback_hint="Recreate the user and restore home from backup.")


@register("user_lock")
def op_user_lock(a):
    user = v_user(v_req(a, "username"))
    return Prepared("user_lock", a, f"Lock account {user}", [Cmd(["usermod", "-L", user])])


@register("user_unlock")
def op_user_unlock(a):
    user = v_user(v_req(a, "username"))
    return Prepared("user_unlock", a, f"Unlock account {user}", [Cmd(["usermod", "-U", user])])


@register("user_set_password", secret_keys=("password",))
def op_user_set_password(a):
    user = v_user(v_req(a, "username"))
    pw = a.get("password")
    if not isinstance(pw, str) or not pw:
        raise ValidationError("password is required")
    if "\n" in pw or "\r" in pw or ":" in pw:
        raise ValidationError("password contains invalid characters")
    return Prepared("user_set_password", a, f"Set password for {user}",
                    [Cmd(["chpasswd"], stdin=f"{user}:{pw}\n")])


@register("user_expire")
def op_user_expire(a):
    user = v_user(v_req(a, "username"))
    days = v_opt(a, "days", "")
    if days == "":
        argv = ["chage", "-E", "-1", user]
    else:
        days = str(v_int(days, "days", -1, 100000))
        argv = ["chage", "-E", days, user]
    return Prepared("user_expire", a, f"Set account expiry for {user}", [Cmd(argv)])


@register("password_policy")
def op_password_policy(a):
    minlen = v_int(v_opt(a, "minlen", "8"), "minlen", 4, 128)
    maxdays = v_int(v_opt(a, "maxdays", "99999"), "maxdays", 0, 99999)
    mindays = v_int(v_opt(a, "mindays", "0"), "mindays", 0, 99999)
    warn = v_int(v_opt(a, "warn", "7"), "warn", 0, 99999)
    # /etc/login.defs controlled key replacement
    def replace_keys(path, updates, header):
        old = safe_read(path)
        lines = old.splitlines()
        seen = set()
        out = []
        for line in lines:
            s = line.strip()
            if s and not s.startswith("#") and " " in s or (s and "\t" in s):
                parts = s.split()
                key = parts[0]
                if key in updates:
                    out.append(f"{key} {updates[key]}")
                    seen.add(key)
                    continue
            out.append(line)
        for k, v in updates.items():
            if k not in seen:
                out.append(f"{k} {v}")
        return "\n".join(out) + "\n"
    login_defs = replace_keys("/etc/login.defs", {
        "PASS_MAX_DAYS": str(maxdays), "PASS_MIN_DAYS": str(mindays),
        "PASS_WARN_AGE": str(warn),
    }, "")
    pwq = ("# Managed by greyadm\n"
           f"minlen = {minlen}\n"
           f"minclass = {v_int(v_opt(a, 'minclass', '3'), 'minclass', 0, 4)}\n"
           f"maxrepeat = {v_int(v_opt(a, 'maxrepeat', '3'), 'maxrepeat', 0, 32)}\n")
    edits = [
        FileEdit("/etc/login.defs", login_defs, 0o644, description="update password aging defaults"),
        FileEdit("/etc/security/pwquality.conf.d/99-greyadm.conf", pwq, 0o644,
                 description="update password quality policy"),
    ]
    prep = Prepared("password_policy", a, "Update system password policy", edits)
    prep.mkdirs.append("/etc/security/pwquality.conf.d")
    if a.get("apply_user"):
        user = v_user(str(a["apply_user"]))
        prep.actions.append(Cmd(["chage", "-M", str(maxdays), "-m", str(mindays),
                                 "-W", str(warn), user]))
    return prep


@register("group_add")
def op_group_add(a):
    group = v_user(v_req(a, "group"))
    argv = ["groupadd"]
    gid = a.get("gid")
    if gid:
        argv += ["-g", str(v_int(gid, "gid", 1000, 60000))]
    argv.append(group)
    return Prepared("group_add", a, f"Create group {group}", [Cmd(argv)],
                    rollback_hint=f"groupdel {group}")


@register("group_delete", irreversible=True)
def op_group_delete(a):
    group = v_user(v_req(a, "group"))
    return Prepared("group_delete", a, f"Delete group {group}", [Cmd(["groupdel", group])],
                    irreversible=True)


@register("group_modify")
def op_group_modify(a):
    group = v_user(v_req(a, "group"))
    argv = ["groupmod"]
    if a.get("new_name"):
        argv += ["-n", v_user(str(a["new_name"]))]
    if a.get("gid"):
        argv += ["-g", str(v_int(a["gid"], "gid", 1000, 60000))]
    if len(argv) == 1:
        raise ValidationError("no group changes specified")
    argv.append(group)
    return Prepared("group_modify", a, f"Modify group {group}", [Cmd(argv)])


@register("group_member_add")
def op_group_member_add(a):
    group = v_user(v_req(a, "group"))
    user = v_user(v_req(a, "username"))
    return Prepared("group_member_add", a, f"Add {user} to group {group}",
                    [Cmd(["gpasswd", "-a", user, group])])


@register("group_member_remove")
def op_group_member_remove(a):
    group = v_user(v_req(a, "group"))
    user = v_user(v_req(a, "username"))
    return Prepared("group_member_remove", a, f"Remove {user} from group {group}",
                    [Cmd(["gpasswd", "-d", user, group])])


SUDO_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")


def _validate_sudoers(content: str) -> str:
    if not content.strip() or len(content) > 8192:
        raise ValidationError("sudoers rule is empty or too large")
    for line in content.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if "NOPASSWD" in s:
            raise ValidationError("NOPASSWD rules are not permitted by this interface")
        if not re.match(r"^(%?[A-Za-z0-9_.-]+)\s+[A-Za-z0-9_.=()@:/, -]+$", s):
            raise ValidationError(f"unsupported or invalid sudoers rule: {s[:100]}")
        # require an explicit command path, not unrestricted ALL
        m = re.search(r"=\s*(?:\([^)]*\)\s*)?(.+)$", s)
        if not m or m.group(1).strip() in ("ALL", "(ALL) ALL"):
            raise ValidationError("unrestricted sudo rule is not permitted")
        command = m.group(1).strip()
        if not command.startswith("/"):
            raise ValidationError("sudoers rule must reference an absolute command path")
    return content


@register("sudoers_write")
def op_sudoers_write(a):
    name = v_req(a, "name")
    if not SUDO_NAME_RE.match(name):
        raise ValidationError(f"invalid sudoers file name: {name!r}")
    content = _validate_sudoers(str(a.get("content", "")))
    if not content.endswith("\n"):
        content += "\n"
    path = f"/etc/sudoers.d/greyadm-{name}"
    edit = FileEdit(path=path, content=content, mode=0o440, description="write scoped sudoers rule")
    prep = Prepared("sudoers_write", a, f"Write sudoers rule greyadm-{name}", [edit])
    prep.actions.append(Cmd(["visudo", "-cf", path]))
    return prep


@register("sudoers_remove", irreversible=True)
def op_sudoers_remove(a):
    name = v_req(a, "name")
    if not SUDO_NAME_RE.match(name):
        raise ValidationError(f"invalid sudoers file name: {name!r}")
    path = f"/etc/sudoers.d/greyadm-{name}"
    if not os.path.exists(path):
        raise ValidationError(f"sudoers file not found: {path}")
    prep = Prepared("sudoers_remove", a, f"Remove sudoers rule greyadm-{name}", [],
                    irreversible=True, rollback_hint="Restore from /var/backups/greyadm.")
    prep.remove_paths.append(path)
    return prep


@register("chmod")
def op_chmod(a):
    path = v_abs_existing_or_parent(v_req(a, "path"), "path")
    if not os.path.exists(path):
        raise ValidationError(f"path not found: {path}")
    mode = v_req(a, "mode")
    if not re.match(r"^[0-7]{3,4}$", mode):
        raise ValidationError("mode must be octal, e.g. 0644")
    argv = ["chmod"]
    if a.get("recursive"):
        argv.append("-R")
    argv += [mode, path]
    return Prepared("chmod", a, f"chmod {mode} {path}", [Cmd(argv)])


@register("chown")
def op_chown(a):
    path = v_abs_existing_or_parent(v_req(a, "path"), "path")
    if not os.path.exists(path):
        raise ValidationError(f"path not found: {path}")
    owner = v_opt(a, "owner")
    group = v_opt(a, "group")
    if not owner and not group:
        raise ValidationError("owner or group required")
    if owner:
        v_user(owner)
    if group:
        v_user(group)
    spec = f"{owner or ''}:{group or ''}" if group else owner
    argv = ["chown"]
    if a.get("recursive"):
        argv.append("-R")
    argv += [spec, path]
    return Prepared("chown", a, f"chown {spec} {path}", [Cmd(argv)])


@register("setfacl")
def op_setfacl(a):
    path = v_abs_existing_or_parent(v_req(a, "path"), "path")
    if not os.path.exists(path):
        raise ValidationError(f"path not found: {path}")
    action = v_choice(v_opt(a, "action", "modify"), ("modify", "remove"), "ACL action")
    spec = v_opt(a, "spec")
    if not re.match(r"^(default:)?(u|g|o|m):[A-Za-z0-9_.-]*:[rwxX-]*$", spec):
        raise ValidationError(f"invalid ACL specification: {spec!r}")
    argv = ["setfacl"]
    if a.get("recursive"):
        argv.append("-R")
    if action == "remove":
        argv += ["-x", spec]
    else:
        argv += ["-m", spec]
    argv.append(path)
    return Prepared("setfacl", a, f"setfacl {action} {spec} on {path}", [Cmd(argv)])


# ---------------- firewall ----------------

UFW_TOKEN_RE = re.compile(r"^[A-Za-z0-9_./:@+-]+$")


def _ufw_rule_tokens(rule: str) -> list[str]:
    rule = v_opt({"r": rule}, "r", maxlen=256).strip()
    if not rule:
        return []
    toks = rule.split()
    allowed_words = {"in", "out", "on", "from", "to", "port", "proto", "app", "comment",
                     "any", "tcp", "udp", "ipv4", "ipv6"}
    for t in toks:
        if t.startswith("-"):
            raise ValidationError(f"option not permitted in UFW rule: {t!r}")
        if t.lower() in allowed_words:
            continue
        if not UFW_TOKEN_RE.match(t):
            raise ValidationError(f"invalid UFW rule token: {t!r}")
    return toks


@register("ufw_enable")
def op_ufw_enable(a):
    return Prepared("ufw_enable", a, "Enable UFW firewall",
                    [Cmd(["ufw", "--force", "enable"])])


@register("ufw_disable")
def op_ufw_disable(a):
    return Prepared("ufw_disable", a, "Disable UFW firewall",
                    [Cmd(["ufw", "disable"])])


@register("ufw_rule")
def op_ufw_rule(a):
    action = v_choice(v_req(a, "action"), ("allow", "deny", "limit", "reject"), "UFW action")
    tokens = _ufw_rule_tokens(v_opt(a, "rule"))
    argv = ["ufw"]
    if a.get("delete"):
        argv.append("--force")
        argv.append("delete")
    argv.append(action)
    argv += tokens
    return Prepared("ufw_rule", a, f"UFW {'delete rule' if a.get('delete') else action}: {' '.join(tokens) or '(all)'}",
                    [Cmd(argv)])


@register("ufw_default")
def op_ufw_default(a):
    policy = v_choice(v_req(a, "policy"), ("allow", "deny", "reject"), "default policy")
    direction = v_choice(v_req(a, "direction"), ("incoming", "outgoing", "routed"), "direction")
    return Prepared("ufw_default", a, f"Set UFW default {direction} policy to {policy}",
                    [Cmd(["ufw", "default", policy, direction])])


# ---------------- AppArmor / Secure Boot / certificates ----------------

AA_PROFILE_RE = re.compile(r"^[A-Za-z0-9_.:/ @-]+$")


@register("apparmor_set")
def op_apparmor_set(a):
    profile = v_req(a, "profile")
    if not AA_PROFILE_RE.match(profile):
        raise ValidationError(f"invalid AppArmor profile: {profile!r}")
    mode = v_choice(v_req(a, "mode"), ("enforce", "complain", "disable"), "mode")
    binary = {"enforce": "aa-enforce", "complain": "aa-complain",
              "disable": "aa-disable"}[mode]
    return Prepared("apparmor_set", a, f"Set AppArmor profile {profile} to {mode}",
                    [Cmd([binary, profile])])


@register("mok_enroll", secret_keys=("password",))
def op_mok_enroll(a):
    key = v_abs_existing_or_parent(v_req(a, "key"), "certificate path")
    if not os.path.isfile(key) or not key.lower().endswith((".der", ".cer", ".crt")):
        raise ValidationError(f"MOK certificate not found: {key}")
    pw = a.get("password")
    if not isinstance(pw, str) or not pw:
        raise ValidationError("one-time MOK password is required")
    return Prepared("mok_enroll", a, f"Request MOK enrollment for {key}",
                    [Cmd(["mokutil", "--import", key], stdin=pw + "\n" + pw + "\n")],
                    rollback_hint="Run `mokutil --delete <key>` before reboot.")


@register("mok_delete")
def op_mok_delete(a):
    key = v_abs_existing_or_parent(v_req(a, "key"), "certificate path")
    if not os.path.isfile(key):
        raise ValidationError(f"MOK certificate not found: {key}")
    return Prepared("mok_delete", a, f"Request MOK deletion for {key}",
                    [Cmd(["mokutil", "--delete", key])])


CERT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


@register("ca_cert_install")
def op_ca_cert_install(a):
    name = v_req(a, "name")
    if not CERT_NAME_RE.match(name):
        raise ValidationError(f"invalid certificate name: {name!r}")
    pem = str(a.get("pem", ""))
    if "-----BEGIN CERTIFICATE-----" not in pem or "-----END CERTIFICATE-----" not in pem:
        raise ValidationError("PEM certificate content is invalid")
    if len(pem) > 65536:
        raise ValidationError("certificate too large")
    if not pem.endswith("\n"):
        pem += "\n"
    path = f"/usr/local/share/ca-certificates/{name}.crt"
    edit = FileEdit(path=path, content=pem, mode=0o644,
                    description=f"install CA certificate {name}")
    return Prepared("ca_cert_install", a, f"Install local CA certificate {name}",
                    [edit, Cmd(["update-ca-certificates"])])


@register("ca_cert_remove", irreversible=True)
def op_ca_cert_remove(a):
    name = v_req(a, "name")
    if not CERT_NAME_RE.match(name):
        raise ValidationError(f"invalid certificate name: {name!r}")
    path = f"/usr/local/share/ca-certificates/{name}.crt"
    if not os.path.exists(path):
        raise ValidationError(f"certificate not found: {path}")
    prep = Prepared("ca_cert_remove", a, f"Remove local CA certificate {name}", [],
                    irreversible=True)
    prep.remove_paths.append(path)
    prep.actions.append(Cmd(["update-ca-certificates", "--fresh"]))
    return prep
