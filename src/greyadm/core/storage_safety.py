"""Storage safety guards (read-only).

Identify block devices that must never be destructively modified by GreyADM:

* the operating-system disk(s) — the disk backing ``/`` and the boot
  filesystem(s), and every partition of those disks;
* any device that is currently mounted (including Btrfs subvolume mounts,
  whose ``/proc/mounts`` source looks like ``/dev/vda2[@/...]``);
* any active swap device;
* devices that are members of an active MD RAID array, a device-mapper
  target, or an LVM physical volume (logical-component-in-use detection).

Every function is read-only and degrades gracefully: if a data source is
unavailable it contributes nothing to the protected set rather than raising.
The guards are used by destructive storage operations (defense in depth with
the TUI) so that an OS disk or a busy device is refused even when the caller
only checked "is it mounted".

MD-member scoping (F45-D10): a disk hosting active MD members stays
protected as a WHOLE DISK target (never destroy a disk that backs an
active array), and each member partition stays protected individually —
but the membership does NOT extend to unrelated sibling partitions on
the same disk (single-disk multi-partition workflows are a supported
target).  The QA-D8 exemption ``assert_destructive_safe(member_sibling=
...)`` (mdadm member replacement) remains wired for the member-swap
case; since F45-D10 free siblings are no longer protected at all, the
waiver is defence-in-depth on that path.  OS disks, mounted/swap
parents and whole-disk targets stay refused.
"""
from __future__ import annotations

import os
import re

from greyadm.core.util import ValidationError, safe_read

# /dev/vda2, /dev/nvme0n1p1, /dev/mapper/vg-lv, /dev/md0, /dev/sda1
_DEV_PATH_RE = re.compile(r"^/dev/([A-Za-z0-9_-]+)$")
# Btrfs subvolume mount source: /dev/vda2[@subvol] or /dev/vda2[/@home]
_SRC_DEV_RE = re.compile(r"^(?P<dev>/dev/[A-Za-z0-9_-]+)(?:\[.*\])?$")


def _strip_dev(path: str) -> str:
    """/dev/vda2 -> vda2 ; anything else -> ''."""
    m = _DEV_PATH_RE.match(path or "")
    return m.group(1) if m else ""


def _resolve(dev: str) -> str:
    """Resolve /dev/disk/by-id|by-uuid symlinks to the real kernel node.

    Stable IDs are symlinks; every downstream check works on kernel names.
    """
    if dev and dev.startswith("/dev/disk/by-"):
        try:
            return os.path.realpath(dev)
        except OSError:
            return dev
    return dev


def _src_device(source: str) -> str:
    """Extract the base device from a mount source, dropping [subvol] suffixes.

    ``/dev/vda2[@/home]`` -> ``/dev/vda2``. Non-/dev sources (UUID=, tmpfs,
    nfs, ...) return the source unchanged so callers can still see them.
    """
    if not source:
        return ""
    m = _SRC_DEV_RE.match(source)
    if m:
        return m.group("dev")
    return source


def _lsblk_pkname(name: str) -> str:
    """Parent-disk kernel name for a block device, via lsblk PKNAME.

    Returns '' for whole disks (no parent) and on any failure.
    """
    from greyadm.core.util import run
    rc, out, _ = run(["lsblk", "-s", "-no", "PKNAME", f"/dev/{name}"], timeout=5)
    if rc != 0:
        return ""
    return out.strip().splitlines()[0].strip() if out.strip() else ""


def parent_disk(name: str) -> str:
    """Resolve a block device (with or without /dev/) to its whole-disk name.

    ``vda2`` -> ``vda``; ``vda`` -> ``vda``; ``nvme0n1p1`` -> ``nvme0n1``.
    Uses sysfs first (no subprocess), lsblk as a fallback.
    """
    base = _strip_dev(_resolve(name)) or (name or "").rsplit("/", 1)[-1]
    if not base:
        return ""
    syscls = f"/sys/class/block/{base}"
    try:
        real = os.path.realpath(syscls)
    except OSError:
        real = ""
    # A partition's sysfs node lives under its disk's directory.
    if real:
        parent = os.path.dirname(real)
        cand = os.path.basename(parent)
        if cand and cand != base and os.path.isdir(f"/sys/class/block/{cand}"):
            return cand
    # Fallback: lsblk PKNAME
    pk = _lsblk_pkname(base)
    if pk:
        return pk
    # Last resort: strip a trailing p<N> / <N> only when sysfs says partition
    if os.path.exists(os.path.join(syscls, "partition")):
        return re.sub(r"p?\d+$", "", base)
    return base


def is_partition(name: str) -> bool:
    base = _strip_dev(_resolve(name)) or (name or "").rsplit("/", 1)[-1]
    return os.path.exists(f"/sys/class/block/{base}/partition")


def mounted_devices() -> set[str]:
    """Set of base device paths (``/dev/vda2``) present in /proc/mounts."""
    out = set()
    for line in safe_read("/proc/mounts").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            dev = _src_device(parts[0].replace("\\x20", " "))
            if dev.startswith("/dev/"):
                out.add(dev)
    return out


def swap_devices() -> set[str]:
    """Set of device paths listed in /proc/swaps (header line skipped)."""
    out = set()
    lines = safe_read("/proc/swaps").splitlines()
    for line in lines[1:]:
        parts = line.split()
        if parts and parts[0].startswith("/dev/"):
            out.add(parts[0])
    return out


def _md_member_devices() -> set[str]:
    """Devices that are components of an active MD array (from /proc/mdstat).

    /proc/mdstat lists members as bare names, e.g. ``md0 : active raid1
    vdb1[1] vdc1[0](F)``. Bracketed counts like ``[2/2]`` / ``[UU]`` are not
    device slots and are ignored.
    """
    out = set()
    text = safe_read("/proc/mdstat")
    for line in text.splitlines():
        if ":" not in line:
            continue
        rest = line.split(":", 1)[1]
        for m in re.finditer(r"([A-Za-z0-9_.:/-]+)\[(\d+)\]", rest):
            name = m.group(1)
            if not name.startswith("/dev/"):
                name = "/dev/" + name.rsplit("/", 1)[-1]
            out.add(name)
    return out


def _dm_slaves() -> set[str]:
    """Underlying devices held by active device-mapper targets."""
    out = set()
    dm_dir = "/sys/block"
    try:
        for name in os.listdir(dm_dir):
            devs_dir = f"{dm_dir}/{name}/holders"
            # dm devices appear as /dev/mapper/* and /dev/dm-*; their slaves are
            # under the dm target's sysfs 'slaves' dir when available.
            slaves = f"{dm_dir}/{name}/slaves"
            if os.path.isdir(slaves):
                for s in os.listdir(slaves):
                    if os.path.exists(f"{dm_dir}/{s}"):
                        out.add(f"/dev/{s}")
    except OSError:
        pass
    return out


def os_disks() -> set[str]:
    """Whole-disk names that back '/' and the boot/EFI filesystem(s).

    /proc/mounts field order is: device(0) mountpoint(1) fstype(2) ...
    Btrfs subvolume mounts carry the subvol in the options field, so the
    source here is the bare base device (e.g. /dev/vda2).
    """
    disks = set()
    want_targets = {"/", "/boot", "/boot/efi", "/usr"}
    root_src = ""
    for line in safe_read("/proc/mounts").splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        source, target = parts[0], parts[1]
        if target == "/":
            root_src = source
        if target in want_targets:
            name = _strip_dev(_src_device(source))
            if name:
                disks.add(parent_disk(name))
    # Always include the disk backing '/' even if the target match missed.
    name = _strip_dev(_src_device(root_src))
    if name:
        disks.add(parent_disk(name))
    disks.discard("")
    return disks


def protected_disks() -> set[str]:
    """Whole-disk names that must never be destructively modified.

    Union of: OS/boot disks, and the parent disk of every mounted device,
    every swap device, and every MD member.
    """
    disks = set(os_disks())
    for dev in mounted_devices():
        n = _strip_dev(dev)
        if n:
            disks.add(parent_disk(n))
    for dev in swap_devices():
        n = _strip_dev(dev)
        if n:
            disks.add(parent_disk(n))
    for dev in _md_member_devices():
        n = _strip_dev(dev)
        if n:
            disks.add(parent_disk(n))
    disks.discard("")
    return disks


def protected_partitions() -> set[str]:
    """Device paths (``/dev/vda2``) that are mounted, swap, or MD members."""
    out = set(mounted_devices())
    out |= swap_devices()
    out |= _md_member_devices()
    return out


def is_os_disk(name: str) -> bool:
    n = _strip_dev(_resolve(name)) or (name or "")
    return parent_disk(n) in os_disks() or n in os_disks()


def _parent_protects_partitions(pd: str) -> bool:
    """F45-D10 scoping: does a parent disk protect its partitions?

    OS/boot disks and disks backing mounted/swap devices protect every
    partition of theirs.  MD membership deliberately does NOT: members
    are protected individually (protected_partitions()/in_use()) and the
    disk itself stays refused as a whole-disk target (protected_disks()),
    so unrelated sibling partitions of an MD-hosting disk must remain
    operable (single-disk multi-partition workflows are supported).
    """
    if pd in os_disks():
        return True
    for source in list(mounted_devices()) + list(swap_devices()):
        n = _strip_dev(source)
        if n and parent_disk(n) == pd:
            return True
    return False


def is_protected(name: str) -> bool:
    """True if `name` (disk or partition) must not be destructively modified.

    A partition is protected when its parent disk is an OS/boot disk or
    backs mounted/swap devices, or when the partition itself is
    mounted/swap/RAID. A whole disk is protected when it is an OS/boot
    disk or backs any mounted/swap device or MD member. The MD-member
    claim applies to the disk itself and to the members, not to
    unrelated sibling partitions (F45-D10).
    """
    n = _strip_dev(_resolve(name)) or (name or "")
    if not n:
        return False
    dev_path = f"/dev/{n}"
    if dev_path in protected_partitions():
        return True
    if n in protected_disks():
        return True
    pd = parent_disk(n)
    if pd and pd != n and _parent_protects_partitions(pd):
        return True
    return False


def in_use(name: str) -> str:
    """Return a human reason if `name` is actively in use, else ''."""
    n = _strip_dev(_resolve(name)) or (name or "")
    dev_path = f"/dev/{n}"
    if dev_path in mounted_devices():
        return "mounted"
    if dev_path in swap_devices():
        return "active swap"
    if dev_path in _md_member_devices():
        return "MD RAID member"
    if dev_path in _dm_slaves():
        return "device-mapper component"
    return ""


def _md_member_same_disk_swap(dev: str, sibling: str) -> bool:
    """QA-D8 exemption predicate for mdadm member replacement.

    True only when ALL of these hold:
    * `dev` and `sibling` resolve to genuine partitions (never whole disks);
    * they share the same whole-disk parent;
    * that parent is not an OS/boot disk;
    * the parent backs no mounted device and no swap device;
    * `sibling` is itself an active MD member — the very membership that
      puts the parent disk on the protected list is what gets waived.

    Everything else (whole-disk targets, OS disks, mounted/swap parents,
    cross-disk swaps, non-member siblings) stays refused.
    """
    dn = _strip_dev(_resolve(dev)) or (dev or "").rsplit("/", 1)[-1]
    sn = _strip_dev(_resolve(sibling)) or (sibling or "").rsplit("/", 1)[-1]
    if not dn or not sn or dn == sn:
        return False
    if not is_partition(dn) or not is_partition(sn):
        return False
    pd = parent_disk(dn)
    if not pd or pd != parent_disk(sn):
        return False
    if pd in os_disks():
        return False
    for source in list(mounted_devices()) + list(swap_devices()):
        base = _strip_dev(source)
        if base and parent_disk(base) == pd:
            return False
    return f"/dev/{sn}" in _md_member_devices()


def assert_destructive_safe(dev: str, op: str = "operation",
                            member_sibling: str | None = None) -> None:
    """Raise ValidationError if `dev` is protected or actively in use.

    Used before any destructive storage operation (mklabel, mkpart, rm,
    wipefs, mkfs, pvcreate, mdadm, luks format, ...).

    `member_sibling` (QA-D8) is for mdadm member replacement only: the
    device being removed.  When `dev` and the sibling are partitions of the
    same whole disk that is not an OS/boot disk, backs no mounted or swap
    device, and the sibling is the active MD member, the parent-disk
    protection is waived for `dev` (single-disk multi-partition RAID).
    Since F45-D10 free sibling partitions of an MD-hosting disk are not
    protected at all, the waiver is defence-in-depth on this path.
    All other refusals — in-use devices, OS disks, whole-disk targets —
    stand.
    """
    if not dev or not dev.startswith("/dev/"):
        return
    n = _strip_dev(_resolve(dev))
    if not n:
        return
    reason = in_use(n)
    if reason:
        raise ValidationError(
            f"refusing {op} on {dev}: device is {reason}")
    if is_protected(n):
        if member_sibling and _md_member_same_disk_swap(n, member_sibling):
            return
        why = "operating-system/boot disk" if is_os_disk(n) else "protected disk"
        raise ValidationError(
            f"refusing {op} on {dev}: {dev} is on the {why}; "
            f"GreyADM protects the OS disk from destructive storage operations")


def describe_target(dev: str) -> dict:
    """Small read-only summary for TUI safety prompts (never raises)."""
    n = _strip_dev(_resolve(dev)) or (dev or "")
    info = {"device": dev, "exists": os.path.exists(dev) if dev else False}
    try:
        info["parent_disk"] = parent_disk(n) if n else ""
    except Exception:  # noqa: BLE001
        info["parent_disk"] = ""
    info["os_disk"] = bool(n) and is_os_disk(n)
    info["protected"] = bool(n) and is_protected(n)
    info["in_use"] = in_use(n) if n else ""
    return info
