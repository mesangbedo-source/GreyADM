"""Storage operations: partitions, filesystems, mounts, LVM, MD RAID, LUKS,
ZFS and Btrfs. All commands are built from validated typed arguments."""
from __future__ import annotations

import os
import re

from greyadm.core import storage_safety
from greyadm.core.ops import (Cmd, Ephemeral, FileEdit, Prepared, register)
from greyadm.core.storage_ids import v_diskid
from greyadm.core.util import (
    ValidationError, run, safe_read, v_choice, v_iface, v_int,
    v_mountpoint, v_name, v_no_shell_meta, v_opt, v_req,
)


def _part_path(dev: str, num) -> str:
    """Partition device path for a disk + partition number.

    Resolves symlinks (by-id/by-uuid) to the real node first, so partition
    derivation is always against /dev/<name>; names ending in a digit
    (nvme0n1, mmcblk0, loop0) take a 'p' separator (nvme0n1p1);
    letter-ending names (vda, sdb) do not (vda1, sdb1).
    """
    dev = os.path.realpath(str(dev))
    return f"{dev}p{num}" if dev[-1].isdigit() else f"{dev}{num}"

FSTYPES = ("ext2", "ext3", "ext4", "xfs", "btrfs", "vfat", "ntfs", "ntfs3",
           "f2fs", "jfs", "reiserfs", "swap", "exfat")
MKFS_BINS = {
    "ext2": "mkfs.ext2", "ext3": "mkfs.ext3", "ext4": "mkfs.ext4",
    "xfs": "mkfs.xfs", "btrfs": "mkfs.btrfs", "vfat": "mkfs.vfat",
    "ntfs": "mkfs.ntfs", "ntfs3": "mkfs.ntfs", "f2fs": "mkfs.f2fs",
    "jfs": "mkfs.jfs", "reiserfs": "mkfs.reiserfs", "exfat": "mkfs.exfat",
}
# Label flag per filesystem, verified against the mkfs tooling shipped on
# Fedora 45 (dosfstools 4.2, exfatprogs 1.4.5, f2fs-tools 1.16, xfsprogs
# 7.1, btrfs-progs 7.1, e2fsprogs 1.47, ntfs-3g 2026.2, util-linux 2.42)
# and the Debian 13 baseline (same tool families).  F45-D09: dosfstools
# labels volumes with -n (there is no -L); f2fs-tools uses lowercase -l.
# jfs/reiserfs keep -L (legacy paths, tooling not present on either
# platform to verify against).  exfat is NOT here: openSUSE ships the
# legacy exfat-utils (mkexfatfs, label flag -n) while Fedora/Debian ship
# exfatprogs (-L) — both install a binary named mkfs.exfat, so the flag
# is probed at prepare time (_exfat_label_flag, TW-008).
MKFS_LABEL_FLAGS = {
    "ext2": "-L", "ext3": "-L", "ext4": "-L",
    "xfs": "-L", "btrfs": "-L", "jfs": "-L", "reiserfs": "-L",
    "ntfs": "-L", "ntfs3": "-L",
    "vfat": "-n", "f2fs": "-l",
}


def _exfat_label_flag() -> str:
    """exfat label flag, tool-flavour portable (TW-008): exfatprogs
    labels with -L, openSUSE's legacy exfat-utils (mkexfatfs) with -n.
    Both install a binary named mkfs.exfat, so the flavour is probed
    from read-only version/usage output (no device argument — nothing is
    touched).  Fail-fast when the binary is missing or the flavour is
    unrecognised."""
    rc, out, err = run(["mkfs.exfat", "-V"])
    if rc in (126, 127):
        # util.run sentinels: not found / not executable — fail fast
        # (the error text itself mentions the binary name; content
        # matching alone would misread it as a flavour hit).
        raise ValidationError(
            "mkfs.exfat not available; install exfatprogs or "
            "exfat-utils to label exfat filesystems")
    text = f"{out}\n{err}".lower()
    if rc != 0:
        rc2, out2, err2 = run(["mkfs.exfat"])
        text += f"\n{out2}\n{err2}".lower()
    # mkexfatfs prints its own name even when the usage line shows the
    # mkfs.exfat binary name — check it first.
    if "mkexfatfs" in text:
        return "-n"
    if "mkfs.exfat" in text:
        return "-L"
    raise ValidationError(
        "cannot determine mkfs.exfat flavour (need exfatprogs or "
        "exfat-utils); install one to label exfat filesystems")
# Tools whose mkfs accepts -I ("ignore safety checks"): dosfstools only.
# exfatprogs has no such flag (F45-D09).
MKFS_SAFETY_SKIP_FLAGS = {"vfat"}
ZFS_PROP_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_.:/-]*$")
ZFS_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:/@-]*$")
DEV_OR_ID_RE = re.compile(r"^/dev/[A-Za-z0-9_./:@-]+$")
VDEV_TOKEN_RE = re.compile(
    r"^(mirror|raidz[123]?|draid[123]?|log|cache|spares|special|dedup|"
    r"indirect|file|wwn|/dev/[A-Za-z0-9_./:@-]+|[0-9]+)$")
LUKSPATH_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+/=-]*$")
ABS_PATH_RE = re.compile(r"^/[A-Za-z0-9_./@:+=-]+$")
SUBPATH_RE = re.compile(r"^/[A-Za-z0-9_./@:+=-]*$")


def v_abs_file(path: str, what: str = "path") -> str:
    path = v_opt({"p": path}, "p")
    if not ABS_PATH_RE.match(path) or ".." in path.split("/"):
        raise ValidationError(f"invalid absolute {what}: {path!r}")
    return path


def v_zfs_name(name: str, what: str = "ZFS name") -> str:
    if not name or len(name) > 255 or not ZFS_NAME_RE.match(name):
        raise ValidationError(f"invalid {what}: {name!r}")
    return name


def v_zfs_prop(prop: str) -> str:
    if not prop or not ZFS_PROP_RE.match(prop):
        raise ValidationError(f"invalid property name: {prop!r}")
    return prop


def v_zfs_value(value: str) -> str:
    s = v_opt({"v": value}, "v", default="")
    if len(s) > 256 or any(c in s for c in "\n\r\x00"):
        raise ValidationError("invalid property value")
    return s


def v_prop_dict(props) -> dict:
    if not props:
        return {}
    if not isinstance(props, dict):
        raise ValidationError("properties must be an object")
    out = {}
    for k, v in props.items():
        out[v_zfs_prop(str(k))] = v_zfs_value(str(v))
    return out


def _mounted_targets() -> set[str]:
    out = set()
    for line in safe_read("/proc/mounts").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            out.add(parts[1].replace("\\040", " "))
    return out


def _assert_not_mounted(device: str, what: str = "device") -> None:
    for line in safe_read("/proc/mounts").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == device:
            raise ValidationError(f"refusing to modify mounted {what} {device} (mounted at {parts[1]})")


def _file_with_append(path: str, line: str, header: str = "", description: str = "") -> FileEdit:
    old = safe_read(path)
    lines = old.splitlines()
    if line in [l.strip() for l in lines]:
        new = old if old.endswith("\n") or not old else old + "\n"
    else:
        prefix = old if not old or old.endswith("\n") else old + "\n"
        if not old and header:
            prefix = header.rstrip("\n") + "\n"
        new = prefix + line + "\n"
    return FileEdit(path=path, content=new, mode=0o644, description=description or f"append line to {path}")


def _file_remove_line(path: str, predicate, description: str = "") -> FileEdit:
    old = safe_read(path)
    lines = old.splitlines()
    kept = [l for l in lines if not predicate(l)]
    if len(kept) == len(lines):
        raise ValidationError(f"matching entry not found in {path}")
    new = "\n".join(kept) + ("\n" if kept else "")
    return FileEdit(path=path, content=new, mode=0o644, description=description or f"remove line from {path}")


# ---------------- partitions & filesystems ----------------

@register("partprobe")
def op_partprobe(a):
    dev = v_opt(a, "device")
    if dev:
        v_diskid(dev)
        argv = ["partprobe", dev]
    else:
        argv = ["partprobe"]
    return Prepared("partprobe", a, "Re-read partition tables", [Cmd(argv)])


@register("parted_mklabel", irreversible=True)
def op_parted_mklabel(a):
    dev = v_diskid(v_req(a, "device"))
    label = v_choice(v_req(a, "label"), ("gpt", "msdos", "loop"), "partition table type")
    storage_safety.assert_destructive_safe(dev, "mklabel")
    return Prepared("parted_mklabel", a, f"Create {label} partition table on {dev}",
                    [Cmd(["parted", "-s", dev, "mklabel", label])],
                    irreversible=True, rollback_hint="Partition table cannot be restored without a backup.")


# parted human-format table row: " N  start  end  size  TYPE  fs  flags".
# The type word is anchored after the three size tokens and must not be a
# prefix of a longer token (a partition NAME column value like
# "extended-data" must not match; TW-007 detection).
_MSDOS_TYPE_RE = re.compile(
    r"^\s*\d+\s+\S+\s+\S+\s+\S+\s+(primary|logical|extended)(?![\w-])",
    re.M)


def _msdos_has_extended(dev: str) -> bool:
    """True when the table on dev already holds an extended partition
    (read-only `parted print`, Type column).  parted 3.8 refuses a logical
    mkpart without a pre-existing extended container and no longer
    auto-creates one (TW-007); older parted did.  An unreadable/empty
    table yields False — the mkpart itself then reports honestly."""
    rc, out, _err = run(["parted", "-s", dev, "print"], timeout=15)
    if rc != 0:
        return False
    return any(m.group(1) == "extended" for m in _MSDOS_TYPE_RE.finditer(out))


# Position units accepted by the logical auto-container path (TW-007
# reopen): parted resolves single-letter suffixes in the decimal family
# (kB/MB/... — "2149M" verifiably resolved to the 1MiB-aligned floor of
# 2149000000 bytes) and IEC suffixes exactly (1024-based); "B" is bytes.
# "%" and bare numbers depend on parted's current unit / device size and
# cannot be converted to an exact sector — they fail fast here.
_SECTOR_POS_RE = re.compile(
    r"^([0-9]+(?:\.[0-9]+)?)(B|K|M|G|T|KiB|MiB|GiB|TiB)$", re.I)
_UNIT_SCALE = {"b": 1,
               "k": 1000, "m": 1000 ** 2, "g": 1000 ** 3, "t": 1000 ** 4,
               "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3,
               "tib": 1024 ** 4}


def _logical_start_sector(dev: str, start: str) -> int:
    """Whole-sector position of `start` on dev's logical sector size, for
    the parted_mkpart logical auto-container path (TW-007 reopen).  The
    extended container's first sector holds the EBR, so the logical
    partition must start one sector later; both bounds are emitted as
    sector-exact strings ("Ns") so parted resolves them without its
    'sensible range' sloppiness and the pair stays consistent by
    construction.  Fails fast for units parted cannot resolve exactly."""
    m = _SECTOR_POS_RE.match(start.strip())
    if not m:
        raise ValidationError(
            f"logical partition auto-container needs an exact position "
            f"(B/K/M/G/T/KiB/MiB/GiB/TiB); got {start!r}")
    bytes_ = float(m.group(1)) * _UNIT_SCALE[m.group(2).lower()]
    rc, out, _err = run(["lsblk", "-lb", "-o", "LOG-SEC", dev], timeout=10)
    if rc != 0:
        raise ValidationError(
            f"cannot read the logical sector size of {dev}")
    # lsblk -lb emits a header row and (for a disk) its partitions too;
    # the disk's own LOG-SEC is the first numeric token.
    for tok in out.split():
        if tok.isdigit():
            sec = int(tok)
            break
    else:
        raise ValidationError(
            f"cannot read the logical sector size of {dev}")
    if sec <= 0:
        raise ValidationError(f"invalid logical sector size on {dev}")
    return int(bytes_ // sec)


@register("parted_mkpart")
def op_parted_mkpart(a):
    dev = v_diskid(v_req(a, "device"))
    storage_safety.assert_destructive_safe(dev, "mkpart")
    table = v_choice(v_opt(a, "table", "gpt"), ("gpt", "msdos"), "table type")
    start = v_req(a, "start", 32)
    end = v_req(a, "end", 32)
    for label, val in (("start", start), ("end", end)):
        if not re.match(r"^[0-9]+(?:\.[0-9]+)?(?:B|K|M|G|T|%|KiB|MiB|GiB|TiB)?$", val, re.I):
            raise ValidationError(f"invalid {label}: {val!r}")
    fstype = v_opt(a, "fstype", "ext4")
    if fstype not in ("ext4", "xfs", "btrfs", "fat32", "ntfs", "linux-swap", "ext2", "ext3"):
        raise ValidationError(f"invalid parted filesystem type: {fstype}")
    warnings: list[str] = []
    if table == "gpt":
        name = v_opt(a, "name", "primary") or "primary"
        name = v_no_shell_meta(name)
        if " " in name or ":" in name:
            raise ValidationError("partition name must not contain spaces or ':'")
        argv = ["parted", "-s", "-a", "optimal", dev, "mkpart", name, fstype, start, end]
        actions = [Cmd(argv), Cmd(["partprobe", dev])]
        desc = f"Create {fstype} partition on {dev} ({start}..{end})"
        hint = "Delete the new partition."
    else:
        ptype = v_choice(v_opt(a, "parttype", "primary"),
                         ("primary", "logical", "extended"), "partition type")
        if ptype == "extended":
            # Extended containers never take an fstype token: parted 3.8
            # rejects "mkpart extended ext4 ..." with "Invalid number."
            # (TW-007).  The tokenless form is valid on every parted.
            argv = ["parted", "-s", "-a", "optimal", dev,
                    "mkpart", "extended", start, end]
            actions = [Cmd(argv), Cmd(["partprobe", dev])]
            desc = f"Create extended partition container on {dev} ({start}..{end})"
            hint = "Delete the new partition."
        elif ptype == "logical" and not _msdos_has_extended(dev):
            # parted 3.8 requires the extended container to exist first
            # (TW-007), and the container's FIRST sector holds the EBR: a
            # logical at the container's start sector is rejected ("the
            # closest location we can manage is ... +1 sector" — B
            # retest).  Place the container at the sector-exact start and
            # the logical one sector later; the end string passes through
            # unchanged (the collision is start-only).  Both starts are
            # "Ns" sector-exact strings, so parted resolves them without
            # its decimal 'sensible range' sloppiness and the pair stays
            # consistent by construction.
            sec = _logical_start_sector(dev, start)
            actions = [
                Cmd(["parted", "-s", "-a", "optimal", dev,
                     "mkpart", "extended", f"{sec}s", end]),
                Cmd(["parted", "-s", "-a", "optimal", dev,
                     "mkpart", "logical", fstype, f"{sec + 1}s", end]),
                Cmd(["partprobe", dev]),
            ]
            warnings = [f"No extended partition on {dev}: an extended "
                        f"container (sector {sec}) is created first and "
                        f"the logical partition starts one sector later "
                        f"(sector {sec + 1}) - parted 3.8 requires the "
                        f"container and its first sector holds the EBR. "
                        f"Start converted from {start!r} to sector-exact."]
            desc = (f"Create extended container + {fstype} logical "
                    f"partition on {dev} ({start}..{end})")
            hint = "Delete the new partitions (logical first, then extended)."
        else:
            argv = ["parted", "-s", "-a", "optimal", dev, "mkpart", ptype, fstype, start, end]
            actions = [Cmd(argv), Cmd(["partprobe", dev])]
            desc = f"Create {fstype} partition on {dev} ({start}..{end})"
            hint = "Delete the new partition."
    return Prepared("parted_mkpart", a, desc, actions, warnings=warnings,
                    rollback_hint=hint)


@register("parted_rm", irreversible=True)
def op_parted_rm(a):
    dev = v_diskid(v_req(a, "device"))
    num = v_int(v_req(a, "partition"), "partition number", 1, 128)
    storage_safety.assert_destructive_safe(_part_path(dev, num), "rm")
    return Prepared("parted_rm", a, f"Delete partition {num} on {dev}",
                    [Cmd(["parted", "-s", dev, "rm", str(num)]), Cmd(["partprobe", dev])],
                    irreversible=True, rollback_hint="Data on the partition is lost; restore from backup.")


@register("parted_resizepart")
def op_parted_resizepart(a):
    dev = v_diskid(v_req(a, "device"))
    num = v_int(v_req(a, "partition"), "partition number", 1, 128)
    storage_safety.assert_destructive_safe(_part_path(dev, num), "resizepart")
    end = v_req(a, "end", 32)
    if not re.match(r"^[0-9]+(?:\.[0-9]+)?(?:B|K|M|G|T|%|KiB|MiB|GiB|TiB)?$", end, re.I):
        raise ValidationError(f"invalid end: {end!r}")
    return Prepared("parted_resizepart", a, f"Resize partition {num} on {dev} to end {end}",
                    [Cmd(["parted", "-s", dev, "resizepart", str(num), end]),
                     Cmd(["partprobe", dev])],
                    rollback_hint="Shrinking may lose data; grow back is not always possible.")


@register("parted_set_flag")
def op_parted_set_flag(a):
    dev = v_diskid(v_req(a, "device"))
    num = v_int(v_req(a, "partition"), "partition number", 1, 128)
    storage_safety.assert_destructive_safe(_part_path(dev, num), "set flag")
    flag = v_choice(v_req(a, "flag"), ("boot", "esp", "legacy_boot", "raid", "lvm",
                                       "swap", "hidden", "msftdata", "bios_grub"),
                    "partition flag")
    state = v_choice(v_req(a, "state"), ("on", "off"), "flag state")
    return Prepared("parted_set_flag", a, f"Set {flag}={state} on {dev} partition {num}",
                    [Cmd(["parted", "-s", dev, "set", str(num), flag, state])])


@register("parted_name")
def op_parted_name(a):
    dev = v_diskid(v_req(a, "device"))
    num = v_int(v_req(a, "partition"), "partition number", 1, 128)
    name = v_no_shell_meta(v_req(a, "name", 64))
    if " " in name or ":" in name:
        raise ValidationError("partition name must not contain spaces or ':'")
    return Prepared("parted_name", a, f"Name partition {num} on {dev} as {name!r}",
                    [Cmd(["parted", "-s", dev, "name", str(num), name])])


@register("wipefs", irreversible=True)
def op_wipefs(a):
    dev = v_diskid(v_req(a, "device"))
    storage_safety.assert_destructive_safe(dev, "wipefs")
    return Prepared("wipefs", a, f"Erase filesystem signatures on {dev}",
                    [Cmd(["wipefs", "-a", dev])], irreversible=True,
                    rollback_hint="Signatures are destroyed; filesystem may be unrecoverable.")


@register("mkfs", irreversible=True)
def op_mkfs(a):
    dev = v_diskid(v_req(a, "device"))
    fstype = v_choice(v_req(a, "fstype"), FSTYPES, "filesystem type")
    storage_safety.assert_destructive_safe(dev, "mkfs")
    label = v_opt(a, "label", "", 32)
    if label and not re.match(r"^[A-Za-z0-9_.-]+$", label):
        raise ValidationError(f"invalid filesystem label: {label!r}")
    if fstype == "swap":
        argv = ["mkswap"]
        if label:
            argv += ["-L", label]
        argv.append(dev)
    else:
        binary = MKFS_BINS[fstype]
        argv = [binary]
        if fstype.startswith("ext"):
            argv += ["-F"]
        if fstype in ("xfs", "btrfs") and a.get("force"):
            argv.append("-f")
        if fstype in MKFS_SAFETY_SKIP_FLAGS:
            argv.append("-I")
        if label:
            if fstype == "exfat":
                argv += [_exfat_label_flag(), label]
            else:
                argv += [MKFS_LABEL_FLAGS[fstype], label]
        argv.append(dev)
    return Prepared("mkfs", a, f"Create {fstype} filesystem on {dev}" + (f" label={label}" if label else ""),
                    [Cmd(argv)], irreversible=True,
                    rollback_hint="Existing filesystem on this device will be destroyed.")


@register("fs_resize")
def op_fs_resize(a):
    dev = v_diskid(v_req(a, "device"))
    fstype = v_choice(v_req(a, "fstype"), FSTYPES, "filesystem type")
    mp = v_opt(a, "mountpoint")
    if fstype.startswith("ext"):
        argv = ["resize2fs", dev]
    elif fstype == "btrfs":
        mp = v_mountpoint(v_req({"mp": mp or ""}, "mp"))
        size = v_opt(a, "size", "max")
        if not re.match(r"^(max|[0-9]+(?:\.[0-9]+)?[KMGT]?)$", size):
            raise ValidationError(f"invalid btrfs size: {size!r}")
        argv = ["btrfs", "filesystem", "resize", size, mp]
    elif fstype == "xfs":
        mp = v_mountpoint(v_req({"mp": mp or ""}, "mp"))
        argv = ["xfs_growfs", mp]
    else:
        raise ValidationError(f"resize not supported for {fstype}")
    return Prepared("fs_resize", a, f"Grow {fstype} filesystem {dev}",
                    [Cmd(argv)], rollback_hint="Filesystem grow is not reversed automatically.")


@register("mount")
def op_mount(a):
    source = v_req(a, "source")
    if source.startswith("/dev/"):
        v_diskid(source)
    elif not re.match(r"^(UUID|PARTUUID|LABEL|PARTLABEL)=[A-Za-z0-9_.:+-]+$", source):
        raise ValidationError(f"invalid mount source: {source!r}")
    target = v_mountpoint(v_req(a, "target"))
    argv = ["mount"]
    fstype = v_opt(a, "fstype")
    if fstype:
        argv += ["-t", v_choice(fstype, FSTYPES + ("auto", "nfs", "cifs"), "fstype")]
    opts = v_opt(a, "options")
    if opts:
        if not re.match(r"^[A-Za-z0-9_.,=:/-]+$", opts):
            raise ValidationError(f"invalid mount options: {opts!r}")
        argv += ["-o", opts]
    argv += [source, target]
    prep = Prepared("mount", a, f"Mount {source} at {target}", [Cmd(argv)],
                    rollback_hint=f"umount {target}")
    if not os.path.isdir(target):
        prep.mkdirs.append(target)
    return prep


@register("umount")
def op_umount(a):
    target = a.get("target") or a.get("source") or ""
    if str(target).startswith("/dev/"):
        v_diskid(target)
    else:
        v_mountpoint(str(target))
    argv = ["umount"]
    if a.get("lazy"):
        argv.append("-l")
    argv.append(target)
    return Prepared("umount", a, f"Unmount {target}", [Cmd(argv)])


@register("swapon")
def op_swapon(a):
    dev = v_diskid(v_req(a, "device"))
    return Prepared("swapon", a, f"Enable swap on {dev}", [Cmd(["swapon", dev])])


@register("swapoff")
def op_swapoff(a):
    dev = v_diskid(v_req(a, "device"))
    return Prepared("swapoff", a, f"Disable swap on {dev}", [Cmd(["swapoff", dev])])


@register("fstab_add")
def op_fstab_add(a):
    dev = v_req(a, "device")
    if dev.startswith("/dev/"):
        v_diskid(dev)
    elif not re.match(r"^(UUID|PARTUUID|LABEL|PARTLABEL)=[A-Za-z0-9_.:+-]+$", dev):
        raise ValidationError(f"invalid device spec: {dev!r}")
    mp = v_req(a, "mountpoint")
    if mp != "swap":
        v_mountpoint(mp)
    fstype = v_choice(v_req(a, "fstype"), FSTYPES + ("auto", "none"), "fstype")
    opts = v_opt(a, "options", "defaults")
    if not re.match(r"^[A-Za-z0-9_.,=:-]+$", opts):
        raise ValidationError(f"invalid options: {opts!r}")
    dump = v_int(v_opt(a, "dump", "0"), "dump", 0, 1)
    pas = v_int(v_opt(a, "pass", "0" if mp == "swap" else "2"), "pass", 0, 2)
    line = f"{dev} {mp} {fstype} {opts} {dump} {pas}"
    old = safe_read("/etc/fstab")
    for l in old.splitlines():
        s = l.strip()
        if not s or s.startswith("#"):
            continue
        f = s.split()
        if len(f) >= 2 and f[1] == mp:
            raise ValidationError(f"/etc/fstab already has an entry for {mp}")
    edit = _file_with_append("/etc/fstab", line, "# Added by greyadm", f"add {mp} to /etc/fstab")
    return Prepared("fstab_add", a, f"Add persistent mount entry for {mp}", [edit],
                    rollback_hint=f"Remove {mp} entry from /etc/fstab")


@register("fstab_remove")
def op_fstab_remove(a):
    mp = a.get("mountpoint") or ""
    dev = a.get("device") or ""
    if mp and mp != "swap":
        v_mountpoint(mp)
    if not mp and not dev:
        raise ValidationError("mountpoint or device required")
    def pred(line):
        s = line.strip()
        if not s or s.startswith("#"):
            return False
        f = s.split()
        if len(f) < 2:
            return False
        return (mp and f[1] == mp) or (dev and f[0] == dev)
    edit = _file_remove_line("/etc/fstab", pred, "remove /etc/fstab entry")
    return Prepared("fstab_remove", a, f"Remove /etc/fstab entry ({mp or dev})", [edit])


@register("crypttab_add")
def op_crypttab_add(a):
    name = v_name(v_req(a, "name"), "mapper name")
    dev = v_req(a, "device")
    if dev.startswith("/dev/"):
        v_diskid(dev)
    elif not re.match(r"^(UUID|PARTUUID|LABEL)=[A-Za-z0-9_.:+-]+$", dev):
        raise ValidationError(f"invalid device spec: {dev!r}")
    keyfile = v_opt(a, "keyfile", "none")
    if keyfile != "none":
        v_abs_file(keyfile, "keyfile")
    opts = v_opt(a, "options", "luks")
    if not re.match(r"^[A-Za-z0-9_.,=:-]+$", opts):
        raise ValidationError("invalid crypttab options")
    line = f"{name} {dev} {keyfile} {opts}"
    edit = _file_with_append("/etc/crypttab", line, "# Added by greyadm", "add /etc/crypttab entry")
    return Prepared("crypttab_add", a, f"Add crypttab entry for {name}", [edit])


@register("crypttab_remove")
def op_crypttab_remove(a):
    name = v_name(v_req(a, "name"), "mapper name")
    def pred(line):
        s = line.strip()
        return bool(s) and not s.startswith("#") and s.split()[0] == name
    edit = _file_remove_line("/etc/crypttab", pred, "remove /etc/crypttab entry")
    return Prepared("crypttab_remove", a, f"Remove crypttab entry for {name}", [edit])


# ---------------- LVM ----------------

def _vg(name):
    return v_name(v_req({"n": name}, "n"), "volume group")


def _lv_path(a):
    path = v_req(a, "lv")
    if path.startswith("/dev/"):
        v_diskid(path)
        return path
    if "/" not in path:
        raise ValidationError("LV must be vg/lv or /dev/...")
    vg, lv = path.split("/", 1)
    return f"{_vg(vg)}/{_lv_pathname(lv)}"


def _lv_pathname(name):
    if not name or not re.match(r"^[A-Za-z0-9_.+-]+$", name):
        raise ValidationError(f"invalid LV name: {name!r}")
    return name


@register("pvcreate")
def op_pvcreate(a):
    dev = v_diskid(v_req(a, "device"))
    storage_safety.assert_destructive_safe(dev, "pvcreate")
    return Prepared("pvcreate", a, f"Initialize {dev} as LVM physical volume",
                    [Cmd(["pvcreate", dev])], irreversible=True,
                    rollback_hint="pvremove restores PV metadata only; data is lost.")


@register("vgcreate")
def op_vgcreate(a):
    vg = _vg(v_req(a, "vg"))
    devs = a.get("devices")
    if isinstance(devs, str):
        devs = [d for d in devs.split() if d]
    if not isinstance(devs, list) or not devs:
        raise ValidationError("at least one PV device required")
    devs = [v_diskid(str(d)) for d in devs]
    return Prepared("vgcreate", a, f"Create volume group {vg} on {', '.join(devs)}",
                    [Cmd(["vgcreate", vg] + devs)], rollback_hint=f"vgremove {vg}")


@register("lvcreate")
def op_lvcreate(a):
    vg = _vg(v_req(a, "vg"))
    name = _lv_pathname(v_req(a, "name"))
    size = v_opt(a, "size", "")
    ltype = v_choice(v_opt(a, "type", "linear"),
                     ("linear", "thin-pool", "thin-volume", "snapshot", "raid1", "raid0", "raid10"),
                     "LV type")
    if ltype == "snapshot":
        origin = _lv_pathname(v_req(a, "origin"))
        if not re.match(r"^[0-9]+(?:\.[0-9]+)?[KMGTP]?$", size):
            raise ValidationError("snapshot size required (e.g. 10G)")
        argv = ["lvcreate", "-s", "-n", name, "-L", size, f"{vg}/{origin}"]
    elif ltype == "thin-pool":
        if not re.match(r"^[0-9]+(?:\.[0-9]+)?[KMGTP]?$", size):
            raise ValidationError("thin pool size required (e.g. 100G)")
        argv = ["lvcreate", "--type", "thin-pool", "-n", name, "-L", size, vg]
    elif ltype == "thin-volume":
        pool = _lv_pathname(v_req(a, "pool"))
        if not re.match(r"^[0-9]+(?:\.[0-9]+)?[KMGTP]?$", size):
            raise ValidationError("virtual size required (e.g. 50G)")
        argv = ["lvcreate", "--type", "thin", "-n", name, "-V", size, "--thinpool",
                f"{vg}/{pool}"]
    else:
        if not re.match(r"^([0-9]+(?:\.[0-9]+)?[KMGTP]?|[0-9]+%FREE|[0-9]+%VG)$", size):
            raise ValidationError("size required (e.g. 10G, 100%FREE)")
        argv = ["lvcreate", "-n", name, "-L", size]
        if ltype != "linear":
            argv += ["--type", ltype]
        if a.get("mirrors"):
            argv += ["-m", str(v_int(a["mirrors"], "mirrors", 1, 4))]
        argv.append(vg)
    return Prepared("lvcreate", a, f"Create logical volume {vg}/{name}",
                    [Cmd(argv)], rollback_hint=f"lvremove {vg}/{name}")


@register("lvremove", irreversible=True)
def op_lvremove(a):
    lv = _lv_path(a)
    return Prepared("lvremove", a, f"Delete logical volume {lv}",
                    [Cmd(["lvremove", "-f", lv])], irreversible=True,
                    rollback_hint="LV contents are destroyed.")


@register("lvextend")
def op_lvextend(a):
    lv = _lv_path(a)
    size = v_req(a, "size")
    if not re.match(r"^\+?([0-9]+(?:\.[0-9]+)?[KMGTP]?|[0-9]+%FREE|[0-9]+%VG)$", size):
        raise ValidationError("size required (e.g. +10G or 100%FREE)")
    argv = ["lvextend", "-L", size, lv]
    if a.get("resizefs", True):
        argv.append("-r")
    return Prepared("lvextend", a, f"Extend {lv} by {size}", [Cmd(argv)])


@register("lvreduce", irreversible=True)
def op_lvreduce(a):
    lv = _lv_path(a)
    size = v_req(a, "size")
    if not re.match(r"^([0-9]+(?:\.[0-9]+)?[KMGTP]?)$", size):
        raise ValidationError("new size required (e.g. 20G)")
    argv = ["lvreduce", "-f", "-L", size, lv]
    if a.get("resizefs", True):
        argv.append("-r")
    return Prepared("lvreduce", a, f"Shrink {lv} to {size}", [Cmd(argv)],
                    irreversible=True, rollback_hint="Data outside the new size is lost.")


@register("lv_rename")
def op_lv_rename(a):
    vg = _vg(v_req(a, "vg"))
    old = _lv_pathname(v_req(a, "name"))
    new = _lv_pathname(v_req(a, "new_name"))
    return Prepared("lv_rename", a, f"Rename {vg}/{old} to {new}",
                    [Cmd(["lvrename", vg, old, new])])


@register("lvchange")
def op_lvchange(a):
    lv = _lv_path(a)
    action = v_choice(v_req(a, "action"), ("activate", "deactivate", "refresh", "merge"),
                      "action")
    argv = ["lvchange"]
    if action == "activate":
        argv += ["-ay", lv]
    elif action == "deactivate":
        argv += ["-an", lv]
    elif action == "refresh":
        argv += ["--refresh", lv]
    else:
        argv += ["--merge", lv]
    return Prepared("lvchange", a, f"LVM {action} {lv}", [Cmd(argv)])


@register("vgextend")
def op_vgextend(a):
    vg = _vg(v_req(a, "vg"))
    devs = a.get("devices")
    if isinstance(devs, str):
        devs = devs.split()
    if not isinstance(devs, list) or not devs:
        raise ValidationError("device list required")
    devs = [v_diskid(str(d)) for d in devs]
    return Prepared("vgextend", a, f"Extend VG {vg} with {', '.join(devs)}",
                    [Cmd(["vgextend", vg] + devs)])


@register("vgremove", irreversible=True)
def op_vgremove(a):
    vg = _vg(v_req(a, "vg"))
    return Prepared("vgremove", a, f"Remove volume group {vg}",
                    [Cmd(["vgremove", "-f", vg])], irreversible=True)


@register("pvremove", irreversible=True)
def op_pvremove(a):
    dev = v_diskid(v_req(a, "device"))
    return Prepared("pvremove", a, f"Remove PV label from {dev}",
                    [Cmd(["pvremove", "-ff", "-y", dev])], irreversible=True)


# ---------------- MD RAID ----------------

MD_LEVELS = ("linear", "raid0", "raid1", "raid4", "raid5", "raid6", "raid10")


@register("mdadm_create", irreversible=True)
def op_mdadm_create(a):
    dev = v_diskid(v_req(a, "device"))
    level = v_choice(v_req(a, "level"), MD_LEVELS, "RAID level")
    n = v_int(v_req(a, "raid_devices"), "raid device count", 1, 64)
    members = a.get("devices")
    if isinstance(members, str):
        members = members.split()
    if not isinstance(members, list) or len(members) < n:
        raise ValidationError("member list must contain at least raid_devices entries")
    members = [v_diskid(str(d)) for d in members]
    for m in members:
        storage_safety.assert_destructive_safe(m, "mdadm create")
    argv = ["mdadm", "--create", dev, "--run", f"--level={level}", f"--raid-devices={n}"]
    if a.get("metadata"):
        meta = v_choice(str(a["metadata"]), ("0.90", "1.0", "1.1", "1.2", "default"), "metadata")
        if meta != "default":
            argv.append(f"--metadata={meta}")
    sparing = a.get("spare_devices") or []
    if isinstance(sparing, str):
        sparing = sparing.split()
    if sparing:
        argv += [f"--spare-devices={len(sparing)}"]
    argv += members + [v_diskid(str(s)) for s in sparing]
    return Prepared("mdadm_create", a, f"Create {level} array {dev}", [Cmd(argv)],
                    irreversible=True, rollback_hint=f"mdadm --stop {dev}")


@register("mdadm_stop")
def op_mdadm_stop(a):
    dev = v_diskid(v_req(a, "device"))
    return Prepared("mdadm_stop", a, f"Stop MD array {dev}", [Cmd(["mdadm", "--stop", dev])])


@register("mdadm_assemble")
def op_mdadm_assemble(a):
    dev = v_opt(a, "device")
    argv = ["mdadm", "--assemble"]
    if dev:
        v_diskid(dev)
        argv.append(dev)
    scan = a.get("scan", True)
    if scan:
        argv.append("--scan")
    return Prepared("mdadm_assemble", a, f"Assemble MD array {dev or '(scan)'}", [Cmd(argv)])


@register("mdadm_add")
def op_mdadm_add(a):
    dev = v_diskid(v_req(a, "device"))
    member = v_diskid(v_req(a, "member"))
    return Prepared("mdadm_add", a, f"Add {member} to {dev}",
                    [Cmd(["mdadm", "--add", dev, member])])


@register("mdadm_fail")
def op_mdadm_fail(a):
    dev = v_diskid(v_req(a, "device"))
    member = v_diskid(v_req(a, "member"))
    return Prepared("mdadm_fail", a, f"Mark {member} failed in {dev}",
                    [Cmd(["mdadm", "--fail", dev, member])])


@register("mdadm_remove")
def op_mdadm_remove(a):
    dev = v_diskid(v_req(a, "device"))
    member = v_diskid(v_req(a, "member"))
    return Prepared("mdadm_remove", a, f"Remove {member} from {dev}",
                    [Cmd(["mdadm", "--remove", dev, member])])


@register("mdadm_replace")
def op_mdadm_replace(a):
    """Replace a member of an MD array: fail -> remove -> add.

    mdadm 4.4 `--replace` semantics do not fit a generic swap: it marks
    EXISTING members for replacement, the `--with` device must already be
    a spare in the array, and a FAILED member is "not active" so it cannot
    be marked — and mdadm marks the old device before it fails on an
    unusable replacement, leaving an indeterminate state (transient EBUSY
    on a subsequent remove).  The canonical, natively verified flow is
    fail -> remove -> add: the old member leaves the array, the new
    device is added and rebuilds as a promoted spare.  PRECONDITION:
    `old` must be an ACTIVE member — `--fail` refuses an already-failed
    device; for that case use mdadm_remove + mdadm_add.

    Same-disk members are supported (single-disk multi-partition RAID,
    QA-D8): the removed member is passed as `member_sibling`, so the
    guard waives the MD-member-parent-disk protection for the sibling
    partition — OS disks, mounted/swap targets and whole-disk ops stay
    refused.

    The `--remove` step carries a bounded EBUSY retry (QA-D8 addendum):
    the kernel's fail→remove transition is racy (intermittent transient
    "Device or resource busy", quantified by QA); the step retries a few
    times ~1 s apart on that condition ONLY — every other error fails
    immediately and is never masked."""
    dev = v_diskid(v_req(a, "device"))
    old = v_diskid(v_req(a, "old"))
    new = v_diskid(v_req(a, "new"))
    if old == new:
        raise ValidationError("old and new device must differ")
    storage_safety.assert_destructive_safe(new, "mdadm replace",
                                           member_sibling=old)
    return Prepared("mdadm_replace", a,
                    f"Replace member {old} of {dev} with {new} "
                    f"(fail -> remove -> add, rebuilds)",
                    [Cmd(["mdadm", "--fail", dev, old]),
                     Cmd(["mdadm", "--remove", dev, old],
                         retry_busy=3, retry_delay=1.0),
                     Cmd(["mdadm", "--add", dev, new])],
                    warnings=["Removes a member from the array; on "
                              "non-redundant levels (linear, raid0) that "
                              "destroys the array."],
                    rollback_hint=f"mdadm --add {dev} {old} re-adds the old "
                              f"member (it rebuilds from the array).")


@register("mdadm_grow")
def op_mdadm_grow(a):
    dev = v_diskid(v_req(a, "device"))
    n = v_int(v_req(a, "raid_devices"), "raid device count", 1, 64)
    argv = ["mdadm", "--grow", dev, f"--raid-devices={n}"]
    devs = a.get("devices")
    if isinstance(devs, str):
        devs = devs.split()
    if devs:
        argv += [v_diskid(str(d)) for d in devs]
    return Prepared("mdadm_grow", a, f"Grow {dev} to {n} devices", [Cmd(argv)])


@register("mdadm_zero_superblock", irreversible=True)
def op_mdadm_zero(a):
    dev = v_diskid(v_req(a, "device"))
    storage_safety.assert_destructive_safe(dev, "zero-superblock")
    return Prepared("mdadm_zero_superblock", a, f"Erase MD superblock on {dev}",
                    [Cmd(["mdadm", "--zero-superblock", dev])], irreversible=True)


# ---------------- LUKS ----------------

def _luks_secret(a, key="passphrase"):
    s = a.get(key)
    if not isinstance(s, str) or not s:
        raise ValidationError(f"{key} is required")
    return s


@register("luks_format", irreversible=True, secret_keys=("passphrase",))
def op_luks_format(a):
    dev = v_diskid(v_req(a, "device"))
    storage_safety.assert_destructive_safe(dev, "luksFormat")
    ver = v_choice(v_opt(a, "luks_version", "luks2"), ("luks1", "luks2"), "LUKS version")
    pw = _luks_secret(a)
    argv = ["cryptsetup", "luksFormat", "--batch-mode", "--type", ver, "--key-file", "-"]
    if a.get("cipher"):
        cipher = v_no_shell_meta(str(a["cipher"]))
        if not re.match(r"^[a-z0-9-]+$", cipher):
            raise ValidationError("invalid cipher")
        argv += ["--cipher", cipher]
    argv.append(dev)
    return Prepared("luks_format", a, f"Format {dev} as {ver} encrypted volume",
                    [Cmd(argv, stdin=pw)], irreversible=True,
                    rollback_hint="Existing data on the device is destroyed.")


@register("luks_open", secret_keys=("passphrase",))
def op_luks_open(a):
    dev = v_diskid(v_req(a, "device"))
    name = v_name(v_req(a, "name"), "mapper name")
    pw = a.get("passphrase")
    argv = ["cryptsetup", "open"]
    if pw:
        argv += ["--key-file", "-"]
        cmd = Cmd(argv + [dev, name], stdin=str(pw))
    else:
        keyfile = v_abs_file(v_req(a, "keyfile"), "keyfile")
        cmd = Cmd(argv + ["--key-file", keyfile, dev, name])
    return Prepared("luks_open", a, f"Unlock {dev} as /dev/mapper/{name}", [cmd],
                    rollback_hint=f"cryptsetup close {name}")


@register("luks_close")
def op_luks_close(a):
    name = v_name(v_req(a, "name"), "mapper name")
    return Prepared("luks_close", a, f"Lock mapper {name}", [Cmd(["cryptsetup", "close", name])])


def _secret_ephemeral(name: str, value: str, base="/run/greyadm-keys") -> Ephemeral:
    return Ephemeral(path=f"{base}/{name}", content=value, mode=0o600)


@register("luks_addkey", secret_keys=("passphrase", "new_passphrase"))
def op_luks_addkey(a):
    dev = v_diskid(v_req(a, "device"))
    old = _luks_secret(a, "passphrase")
    new = _luks_secret(a, "new_passphrase")
    ep_old = _secret_ephemeral("old.key", old)
    ep_new = _secret_ephemeral("new.key", new)
    argv = ["cryptsetup", "luksAddKey", dev, ep_new.path, "--key-file", ep_old.path]
    if a.get("keyslot"):
        argv += ["--key-slot", str(v_int(a["keyslot"], "keyslot", 0, 31))]
    prep = Prepared("luks_addkey", a, f"Add a passphrase/key to {dev}", [Cmd(argv)])
    prep.ephemeral = [ep_old, ep_new]
    return prep


@register("luks_removekey", irreversible=True, secret_keys=("passphrase",))
def op_luks_removekey(a):
    dev = v_diskid(v_req(a, "device"))
    slot = v_int(v_req(a, "keyslot"), "keyslot", 0, 31)
    old = _luks_secret(a, "passphrase")
    ep = _secret_ephemeral("remove.key", old)
    argv = ["cryptsetup", "luksKillSlot", "--batch-mode", "--key-file", ep.path, dev, str(slot)]
    prep = Prepared("luks_removekey", a, f"Remove keyslot {slot} from {dev}",
                    [Cmd(argv)], irreversible=True,
                    rollback_hint="A removed keyslot cannot be restored without its key/header backup.")
    prep.ephemeral = [ep]
    return prep


@register("luks_changekey", secret_keys=("passphrase", "new_passphrase"))
def op_luks_changekey(a):
    dev = v_diskid(v_req(a, "device"))
    old = _luks_secret(a, "passphrase")
    new = _luks_secret(a, "new_passphrase")
    ep_old = _secret_ephemeral("change-old.key", old)
    ep_new = _secret_ephemeral("change-new.key", new)
    argv = ["cryptsetup", "luksChangeKey", dev, ep_new.path, "--key-file", ep_old.path]
    if a.get("keyslot"):
        argv += ["--key-slot", str(v_int(a["keyslot"], "keyslot", 0, 31))]
    prep = Prepared("luks_changekey", a, f"Change passphrase for {dev}", [Cmd(argv)])
    prep.ephemeral = [ep_old, ep_new]
    return prep


@register("luks_header_backup")
def op_luks_header_backup(a):
    dev = v_diskid(v_req(a, "device"))
    dest = v_abs_file(v_req(a, "destination"), "backup destination")
    return Prepared("luks_header_backup", a, f"Back up LUKS header of {dev} to {dest}",
                    [Cmd(["cryptsetup", "luksHeaderBackup", dev,
                          "--header-backup-file", dest])],
                    rollback_hint="Header backup is a sensitive secret; store encrypted.")


@register("luks_header_restore", irreversible=True)
def op_luks_header_restore(a):
    dev = v_diskid(v_req(a, "device"))
    src = v_abs_file(v_req(a, "source"), "header backup")
    if not os.path.exists(src):
        raise ValidationError(f"header backup not found: {src}")
    return Prepared("luks_header_restore", a, f"Restore LUKS header of {dev} from {src}",
                    [Cmd(["cryptsetup", "luksHeaderRestore", "--batch-mode", dev,
                          "--header-backup-file", src])],
                    irreversible=True, rollback_hint="Current header is overwritten.")


# ---------------- Zoned / SMR ----------------

@register("zoned_report", mutates=False)
def op_zoned_report(a):
    """Read-only: dump zone state of a zoned block device
    (`blkzone report`).  Output is parsed by greyadm.core.zoned."""
    dev = v_diskid(v_req(a, "device"))
    return Prepared("zoned_report", a, f"Report zones of {dev}",
                    [Cmd(["blkzone", "report", dev])])


@register("zoned_reset", irreversible=True)
def op_zoned_reset(a):
    """Reset a sector range of a zoned device (`blkzone reset`).

    Resetting discards everything written to the affected zones — the
    device passes the OS-disk/in-use safety guard first."""
    dev = v_diskid(v_req(a, "device"))
    storage_safety.assert_destructive_safe(dev, "zoned reset")
    start = v_int(a.get("start", 0), "start sector", 0)
    length = v_int(v_req(a, "length"), "length in sectors", 1)
    argv = ["blkzone", "reset"]
    if start:
        argv += ["--offset", str(start)]
    argv += ["--length", str(length), dev]
    return Prepared("zoned_reset", a,
                    f"Reset {length} sectors of {dev} from sector {start}",
                    [Cmd(argv)], irreversible=True,
                    rollback_hint="Reset discards data written to the reset zones.")


# ---------------- Disk health (SMART / bad blocks) ----------------

SMART_SELFTESTS = ("short", "long", "conveyance", "abort")


@register("smart_info", mutates=False)
def op_smart_info(a):
    """Read-only: `smartctl -i` identity/capabilities for a device.

    Devices that do not expose SMART (common for virtual disks) make
    smartctl exit non-zero with its own explanation — that message is
    passed through unchanged; health data is never fabricated."""
    dev = v_diskid(v_req(a, "device"))
    return Prepared("smart_info", a, f"SMART identify {dev}",
                    [Cmd(["smartctl", "-i", dev])])


@register("smart_health", mutates=False)
def op_smart_health(a):
    """Read-only: `smartctl -H` health assessment."""
    dev = v_diskid(v_req(a, "device"))
    return Prepared("smart_health", a, f"SMART health {dev}",
                    [Cmd(["smartctl", "-H", dev])])


@register("smart_selftest")
def op_smart_selftest(a):
    """Start/abort a device self-test (`smartctl -t <type>` / `-X`)."""
    dev = v_diskid(v_req(a, "device"))
    action = v_choice(v_req(a, "action"), SMART_SELFTESTS, "selftest action")
    argv = ["smartctl", "-X", dev] if action == "abort" \
        else ["smartctl", "-t", action, dev]
    return Prepared("smart_selftest", a,
                    f"{'Abort' if action == 'abort' else 'Start ' + action} "
                    f"self-test on {dev}", [Cmd(argv)])


@register("badblocks_scan")
def op_badblocks_scan(a):
    """Read-only surface scan for bad blocks (`badblocks -v`).

    Read-only: safe for mounted devices, but the guard still refuses
    in-use targets so the mode cannot silently change."""
    dev = v_diskid(v_req(a, "device"))
    storage_safety.assert_destructive_safe(dev, "badblocks scan")
    return Prepared("badblocks_scan", a, f"Scan {dev} for bad blocks",
                    [Cmd(["badblocks", "-v", dev])])


@register("badblocks_write_test", irreversible=True)
def op_badblocks_write_test(a):
    """Destructive write-pattern test (`badblocks -w`) — overwrites the
    device; guarded and double-confirmed."""
    dev = v_diskid(v_req(a, "device"))
    storage_safety.assert_destructive_safe(dev, "badblocks write test")
    return Prepared("badblocks_write_test", a,
                    f"Write-test {dev} for bad blocks (destroys data)",
                    [Cmd(["badblocks", "-w", "-v", dev])], irreversible=True,
                    rollback_hint="All data on the device is overwritten.")


@register("storage_perf", mutates=False)
def op_storage_perf(a):
    """Read-only per-device I/O statistics (`iostat -x`, sysstat).

    Runs `interval` seconds apart, `count` reports.  The first report is
    since boot; later ones are interval deltas — the UI shows the last."""
    interval = v_int(v_opt(a, "interval", 2), "interval seconds", 1, 60)
    count = v_int(v_opt(a, "count", 3), "report count", 2, 10)
    return Prepared("storage_perf", a,
                    f"Sample device I/O ({count} reports, {interval}s apart)",
                    [Cmd(["iostat", "-x", str(interval), str(count)])])


# ---------------- ZFS ----------------

@register("zpool_create", irreversible=True)
def op_zpool_create(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    vdevs = a.get("vdevs")
    if isinstance(vdevs, str):
        vdevs = vdevs.split()
    if not isinstance(vdevs, list) or not vdevs:
        raise ValidationError("vdev specification required")
    for t in vdevs:
        t = str(t)
        if not VDEV_TOKEN_RE.match(t):
            raise ValidationError(f"invalid vdev token: {t!r}")
        if t.startswith("/dev/"):
            v_diskid(t)
    props = v_prop_dict(a.get("properties"))
    argv = ["zpool", "create"]
    for k, v in props.items():
        argv += ["-o", f"{k}={v}"]
    argv.append(pool)
    argv += [str(t) for t in vdevs]
    return Prepared("zpool_create", a, f"Create ZFS pool {pool}",
                    [Cmd(argv)], irreversible=True,
                    rollback_hint=f"zpool destroy {pool} destroys the pool and data.")


@register("zpool_destroy", irreversible=True)
def op_zpool_destroy(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    if v_req(a, "confirm_name") != pool:
        raise ValidationError("confirm_name must exactly match the pool name")
    return Prepared("zpool_destroy", a, f"Destroy ZFS pool {pool}",
                    [Cmd(["zpool", "destroy", pool])], irreversible=True,
                    rollback_hint="Pool data is destroyed; import may be possible after re-create only if not overwritten.")


@register("zpool_scrub")
def op_zpool_scrub(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    action = v_choice(v_opt(a, "action", "start"), ("start", "stop", "pause", "status"), "action")
    if action == "status":
        return Prepared("zpool_scrub", a, f"ZFS scrub status on {pool}",
                        [Cmd(["zpool", "scrub", "-s", pool])])
    flag = {"start": [], "stop": ["-s"], "pause": ["-p"]}[action]
    return Prepared("zpool_scrub", a, f"ZFS scrub {action} on {pool}",
                    [Cmd(["zpool", "scrub"] + flag + [pool])])


@register("zpool_import")
def op_zpool_import(a):
    pool = v_opt(a, "pool")
    argv = ["zpool", "import"]
    if pool:
        argv.append(v_zfs_name(pool, "pool name"))
    if a.get("no_mount"):
        argv.append("-N")
    if not pool:
        argv.append("-a")
    return Prepared("zpool_import", a, f"Import ZFS pool {pool or '(all)'}", [Cmd(argv)])


@register("zpool_export")
def op_zpool_export(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    argv = ["zpool", "export", pool]
    if a.get("force"):
        argv.insert(2, "-f")
    return Prepared("zpool_export", a, f"Export ZFS pool {pool}", [Cmd(argv)])


@register("zpool_replace")
def op_zpool_replace(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    old = v_opt(a, "old")
    new = v_diskid(v_req(a, "new"))
    argv = ["zpool", "replace"]
    if a.get("force"):
        argv.append("-f")
    if old:
        argv += [pool, old, new]
    else:
        argv += [pool, new]
    return Prepared("zpool_replace", a, f"Replace device in {pool} with {new}", [Cmd(argv)])


@register("zpool_add")
def op_zpool_add(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    vdevs = a.get("vdevs")
    if isinstance(vdevs, str):
        vdevs = vdevs.split()
    if not isinstance(vdevs, list) or not vdevs:
        raise ValidationError("vdev list required")
    for t in vdevs:
        t = str(t)
        if not VDEV_TOKEN_RE.match(t):
            raise ValidationError(f"invalid vdev token: {t!r}")
        if t.startswith("/dev/"):
            v_diskid(t)
    argv = ["zpool", "add"] + (["-f"] if a.get("force") else []) + [pool] + [str(t) for t in vdevs]
    return Prepared("zpool_add", a, f"Add vdev(s) to {pool}", [Cmd(argv)])


@register("zpool_attach")
def op_zpool_attach(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    old = v_diskid(v_req(a, "old"))
    new = v_diskid(v_req(a, "new"))
    argv = ["zpool", "attach"] + (["-f"] if a.get("force") else []) + [pool, old, new]
    return Prepared("zpool_attach", a, f"Attach {new} to {old} in {pool}", [Cmd(argv)])


@register("zpool_detach")
def op_zpool_detach(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    dev = v_diskid(v_req(a, "device"))
    return Prepared("zpool_detach", a, f"Detach {dev} from {pool}",
                    [Cmd(["zpool", "detach", pool, dev])])


@register("zpool_remove")
def op_zpool_remove(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    dev = v_diskid(v_req(a, "device"))
    return Prepared("zpool_remove", a, f"Remove {dev} from {pool}",
                    [Cmd(["zpool", "remove", pool, dev])])


@register("zpool_set")
def op_zpool_set(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    prop = v_zfs_prop(v_req(a, "property"))
    value = v_zfs_value(v_req(a, "value", 256))
    return Prepared("zpool_set", a, f"Set {pool} {prop}={value}",
                    [Cmd(["zpool", "set", prop, value, pool])])


@register("zpool_clear")
def op_zpool_clear(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    dev = v_opt(a, "device")
    argv = ["zpool", "clear"]
    if dev:
        v_diskid(dev)
        argv += [pool, dev]
    else:
        argv.append(pool)
    return Prepared("zpool_clear", a, f"Clear errors on {pool}", [Cmd(argv)])


@register("zpool_online")
def op_zpool_online(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    dev = v_diskid(v_req(a, "device"))
    return Prepared("zpool_online", a, f"Online {dev} in {pool}",
                    [Cmd(["zpool", "online", pool, dev])])


@register("zpool_offline")
def op_zpool_offline(a):
    pool = v_zfs_name(v_req(a, "pool"), "pool name")
    dev = v_diskid(v_req(a, "device"))
    return Prepared("zpool_offline", a, f"Offline {dev} in {pool}",
                    [Cmd(["zpool", "offline", pool, dev])])


@register("zpool_labelclear", irreversible=True)
def op_zpool_labelclear(a):
    dev = v_diskid(v_req(a, "device"))
    storage_safety.assert_destructive_safe(dev, "labelclear")
    return Prepared("zpool_labelclear", a, f"Clear ZFS label on {dev}",
                    [Cmd(["zpool", "labelclear", "-f", dev])], irreversible=True)


@register("zfs_create")
def op_zfs_create(a):
    name = v_zfs_name(v_req(a, "dataset"), "dataset")
    kind = v_choice(v_opt(a, "kind", "filesystem"), ("filesystem", "volume"), "dataset kind")
    props = v_prop_dict(a.get("properties"))
    argv = ["zfs", "create"]
    if kind == "volume":
        volsize = v_req(a, "volsize")
        if not re.match(r"^[0-9]+(?:\.[0-9]+)?[KMGTPE]?$", volsize):
            raise ValidationError("invalid volume size")
        argv += ["-V", volsize]
        if a.get("sparse"):
            argv.append("-s")
    for k, v in props.items():
        argv += ["-o", f"{k}={v}"]
    argv.append(name)
    return Prepared("zfs_create", a, f"Create ZFS {kind} {name}",
                    [Cmd(argv)], rollback_hint=f"zfs destroy {name}")


@register("zfs_destroy", irreversible=True)
def op_zfs_destroy(a):
    name = v_zfs_name(v_req(a, "dataset"), "dataset")
    if a.get("confirm_name") and v_req(a, "confirm_name") != name:
        raise ValidationError("confirm_name must exactly match the dataset/snapshot name")
    argv = ["zfs", "destroy"]
    if a.get("recursive"):
        argv.append("-r")
    if a.get("force"):
        argv.append("-f")
    argv.append(name)
    return Prepared("zfs_destroy", a, f"Destroy ZFS {name}", [Cmd(argv)],
                    irreversible=True, rollback_hint="Snapshot data is destroyed.")


@register("zfs_snapshot")
def op_zfs_snapshot(a):
    snap = v_zfs_name(v_req(a, "snapshot"), "snapshot name")
    if "@" not in snap:
        raise ValidationError("snapshot must be dataset@name")
    argv = ["zfs", "snapshot"]
    if a.get("recursive"):
        argv.append("-r")
    argv.append(snap)
    return Prepared("zfs_snapshot", a, f"Create snapshot {snap}", [Cmd(argv)])


@register("zfs_rollback", irreversible=True)
def op_zfs_rollback(a):
    snap = v_zfs_name(v_req(a, "snapshot"), "snapshot name")
    if "@" not in snap:
        raise ValidationError("snapshot must be dataset@name")
    argv = ["zfs", "rollback"]
    if a.get("destroy_newer"):
        argv.append("-r")
    argv.append(snap)
    return Prepared("zfs_rollback", a, f"Roll back to {snap}", [Cmd(argv)],
                    irreversible=True, rollback_hint="Data newer than the snapshot is discarded.")


@register("zfs_clone")
def op_zfs_clone(a):
    snap = v_zfs_name(v_req(a, "snapshot"), "snapshot name")
    target = v_zfs_name(v_req(a, "target"), "target dataset")
    props = v_prop_dict(a.get("properties"))
    argv = ["zfs", "clone"]
    for k, v in props.items():
        argv += ["-o", f"{k}={v}"]
    argv += [snap, target]
    return Prepared("zfs_clone", a, f"Clone {snap} to {target}", [Cmd(argv)],
                    rollback_hint=f"zfs destroy {target}")


@register("zfs_set")
def op_zfs_set(a):
    ds = v_zfs_name(v_req(a, "dataset"), "dataset")
    prop = v_zfs_prop(v_req(a, "property"))
    value = v_zfs_value(v_req(a, "value", 256))
    return Prepared("zfs_set", a, f"Set {ds} {prop}={value}",
                    [Cmd(["zfs", "set", f"{prop}={value}", ds])])


@register("zfs_inherit")
def op_zfs_inherit(a):
    ds = v_zfs_name(v_req(a, "dataset"), "dataset")
    prop = v_zfs_prop(v_req(a, "property"))
    return Prepared("zfs_inherit", a, f"Inherit {prop} on {ds}",
                    [Cmd(["zfs", "inherit", prop, ds])])


@register("zfs_rename")
def op_zfs_rename(a):
    old = v_zfs_name(v_req(a, "old"), "old name")
    new = v_zfs_name(v_req(a, "new"), "new name")
    argv = ["zfs", "rename"]
    if a.get("recursive"):
        argv.append("-r")
    if a.get("force"):
        argv.append("-f")
    argv += [old, new]
    return Prepared("zfs_rename", a, f"Rename {old} to {new}", [Cmd(argv)])


@register("zfs_mount")
def op_zfs_mount(a):
    name = v_zfs_name(v_req(a, "dataset"), "dataset")
    argv = ["zfs", "mount"]
    if a.get("force"):
        argv.append("-f")
    argv.append(name)
    return Prepared("zfs_mount", a, f"Mount ZFS dataset {name}", [Cmd(argv)])


@register("zfs_unmount")
def op_zfs_unmount(a):
    name = v_zfs_name(v_req(a, "dataset"), "dataset")
    argv = ["zfs", "unmount"]
    if a.get("force"):
        argv.append("-f")
    argv.append(name)
    return Prepared("zfs_unmount", a, f"Unmount ZFS dataset {name}", [Cmd(argv)])


@register("zfs_load_key")
def op_zfs_load_key(a):
    name = v_zfs_name(v_req(a, "dataset"), "dataset")
    return Prepared("zfs_load_key", a, f"Load encryption key for {name}",
                    [Cmd(["zfs", "load-key", "-r", name])])


@register("zfs_unload_key")
def op_zfs_unload_key(a):
    name = v_zfs_name(v_req(a, "dataset"), "dataset")
    return Prepared("zfs_unload_key", a, f"Unload encryption key for {name}",
                    [Cmd(["zfs", "unload-key", "-r", name])])


@register("zfs_send")
def op_zfs_send(a):
    snap = v_zfs_name(v_req(a, "snapshot"), "snapshot name")
    dest = v_abs_file(v_req(a, "destination"), "destination file")
    argv = ["zfs", "send"]
    if a.get("recursive"):
        argv.append("-R")
    elif a.get("recursive_children"):
        argv.append("-r")
    if a.get("raw"):
        argv.append("-w")
    if a.get("compressed"):
        argv.append("-c")
    if a.get("incremental_from"):
        inc = v_zfs_name(str(a["incremental_from"]), "incremental snapshot")
        argv += ["-I", inc]
    argv.append(snap)
    return Prepared("zfs_send", a, f"Send {snap} to {dest}",
                    [Cmd(argv, stdout_file=dest)], rollback_hint="Delete or overwrite destination stream file.")


@register("zfs_receive")
def op_zfs_receive(a):
    name = v_zfs_name(v_req(a, "dataset"), "target dataset")
    src = v_abs_file(v_req(a, "source"), "source stream")
    if not os.path.exists(src):
        raise ValidationError(f"stream file not found: {src}")
    argv = ["zfs", "receive"]
    if a.get("force"):
        argv.append("-F")
    argv.append(name)
    return Prepared("zfs_receive", a, f"Receive stream {src} into {name}",
                    [Cmd(argv, stdin_file=src)])


# ---------------- Btrfs ----------------

def v_subpath(path: str, what: str = "path") -> str:
    if not path or not SUBPATH_RE.match(path) or ".." in path.split("/"):
        raise ValidationError(f"invalid {what}: {path!r}")
    return path


@register("btrfs_subvolume_create")
def op_btrfs_subvol_create(a):
    path = v_subpath(v_req(a, "path"))
    return Prepared("btrfs_subvolume_create", a, f"Create Btrfs subvolume {path}",
                    [Cmd(["btrfs", "subvolume", "create", path])],
                    rollback_hint=f"btrfs subvolume delete {path}")


@register("btrfs_subvolume_delete", irreversible=True)
def op_btrfs_subvol_delete(a):
    path = v_subpath(v_req(a, "path"))
    return Prepared("btrfs_subvolume_delete", a, f"Delete Btrfs subvolume {path}",
                    [Cmd(["btrfs", "subvolume", "delete", path])], irreversible=True,
                    rollback_hint="Subvolume data is deleted.")


@register("btrfs_subvolume_snapshot")
def op_btrfs_subvol_snapshot(a):
    src = v_subpath(v_req(a, "source"), "source subvolume")
    dest = v_subpath(v_req(a, "destination"), "destination snapshot")
    argv = ["btrfs", "subvolume", "snapshot"]
    if a.get("readonly"):
        argv.append("-r")
    argv += [src, dest]
    return Prepared("btrfs_subvolume_snapshot", a, f"Snapshot {src} to {dest}",
                    [Cmd(argv)], rollback_hint=f"btrfs subvolume delete {dest}")


@register("btrfs_subvolume_set_default")
def op_btrfs_set_default(a):
    subid = v_int(v_req(a, "subvolume_id"), "subvolume id", 0, 2**32 - 1)
    path = v_subpath(v_req(a, "path"), "mountpoint")
    return Prepared("btrfs_subvolume_set_default", a, f"Set default subvolume {subid}",
                    [Cmd(["btrfs", "subvolume", "set-default", str(subid), path])])


@register("btrfs_filesystem_resize")
def op_btrfs_resize(a):
    path = v_subpath(v_req(a, "path"), "mountpoint")
    size = v_opt(a, "size", "max")
    if not re.match(r"^(max|[0-9]+(?:\.[0-9]+)?[KMGT]?)$", size):
        raise ValidationError(f"invalid resize value: {size!r}")
    return Prepared("btrfs_filesystem_resize", a, f"Resize Btrfs {path} to {size}",
                    [Cmd(["btrfs", "filesystem", "resize", size, path])])


@register("btrfs_balance")
def op_btrfs_balance(a):
    path = v_subpath(v_req(a, "path"), "mountpoint")
    action = v_choice(v_opt(a, "action", "start"), ("start", "stop", "cancel", "status"), "action")
    argv = ["btrfs", "balance", action]
    if action == "start":
        filters = a.get("filters")
        if isinstance(filters, str):
            filters = filters.split()
        if filters:
            for f in filters:
                if not re.match(r"^[a-z]+(?:=[0-9A-Za-z.,%-]+)?$", str(f)):
                    raise ValidationError(f"invalid balance filter: {f!r}")
                argv.append(str(f) if "=" in str(f) else "-" + str(f))
    argv.append(path)
    return Prepared("btrfs_balance", a, f"Btrfs balance {action} on {path}", [Cmd(argv)])


@register("btrfs_scrub")
def op_btrfs_scrub(a):
    path = v_subpath(v_req(a, "path"), "mountpoint")
    action = v_choice(v_opt(a, "action", "start"), ("start", "cancel", "status"), "action")
    argv = ["btrfs", "scrub", action]
    if a.get("readonly"):
        argv.append("-r")
    argv.append(path)
    return Prepared("btrfs_scrub", a, f"Btrfs scrub {action} on {path}", [Cmd(argv)])


@register("btrfs_property_set")
def op_btrfs_property_set(a):
    path = v_subpath(v_req(a, "path"))
    prop = v_choice(v_req(a, "property"),
                    ("compression", "ro", "label", "subvolid", "received_uuid"), "property")
    value = v_opt(a, "value", "")
    if prop == "compression":
        v_choice(value, ("zlib", "lzo", "zstd", "none"), "compression")
    elif prop == "ro":
        v_choice(value, ("true", "false"), "ro value")
    else:
        if not re.match(r"^[A-Za-z0-9_.:-]+$", value):
            raise ValidationError("invalid property value")
    argv = ["btrfs", "property", "set"]
    if a.get("force"):
        argv.append("-f")
    argv += [path, prop, value]
    return Prepared("btrfs_property_set", a, f"Set Btrfs property {prop}={value} on {path}",
                    [Cmd(argv)])


@register("btrfs_quota")
def op_btrfs_quota(a):
    path = v_subpath(v_req(a, "path"), "mountpoint")
    action = v_choice(v_req(a, "action"), ("enable", "disable", "rescan"), "action")
    argv = ["btrfs", "quota", action]
    if action == "rescan" and a.get("status"):
        argv.append("-s")
    argv.append(path)
    return Prepared("btrfs_quota", a, f"Btrfs quota {action} on {path}", [Cmd(argv)])


@register("btrfs_device_add")
def op_btrfs_device_add(a):
    path = v_subpath(v_req(a, "path"), "mountpoint")
    dev = v_diskid(v_req(a, "device"))
    argv = ["btrfs", "device", "add"]
    if a.get("force"):
        argv.append("-f")
    argv += [dev, path]
    return Prepared("btrfs_device_add", a, f"Add {dev} to Btrfs {path}", [Cmd(argv)])


@register("btrfs_device_remove")
def op_btrfs_device_remove(a):
    path = v_subpath(v_req(a, "path"), "mountpoint")
    dev = v_diskid(v_req(a, "device"))
    return Prepared("btrfs_device_remove", a, f"Remove {dev} from Btrfs {path}",
                    [Cmd(["btrfs", "device", "remove", dev, path])])


@register("btrfs_device_scan")
def op_btrfs_device_scan(a):
    dev = v_diskid(v_req(a, "device"))
    return Prepared("btrfs_device_scan", a, f"Scan Btrfs device {dev}",
                    [Cmd(["btrfs", "device", "scan", dev])])


@register("btrfs_device_stats", mutates=False)
def op_btrfs_device_stats(a):
    """Read-only: per-device error counters (`btrfs device stats`).

    Reports the read/write/corruption error counters kept in each device's
    superblock — the same counters a `btrfs scrub` run maintains.  Nothing
    is written; safe on mounted filesystems."""
    path = v_subpath(v_req(a, "path"), "mountpoint")
    return Prepared("btrfs_device_stats", a,
                    f"Btrfs device error stats for {path}",
                    [Cmd(["btrfs", "device", "stats", path])])


@register("btrfs_send")
def op_btrfs_send(a):
    """Stream a subvolume (optionally incremental via `parent`) to a file.

    Resumability: btrfs-progs has no mid-stream resume — a send is one
    atomic stream.  The supported pattern for large/interruptible
    replications is incremental send (`-p parent`): each run ships only
    the delta since the parent snapshot, so an interrupted replication is
    continued by sending the next delta, never by resuming a stream."""
    sub = v_subpath(v_req(a, "subvolume"), "subvolume")
    dest = v_abs_file(v_req(a, "destination"), "destination file")
    argv = ["btrfs", "send"]
    if a.get("parent"):
        argv += ["-p", v_subpath(str(a["parent"]), "parent subvolume")]
    if a.get("compressed"):
        argv.append("--compressed-data")
    argv.append(sub)
    return Prepared("btrfs_send", a, f"Send Btrfs subvolume {sub} to {dest}",
                    [Cmd(argv, stdout_file=dest)])


@register("btrfs_receive")
def op_btrfs_receive(a):
    dest = v_subpath(v_req(a, "destination"), "destination directory")
    src = v_abs_file(v_req(a, "source"), "source stream")
    if not os.path.exists(src):
        raise ValidationError(f"stream file not found: {src}")
    return Prepared("btrfs_receive", a, f"Receive Btrfs stream {src} into {dest}",
                    [Cmd(["btrfs", "receive", dest], stdin_file=src)])


@register("btrfs_defragment")
def op_btrfs_defragment(a):
    path = v_subpath(v_req(a, "path"))
    argv = ["btrfs", "filesystem", "defragment"]
    if a.get("recursive"):
        argv.append("-r")
    if a.get("compress"):
        argv.append("-czstd")
    argv.append(path)
    return Prepared("btrfs_defragment", a, f"Defragment Btrfs path {path}", [Cmd(argv)])


@register("btrfs_restore")
def op_btrfs_restore(a):
    """Recovery: extract files from a damaged Btrfs filesystem.

    `btrfs restore` only READS the source device; it never writes to it.
    Files are written to the destination directory (created if missing;
    btrfs restore requires it to be empty)."""
    dev = v_diskid(v_req(a, "device"))
    dest = v_abs_file(v_req(a, "destination"), "restore destination")
    argv = ["btrfs", "restore"]
    if a.get("all_dev"):
        argv.append("-a")
    argv += [dev, dest]
    # btrfs restore needs the destination directory to exist (it creates
    # only subdirectories inside it); the helper makes it if missing.
    prep = Prepared("btrfs_restore", a,
                    f"Recover files from {dev} into {dest}", [Cmd(argv)],
                    rollback_hint=f"Remove the recovered tree {dest} if unwanted.")
    prep.mkdirs.append(dest)
    return prep


# btrfs allocation profiles accepted by mkfs.btrfs -d/-m (kernel 6.12 +
# btrfs-progs 6.14 support all of these, including the raid1 clone variants
# and RAID5/6 via the loaded raid456/raid6_pq modules).  "mixed" is not a
# profile value — it is the --mixed flag, handled separately.
BTRFS_PROFILES = ("single", "dup", "raid0", "raid1", "raid1c3", "raid1c4",
                  "raid5", "raid6", "raid10")
# Courtesy minimum device counts for redundancy profiles.  mkfs.btrfs remains
# the final authority (it validates and errors with its own message); these
# only catch the obvious cases before we shell out.  Verified against
# btrfs-progs 6.14: raid1c3 needs 3 copies, raid1c4 needs 4, RAID6 needs 3.
_BTRFS_PROFILE_MINDEV = {"raid0": 2, "raid1": 2, "raid1c3": 3, "raid1c4": 4,
                         "raid5": 2, "raid6": 3, "raid10": 4}


@register("btrfs_mkfs", irreversible=True)
def op_btrfs_mkfs(a):
    """Create a Btrfs filesystem, optionally multi-device with allocation
    profiles (single/dup/raid0/raid1/raid1c3/raid1c4/raid5/raid6/raid10/mixed).

    Single-disk multi-partition RAID (P0.3) is expressed by passing several
    partitions of one disk as `devices` with a redundancy profile.  This is
    striping/mirroring across partitions for testing — it is NOT physical
    disk redundancy (they share one spindle) and must not be presented as
    error correction beyond what the profile provides.
    """
    devices = a.get("devices")
    if isinstance(devices, str):
        devices = devices.split()
    if not isinstance(devices, (list, tuple)) or not devices:
        raise ValidationError("devices: expected a non-empty list of device paths")
    devices = [v_diskid(str(d)) for d in devices]
    for d in devices:
        storage_safety.assert_destructive_safe(d, "btrfs mkfs")

    data = v_opt(a, "data_profile", "")
    if data:
        v_choice(data, BTRFS_PROFILES, "data profile")
    meta = v_opt(a, "metadata_profile", "")
    if meta:
        v_choice(meta, BTRFS_PROFILES, "metadata profile")
    mixed = bool(a.get("mixed"))
    if mixed and (data or meta):
        raise ValidationError("--mixed cannot be combined with explicit profiles")
    for prof in (data, meta):
        need = _BTRFS_PROFILE_MINDEV.get(prof)
        if need and len(devices) < need:
            raise ValidationError(
                f"profile {prof} needs at least {need} devices, got {len(devices)}")

    argv = ["mkfs.btrfs"]
    if a.get("force"):
        argv.append("-f")
    label = v_opt(a, "label", "", 255)
    if label:
        if not re.match(r"^[A-Za-z0-9_. -]+$", label):
            raise ValidationError(f"invalid filesystem label: {label!r}")
        argv += ["-L", label]
    if mixed:
        argv.append("--mixed")
    else:
        if data:
            argv += ["-d", data]
        if meta:
            argv += ["-m", meta]
    nodesize = v_opt(a, "nodesize", "")
    if nodesize:
        v_choice(nodesize, ("4K", "8K", "16K", "32K", "64K"), "nodesize")
        argv += ["-n", nodesize]
    sectorsize = v_opt(a, "sectorsize", "")
    if sectorsize:
        v_choice(sectorsize, ("4K", "8K", "16K"), "sectorsize")
        argv += ["-s", sectorsize]
    argv += devices

    bits = []
    if mixed:
        bits.append("mixed")
    else:
        if data:
            bits.append(f"data={data}")
        if meta:
            bits.append(f"metadata={meta}")
    desc = f"Create btrfs on {', '.join(devices)}"
    if bits:
        desc += " (" + ", ".join(bits) + ")"
    return Prepared("btrfs_mkfs", a, desc, [Cmd(argv)], irreversible=True,
                    rollback_hint="Existing filesystems on these devices are destroyed.")


@register("btrfs_device_replace")
def op_btrfs_device_replace(a):
    """Replace a Btrfs device inside a mounted filesystem:
    `btrfs replace start [-f] <old> <new> <mountpoint>`.

    Only the *new* (target) device is safety-guarded — the old device is by
    definition part of the mounted filesystem, so guarding it would always
    refuse.  The operation is cancelable while running.
    """
    path = v_subpath(v_req(a, "path"), "mountpoint")
    old = v_diskid(v_req(a, "old_device"))
    new = v_diskid(v_req(a, "new_device"))
    if old == new:
        raise ValidationError("old and new device must differ")
    storage_safety.assert_destructive_safe(new, "btrfs device replace")
    argv = ["btrfs", "replace", "start"]
    if a.get("force"):
        argv.append("-f")
    argv += [old, new, path]
    return Prepared("btrfs_device_replace", a,
                    f"Replace btrfs device {old} with {new} in {path}",
                    [Cmd(argv)],
                    rollback_hint="btrfs replace cancel <mountpoint> while running.")


@register("btrfs_subvolume_list", mutates=False)
def op_btrfs_subvolume_list(a):
    """Read-only: enumerate the subvolumes of the Btrfs filesystem that
    contains `path` (`btrfs subvolume list <path>`).  Feeds the unified
    snapshot manager (Timeshift detection, path-based resolution); the
    output is parsed by greyadm.core.btrfs_snapshot."""
    path = v_subpath(v_req(a, "path"))
    return Prepared("btrfs_subvolume_list", a,
                    f"List Btrfs subvolumes at {path}",
                    [Cmd(["btrfs", "subvolume", "list", path])])
