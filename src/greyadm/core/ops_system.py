"""Boot, kernel, systemd, time/locale, sysctl, cron, logging, power and
firmware operations."""
from __future__ import annotations

import glob
import os
import re
import shlex

from greyadm.core.ops import Cmd, FileEdit, Prepared, register
from greyadm.core.util import (
    ValidationError, have, have_any, safe_read, v_choice, v_device,
    v_hostname, v_int, v_no_shell_meta, v_opt, v_req, v_unit, v_user,
)

# ---------------- systemd ----------------

@register("systemctl")
def op_systemctl(a):
    action = v_choice(v_req(a, "action"),
                      ("start", "stop", "restart", "reload", "try-restart",
                       "reload-or-restart", "enable", "disable", "mask", "unmask",
                       "reset-failed", "status"), "systemd action")
    unit = v_unit(v_req(a, "unit"))
    argv = ["systemctl", action]
    if action in ("enable", "disable") and a.get("now"):
        argv.append("--now")
    argv.append(unit)
    return Prepared("systemctl", a, f"systemctl {action} {unit}", [Cmd(argv)])


@register("systemd_daemon_reload")
def op_daemon_reload(a):
    return Prepared("systemd_daemon_reload", a, "Reload systemd manager configuration",
                    [Cmd(["systemctl", "daemon-reload"])])


@register("systemd_set_default")
def op_set_default(a):
    target = v_unit(v_req(a, "target"))
    if not target.endswith(".target"):
        raise ValidationError("default target must end with .target")
    return Prepared("systemd_set_default", a, f"Set default systemd target to {target}",
                    [Cmd(["systemctl", "set-default", target])])


@register("systemd_unit_write")
def op_unit_write(a):
    name = v_req(a, "name")
    if not re.match(r"^[A-Za-z0-9@_.-]+\.(service|timer|socket|mount|path)$", name):
        raise ValidationError(f"invalid unit file name: {name!r}")
    content = str(a.get("content", ""))
    if not content.strip() or len(content) > 65536:
        raise ValidationError("unit content is empty or too large")
    for line in content.splitlines():
        if "\x00" in line:
            raise ValidationError("invalid unit content")
    if not content.endswith("\n"):
        content += "\n"
    path = f"/etc/systemd/system/{name}"
    edit = FileEdit(path=path, content=content, mode=0o644, description=f"write unit {name}")
    return Prepared("systemd_unit_write", a, f"Write systemd unit {name}",
                    [edit, Cmd(["systemctl", "daemon-reload"])],
                    rollback_hint=f"Remove {path} and reload systemd.")


@register("systemd_unit_remove", irreversible=True)
def op_unit_remove(a):
    name = v_req(a, "name")
    if not re.match(r"^[A-Za-z0-9@_.-]+\.(service|timer|socket|mount|path)$", name):
        raise ValidationError(f"invalid unit file name: {name!r}")
    path = f"/etc/systemd/system/{name}"
    if not os.path.exists(path):
        raise ValidationError(f"unit file not found: {path}")
    prep = Prepared("systemd_unit_remove", a, f"Remove systemd unit {name}", [],
                    irreversible=True)
    prep.remove_paths.append(path)
    prep.actions.append(Cmd(["systemctl", "daemon-reload"]))
    return prep


# ---------------- GRUB / EFI ----------------

GRUB_KEYS = ("GRUB_DEFAULT", "GRUB_TIMEOUT", "GRUB_TIMEOUT_STYLE", "GRUB_DISTRIBUTOR",
             "GRUB_CMDLINE_LINUX", "GRUB_CMDLINE_LINUX_DEFAULT", "GRUB_DISABLE_RECOVERY",
             "GRUB_DISABLE_OS_PROBER", "GRUB_GFXMODE", "GRUB_SAVEDEFAULT")
GRUB_VALUE_RE = re.compile(r"^[A-Za-z0-9 _.,:=/@%+-]{0,512}$")
GRUB_PARAM_RE = re.compile(r"^[A-Za-z0-9_=./:,+-]{1,128}$")


def _grub_boot_dir() -> str:
    """Directory holding grub.cfg/grubenv: Fedora/RHEL use /boot/grub2,
    the Debian family /boot/grub (B relay finding, F45-D07)."""
    return "/boot/grub2" if os.path.isdir("/boot/grub2") else "/boot/grub"


def _grub_cmd() -> list[str]:
    # Detection via sbin-aware have() (OE-5), not raw shutil.which: a
    # restricted session PATH must not hide the distro's tool and make the
    # preview name a binary that does not exist (TW-003). Execution is
    # unaffected either way (the helper re-prepares under root PATH).
    if have("update-grub"):
        return ["update-grub"]
    if have("grub2-mkconfig"):
        # Fedora/RHEL/openSUSE family: grub2-mkconfig, grub.cfg under
        # /boot/grub2 (BLS entries in /boot/loader/entries are picked up
        # from there).
        return ["grub2-mkconfig", "-o", "/boot/grub2/grub.cfg"]
    # Generic grub-mkconfig: pick the distro's grub location.
    return ["grub-mkconfig", "-o", _grub_boot_dir() + "/grub.cfg"]


def _grub_rollback_hint() -> str:
    return ("Restore /etc/default/grub from /var/backups/greyadm and run "
            + _grub_cmd()[0] + ".")


def _grub_lines(old: str) -> list[str]:
    return old.splitlines()


def _set_grub_key(old: str, key: str, value: str) -> str:
    lines = _grub_lines(old)
    out, found = [], False
    for line in lines:
        s = line.strip()
        if s.startswith(key + "=") and not s.startswith("#"):
            out.append(f'{key}="{value}"')
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f'{key}="{value}"')
    return "\n".join(out) + "\n"


def _parse_grub_cmdline(old: str):
    for line in old.splitlines():
        s = line.strip()
        if s.startswith("GRUB_CMDLINE_LINUX_DEFAULT="):
            val = s.split("=", 1)[1].strip()
            try:
                parts = shlex.split(val)
            except ValueError:
                parts = val.strip('"').split()
            return parts
    return []


def _write_grub_cmdline(old: str, params: list[str]) -> str:
    joined = " ".join(params)
    lines = []
    found = False
    for line in old.splitlines():
        s = line.strip()
        if s.startswith("GRUB_CMDLINE_LINUX_DEFAULT=") and not s.startswith("#"):
            lines.append(f'GRUB_CMDLINE_LINUX_DEFAULT="{joined}"')
            found = True
        else:
            lines.append(line)
    if not found:
        lines.append(f'GRUB_CMDLINE_LINUX_DEFAULT="{joined}"')
    return "\n".join(lines) + "\n"


@register("grub_default_set")
def op_grub_default_set(a):
    key = v_choice(v_req(a, "key"), GRUB_KEYS, "GRUB key")
    value = v_opt(a, "value", "", 512)
    if not GRUB_VALUE_RE.match(value):
        raise ValidationError(f"invalid GRUB value: {value!r}")
    old = safe_read("/etc/default/grub")
    if not old:
        raise ValidationError("/etc/default/grub not found or empty")
    new = _set_grub_key(old, key, value)
    return Prepared("grub_default_set", a, f"Set GRUB {key}={value}",
                    [FileEdit("/etc/default/grub", new, 0o644,
                              description="update GRUB defaults"),
                     Cmd(_grub_cmd())],
                    rollback_hint=_grub_rollback_hint())


@register("grub_cmdline")
def op_grub_cmdline(a):
    action = v_choice(v_req(a, "action"), ("add", "remove", "set"), "kernel parameter action")
    param = v_req(a, "param", 128)
    if not GRUB_PARAM_RE.match(param):
        raise ValidationError(f"invalid kernel parameter: {param!r}")
    old = safe_read("/etc/default/grub")
    if not old:
        raise ValidationError("/etc/default/grub not found or empty")
    params = _parse_grub_cmdline(old)
    key = param.split("=", 1)[0]
    if action == "add":
        params = [p for p in params if p.split("=", 1)[0] != key]
        params.append(param)
    elif action == "remove":
        params = [p for p in params if p.split("=", 1)[0] != key]
    else:
        params = [param]
    new = _write_grub_cmdline(old, params)
    return Prepared("grub_cmdline", a, f"GRUB kernel command line {action} {param}",
                    [FileEdit("/etc/default/grub", new, 0o644,
                              description="update GRUB kernel command line"),
                     Cmd(_grub_cmd())],
                    rollback_hint=_grub_rollback_hint())


def _grub_editenv_tool() -> str:
    """grubenv editing tool, distro-name portable (TW-002): Debian family
    ships grub-editenv, Fedora/openSUSE ship grub2-editenv. Raises when
    neither exists — a silent fallback to a missing binary only fails at
    execute time ("binary not found") and misleads the preview."""
    tool = have_any("grub-editenv", "grub2-editenv")
    if not tool:
        raise ValidationError(
            "no GRUB environment tool found (tried: grub-editenv, "
            "grub2-editenv)")
    return tool


@register("grub_default_entry")
def op_grub_default_entry(a):
    entry = v_req(a, "entry", 256)
    if not re.match(r"^[A-Za-z0-9_. :+@-]+$", entry):
        raise ValidationError(f"invalid GRUB entry id: {entry!r}")
    # Debian family: grub-set-default; Fedora/openSUSE: grub2-set-default
    # (TW-002 — the bare names do not exist on openSUSE). Bare names come
    # first in have_any preference order, so Debian behaviour is unchanged.
    tool = have_any("grub-set-default", "grub2-set-default")
    if tool:
        cmd = Cmd([tool, entry])
    else:
        cmd = Cmd([_grub_editenv_tool(), _grub_boot_dir() + "/grubenv", "set",
                   f"saved_entry={entry}"])
    return Prepared("grub_default_entry", a, f"Set default GRUB entry to {entry}", [cmd])


@register("grub_reboot_once")
def op_grub_reboot_once(a):
    entry = v_req(a, "entry", 256)
    if not re.match(r"^[A-Za-z0-9_. :+@-]+$", entry):
        raise ValidationError(f"invalid GRUB entry id: {entry!r}")
    # One-shot semantics are identical across the naming families
    # (grub-reboot / grub2-reboot both set grubenv next_entry; verified
    # against the openSUSE man pages, TW-002).
    tool = have_any("grub-reboot", "grub2-reboot")
    if tool:
        cmd = Cmd([tool, entry])
    else:
        cmd = Cmd([_grub_editenv_tool(), _grub_boot_dir() + "/grubenv", "set",
                   f"next_entry={entry}"])
    return Prepared("grub_reboot_once", a, f"Boot {entry} on next reboot only", [cmd])


@register("efi_boot_create")
def op_efi_boot_create(a):
    label = v_no_shell_meta(v_req(a, "label", 64))
    loader = v_req(a, "loader", 256)
    if not re.match(r"^\\[A-Za-z0-9_.\\-]+$", loader):
        raise ValidationError(f"invalid EFI loader path: {loader!r}")
    disk = v_device(v_req(a, "disk"))
    part = v_int(v_req(a, "partition"), "partition", 1, 128)
    argv = ["efibootmgr", "-c", "-d", disk, "-p", str(part), "-L", label, "-l", loader]
    if a.get("extra_args"):
        toks = str(a["extra_args"]).split()
        for t in toks:
            if not re.match(r"^[A-Za-z0-9_=./:+,-]+$", t):
                raise ValidationError("invalid extra EFI arguments")
        argv += toks
    return Prepared("efi_boot_create", a, f"Create EFI boot entry {label}", [Cmd(argv)],
                    rollback_hint="Delete the entry with efibootmgr -b <num> -B.")


def _bootnum(value) -> str:
    s = str(value).strip()
    if not re.match(r"^[0-9A-Fa-f]{4}$", s):
        raise ValidationError(f"invalid EFI boot number: {s!r} (expected 4 hex digits)")
    return s.upper()


@register("efi_boot_delete", irreversible=True)
def op_efi_boot_delete(a):
    num = _bootnum(v_req(a, "bootnum"))
    return Prepared("efi_boot_delete", a, f"Delete EFI boot entry {num}",
                    [Cmd(["efibootmgr", "-b", num, "-B"])], irreversible=True,
                    rollback_hint="Recreate the entry if needed.")


@register("efi_boot_order")
def op_efi_boot_order(a):
    order = v_req(a, "order", 256).replace(",", ",")
    nums = [n.strip() for n in order.split(",") if n.strip()]
    if not nums:
        raise ValidationError("boot order is empty")
    nums = [_bootnum(n) for n in nums]
    joined = ",".join(nums)
    return Prepared("efi_boot_order", a, f"Set EFI boot order {joined}",
                    [Cmd(["efibootmgr", "-o", joined])])


@register("efi_boot_next")
def op_efi_boot_next(a):
    num = _bootnum(v_req(a, "bootnum"))
    argv = ["efibootmgr"]
    argv += ["-n", num] if num != "0000" else ["-N"]
    return Prepared("efi_boot_next", a, f"Set next boot entry {num}", [Cmd(argv)])


@register("efi_boot_active")
def op_efi_boot_active(a):
    num = _bootnum(v_req(a, "bootnum"))
    flag = "-a" if a.get("active", True) else "-A"
    return Prepared("efi_boot_active", a, f"{'Enable' if a.get('active', True) else 'Disable'} EFI entry {num}",
                    [Cmd(["efibootmgr", "-b", num, flag])])


# ---------------- kernel modules / initramfs ----------------

MODULE_RE = re.compile(r"^[A-Za-z0-9_+-]{1,64}$")
MODPROBE_PATH = "/etc/modprobe.d/99-greyadm.conf"


def _modprobe_edit(pred, newline=None, description=""):
    old = safe_read(MODPROBE_PATH)
    lines = old.splitlines()
    out = []
    for line in lines:
        if newline is not None and pred(line):
            continue
        if newline is None and pred(line):
            continue
        out.append(line)
    if newline is not None:
        out.append(newline)
    new = ("# Managed by greyadm\n" if not out else "") + "\n".join(out) + ("\n" if out else "")
    return FileEdit(MODPROBE_PATH, new, 0o644, description=description)


@register("kernel_module_load")
def op_module_load(a):
    mod = v_req(a, "module")
    if not MODULE_RE.match(mod):
        raise ValidationError(f"invalid module name: {mod!r}")
    argv = ["modprobe", mod]
    opts = v_opt(a, "options")
    if opts:
        toks = opts.split()
        for t in toks:
            if not re.match(r"^[A-Za-z0-9_.=:,-]+$", t):
                raise ValidationError("invalid module option")
        argv += toks
    return Prepared("kernel_module_load", a, f"Load kernel module {mod}", [Cmd(argv)])


@register("kernel_module_unload")
def op_module_unload(a):
    mod = v_req(a, "module")
    if not MODULE_RE.match(mod):
        raise ValidationError(f"invalid module name: {mod!r}")
    return Prepared("kernel_module_unload", a, f"Unload kernel module {mod}",
                    [Cmd(["modprobe", "-r", mod])])


@register("modprobe_blacklist")
def op_modprobe_blacklist(a):
    mod = v_req(a, "module")
    if not MODULE_RE.match(mod):
        raise ValidationError(f"invalid module name: {mod!r}")
    action = v_choice(v_opt(a, "action", "add"), ("add", "remove"), "action")
    line = f"blacklist {mod}"
    def pred(l):
        return l.strip() == line
    if action == "remove":
        old = safe_read(MODPROBE_PATH)
        if line not in [l.strip() for l in old.splitlines()]:
            raise ValidationError(f"blacklist entry not found for {mod}")
        edit = _modprobe_edit(pred, None, f"remove blacklist for {mod}")
    else:
        edit = _modprobe_edit(pred, line, f"blacklist module {mod}")
    return Prepared("modprobe_blacklist", a, f"{action.capitalize()} module blacklist {mod}",
                    [edit])


@register("modprobe_option")
def op_modprobe_option(a):
    mod = v_req(a, "module")
    if not MODULE_RE.match(mod):
        raise ValidationError(f"invalid module name: {mod!r}")
    opts = v_opt(a, "options", 256)
    for t in opts.split():
        if not re.match(r"^[A-Za-z0-9_.=:,-]+$", t):
            raise ValidationError("invalid module option")
    line = f"options {mod}" + (f" {opts}" if opts else "")
    def pred(l):
        s = l.strip()
        return s.startswith(f"options {mod} ") or s == f"options {mod}"
    edit = _modprobe_edit(pred, line, f"set options for {mod}")
    return Prepared("modprobe_option", a, f"Set module options for {mod}",
                    [edit])


@register("initramfs_update")
def op_initramfs_update(a):
    argv = ["update-initramfs", "-u"]
    kernel = v_opt(a, "kernel")
    if kernel:
        if not re.match(r"^[A-Za-z0-9_.+-]+$", kernel):
            raise ValidationError("invalid kernel version")
        argv += ["-k", kernel]
    else:
        argv += ["-k", "all"]
    return Prepared("initramfs_update", a, "Update initramfs", [Cmd(argv)])


@register("initramfs_update_dracut")
def op_initramfs_update_dracut(a):
    # Fedora/rpm analog of initramfs_update (F45-D04): dracut is the
    # Fedora default initramfs tool; --regenerate-all mirrors -k all and
    # --kver mirrors -k <version>.
    kernel = v_opt(a, "kernel")
    if kernel:
        if not re.match(r"^[A-Za-z0-9_.+-]+$", kernel):
            raise ValidationError("invalid kernel version")
        argv = ["dracut", "-f", "--kver", kernel]
        desc = f"Regenerate initramfs for {kernel} (dracut)"
    else:
        argv = ["dracut", "--regenerate-all", "-f"]
        desc = "Regenerate all initramfs images (dracut)"
    return Prepared("initramfs_update_dracut", a, desc, [Cmd(argv)])


# ---------------- host / time / locale / keyboard ----------------

@register("hostname_set")
def op_hostname_set(a):
    host = v_hostname(v_req(a, "hostname"))
    return Prepared("hostname_set", a, f"Set hostname to {host}",
                    [Cmd(["hostnamectl", "set-hostname", host])])


TIMEZONE_RE = re.compile(r"^[A-Za-z0-9_+.-]+(/[A-Za-z0-9_+.-]+)*$")


@register("timezone_set")
def op_timezone_set(a):
    tz = v_req(a, "timezone", 64)
    if not TIMEZONE_RE.match(tz) or ".." in tz:
        raise ValidationError(f"invalid timezone: {tz!r}")
    path = f"/usr/share/zoneinfo/{tz}"
    if not os.path.exists(path):
        raise ValidationError(f"timezone not found: {tz}")
    return Prepared("timezone_set", a, f"Set timezone to {tz}",
                    [Cmd(["timedatectl", "set-timezone", tz])])


@register("ntp_set")
def op_ntp_set(a):
    enabled = bool(a.get("enabled", True))
    return Prepared("ntp_set", a, f"{'Enable' if enabled else 'Disable'} NTP synchronization",
                    [Cmd(["timedatectl", "set-ntp", "true" if enabled else "false"])])


@register("time_set")
def op_time_set(a):
    dt = v_req(a, "datetime", 32)
    if not re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", dt):
        raise ValidationError("datetime must be YYYY-MM-DD HH:MM:SS")
    return Prepared("time_set", a, f"Set system clock to {dt}",
                    [Cmd(["timedatectl", "set-time", dt])],
                    warnings=["NTP must be disabled for manual time changes."])


@register("rtc_local")
def op_rtc_local(a):
    local = bool(a.get("local", False))
    return Prepared("rtc_local", a, f"Set RTC to {'local' if local else 'UTC'} time",
                    [Cmd(["timedatectl", "set-local-rtc", "1" if local else "0"])])


LOCALE_RE = re.compile(r"^[a-z]{2,3}(?:_[A-Z]{2})?(?:\.[A-Za-z0-9-]+)?(?:@[A-Za-z0-9-]+)?$")


@register("locale_set")
def op_locale_set(a):
    loc = v_req(a, "locale", 64)
    if not LOCALE_RE.match(loc):
        raise ValidationError(f"invalid locale: {loc!r}")
    return Prepared("locale_set", a, f"Set system locale to {loc}",
                    [Cmd(["localectl", "set-locale", f"LANG={loc}"])])


@register("locale_gen")
def op_locale_gen(a):
    loc = v_req(a, "locale", 64)
    if not LOCALE_RE.match(loc):
        raise ValidationError(f"invalid locale: {loc!r}")
    old = safe_read("/etc/locale.gen")
    if not old:
        return Prepared("locale_gen", a, f"Generate locale {loc} with locale-gen",
                        [Cmd(["locale-gen", loc])])
    lines = old.splitlines()
    out, found = [], False
    charset = "UTF-8" if "." not in loc else loc.split(".", 1)[1]
    base = loc.split(".", 1)[0] + "." + charset
    for line in lines:
        s = line.strip()
        if s.startswith("#") and s.lstrip("#").strip().startswith(base):
            out.append(s.lstrip("#").strip())
            found = True
        elif s == base:
            out.append(line)
            found = True
        else:
            out.append(line)
    if not found:
        out.append(base)
    edit = FileEdit("/etc/locale.gen", "\n".join(out) + "\n", 0o644,
                    description=f"enable locale {base}")
    return Prepared("locale_gen", a, f"Generate locale {base}",
                    [edit, Cmd(["locale-gen"])])


KEYMAP_RE = re.compile(r"^[A-Za-z0-9_.+-]{1,32}$")


@register("keymap_set")
def op_keymap_set(a):
    keymap = v_req(a, "keymap", 32)
    if not KEYMAP_RE.match(keymap):
        raise ValidationError(f"invalid keymap: {keymap!r}")
    return Prepared("keymap_set", a, f"Set console keymap to {keymap}",
                    [Cmd(["localectl", "set-keymap", keymap])])


@register("x11_keymap")
def op_x11_keymap(a):
    layout = v_req(a, "layout", 32)
    if not KEYMAP_RE.match(layout):
        raise ValidationError(f"invalid layout: {layout!r}")
    argv = ["localectl", "set-x11-keymap", layout]
    model = v_opt(a, "model")
    variant = v_opt(a, "variant")
    options = v_opt(a, "options")
    for v in (model, variant, options):
        if v and not re.match(r"^[A-Za-z0-9_,+-]+$", v):
            raise ValidationError("invalid x11 keymap argument")
    if model or variant or options:
        argv.append(model or "")
        argv.append(variant or "")
        if options:
            argv.append(options)
    return Prepared("x11_keymap", a, f"Set X11 keymap {layout}",
                    [Cmd(argv)])


# ---------------- sysctl / limits / environment / cron ----------------

SYSCTL_KEY_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
SYSCTL_VAL_RE = re.compile(r"^[A-Za-z0-9_.:, -]{0,256}$")
SYSCTL_FILE = "/etc/sysctl.d/99-greyadm.conf"


@register("sysctl_set")
def op_sysctl_set(a):
    key = v_req(a, "key", 128)
    val = v_opt(a, "value", "", 256)
    if not SYSCTL_KEY_RE.match(key):
        raise ValidationError(f"invalid sysctl key: {key!r}")
    if not SYSCTL_VAL_RE.match(val):
        raise ValidationError(f"invalid sysctl value: {val!r}")
    old = safe_read(SYSCTL_FILE)
    lines = old.splitlines()
    out, found = [], False
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s and s.split("=", 1)[0].strip() == key:
            out.append(f"{key} = {val}")
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f"{key} = {val}")
    # drop any previous header, including the pre-rename "yaist" one
    _old_headers = ("# Managed by greyadm", "# Managed by yaist")
    new = "# Managed by greyadm\n" + "\n".join([l for l in out if l not in _old_headers]) + "\n"
    prep = Prepared("sysctl_set", a, f"Set sysctl {key}={val}",
                    [FileEdit(SYSCTL_FILE, new, 0o644, description="persist sysctl setting"),
                     Cmd(["sysctl", "-w", f"{key}={val}"])],
                    rollback_hint=f"sysctl -w {key}=<previous value>")
    return prep


@register("sysctl_remove")
def op_sysctl_remove(a):
    key = v_req(a, "key", 128)
    if not SYSCTL_KEY_RE.match(key):
        raise ValidationError(f"invalid sysctl key: {key!r}")
    old = safe_read(SYSCTL_FILE)
    lines = old.splitlines()
    kept = [l for l in lines if not (l.strip() and not l.strip().startswith("#")
                                     and "=" in l and l.split("=", 1)[0].strip() == key)]
    if len(kept) == len(lines):
        raise ValidationError(f"sysctl key not found in {SYSCTL_FILE}: {key}")
    edit = FileEdit(SYSCTL_FILE, "\n".join(kept) + ("\n" if kept else ""), 0o644,
                    description=f"remove sysctl {key}")
    return Prepared("sysctl_remove", a, f"Remove persisted sysctl {key}", [edit])


@register("environment_set")
def op_environment_set(a):
    key = v_req(a, "key", 128)
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
        raise ValidationError(f"invalid environment variable name: {key!r}")
    value = v_opt(a, "value", "", 1024)
    if "\n" in value or "\r" in value or "\x00" in value or '"' in value:
        raise ValidationError("invalid environment value")
    old = safe_read("/etc/environment")
    lines, found = [], False
    for line in old.splitlines():
        s = line.strip()
        if s.startswith(key + "=") or s.startswith("export " + key + "="):
            lines.append(f'{key}="{value}"')
            found = True
        else:
            lines.append(line)
    if not found:
        lines.append(f'{key}="{value}"')
    edit = FileEdit("/etc/environment", "\n".join(lines) + "\n", 0o644,
                    description=f"set environment {key}")
    return Prepared("environment_set", a, f"Set system environment {key}", [edit])


CRON_SCHED_RE = re.compile(r"^([0-9*/,-]+|@(reboot|yearly|annually|monthly|weekly|daily|midnight|hourly))"
                           r"(\s+[0-9*/,-]+){0,4}$")
CRON_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")


@register("cron_job_write")
def op_cron_job_write(a):
    name = v_req(a, "name")
    if not CRON_NAME_RE.match(name):
        raise ValidationError(f"invalid cron job name: {name!r}")
    schedule = " ".join(v_req(a, "schedule", 64).split())
    if not CRON_SCHED_RE.match(schedule):
        raise ValidationError(f"invalid cron schedule: {schedule!r}")
    user = v_user(v_req(a, "user"))
    command = v_req(a, "command", 1024)
    if "\n" in command or "\r" in command or "\x00" in command:
        raise ValidationError("invalid cron command")
    line = f"{schedule} {user} {command}"
    path = f"/etc/cron.d/greyadm-{name}"
    content = "# Managed by greyadm\n" + line + "\n"
    edit = FileEdit(path, content, 0o644, description=f"write cron job {name}")
    return Prepared("cron_job_write", a, f"Write cron job {name}",
                    [edit], rollback_hint=f"Remove {path}")


@register("cron_job_remove")
def op_cron_job_remove(a):
    name = v_req(a, "name")
    if not CRON_NAME_RE.match(name):
        raise ValidationError(f"invalid cron job name: {name!r}")
    path = f"/etc/cron.d/greyadm-{name}"
    if not os.path.exists(path):
        raise ValidationError(f"cron job not found: {path}")
    prep = Prepared("cron_job_remove", a, f"Remove cron job {name}", [])
    prep.remove_paths.append(path)
    return prep


# ---------------- logging / power / firmware ----------------

@register("logrotate_run")
def op_logrotate_run(a):
    config = v_opt(a, "config")
    if config:
        if not config.startswith("/etc/logrotate.d/") or ".." in config.split("/"):
            raise ValidationError("config must be under /etc/logrotate.d/")
        if not os.path.isfile(config):
            raise ValidationError(f"logrotate config not found: {config}")
        argv = ["logrotate", "-f", config]
    else:
        argv = ["logrotate", "-f", "/etc/logrotate.conf"]
    return Prepared("logrotate_run", a, f"Force log rotation {config or '(all)'}", [Cmd(argv)])


@register("journal_vacuum")
def op_journal_vacuum(a):
    mode = v_choice(v_req(a, "mode"), ("time", "size"), "vacuum mode")
    value = v_req(a, "value", 32)
    if mode == "time":
        if not re.match(r"^[0-9]+[smhdw]$", value):
            raise ValidationError("time value must look like 7d, 24h, 30m")
        argv = ["journalctl", f"--vacuum-time={value}"]
    else:
        if not re.match(r"^[0-9]+[KMG]$", value):
            raise ValidationError("size value must look like 500M, 2G")
        argv = ["journalctl", f"--vacuum-size={value}"]
    return Prepared("journal_vacuum", a, f"Vacuum journal by {mode} {value}", [Cmd(argv)])


@register("rtc_wake_set")
def op_rtc_wake_set(a):
    path = "/sys/class/rtc/rtc0/wakealarm"
    if not os.path.exists(path):
        raise ValidationError("RTC wakealarm interface not available")
    epoch = a.get("epoch", 0)
    epoch = v_int(epoch, "epoch", 0, 4102444800)
    cmds = [Cmd(["tee", path], stdin="0"), Cmd(["tee", path], stdin=str(epoch))]
    desc = "Disable RTC wake alarm" if epoch == 0 else f"Set RTC wake alarm to epoch {epoch}"
    return Prepared("rtc_wake_set", a, desc, cmds)


@register("cpu_governor_set")
def op_cpu_governor_set(a):
    gov = v_req(a, "governor", 32)
    base = "/sys/devices/system/cpu/cpu0/cpufreq"
    avail = safe_read(f"{base}/scaling_available_governors").split()
    if not avail:
        raise ValidationError("cpufreq governor interface not available")
    if gov not in avail:
        raise ValidationError(f"governor {gov!r} not available (choices: {', '.join(avail)})")
    if have("cpupower"):
        cmds = [Cmd(["cpupower", "frequency-set", "-g", gov])]
    else:
        paths = sorted(glob.glob("/sys/devices/system/cpu/cpu*/cpufreq/scaling_governor"))
        if not paths:
            raise ValidationError("no cpufreq scaling_governor files found")
        cmds = [Cmd(["tee", p], stdin=gov) for p in paths]
    return Prepared("cpu_governor_set", a, f"Set CPU frequency governor to {gov}", cmds)


@register("firmware_refresh")
def op_firmware_refresh(a):
    return Prepared("firmware_refresh", a, "Refresh firmware metadata",
                    [Cmd(["fwupdmgr", "refresh", "--force"])])


@register("firmware_update")
def op_firmware_update(a):
    argv = ["fwupdmgr", "update", "-y"]
    dev = v_opt(a, "device")
    if dev:
        if not re.match(r"^[A-Za-z0-9_.-]+$", dev):
            raise ValidationError("invalid firmware device id")
        argv.append(dev)
    return Prepared("firmware_update", a, f"Install firmware updates {dev or '(all)'}", [Cmd(argv)],
                    rollback_hint="Firmware rollback is device-dependent.")


@register("fstrim")
def op_fstrim(a):
    return Prepared("fstrim", a, "Trim unused blocks on all mounted filesystems",
                    [Cmd(["fstrim", "-av"])])


@register("smart_test")
def op_smart_test(a):
    dev = v_device(v_req(a, "device"))
    test = v_choice(v_opt(a, "test", "short"), ("short", "long", "conveyance", "offline"), "test type")
    argv = ["smartctl", "-t", test, dev]
    return Prepared("smart_test", a, f"Start SMART {test} self-test on {dev}", [Cmd(argv)])


@register("nvme_self_test")
def op_nvme_self_test(a):
    dev = v_device(v_req(a, "device"))
    argv = ["nvme", "device-self-test", dev, "-s", "1"]
    return Prepared("nvme_self_test", a, f"Start NVMe short self-test on {dev}", [Cmd(argv)])
