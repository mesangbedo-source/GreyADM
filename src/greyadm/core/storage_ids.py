"""Stable storage-object identification helpers (pure, read-only).

Kernel names (sda, vdb1, ...) are volatile: they shift with probe order,
hotplug and VM topology changes.  This module derives stable object IDs
from udev's by-id/by-uuid symlinks and from device properties, so the
inventory and persistent-mount suggestions can refer to the same object
across reboots.

Priority for a whole disk (best first):
  1. /dev/disk/by-id/* symlink target
  2. WWN
  3. serial (+ model)
  4. /dev/disk/by-uuid target (filesystem UUID)
  5. device path (last resort — flagged as volatile)

Everything here is pure: no subprocesses, no writes.
"""
from __future__ import annotations

import os
import re

from greyadm.core.util import ValidationError

_BY_ID = "/dev/disk/by-id"
_BY_UUID = "/dev/disk/by-uuid"

# ---------------------------------------------------------------- hard rule
# Disk manipulation must target a STABLE DISK ID — a /dev/disk/by-id/* or
# /dev/disk/by-uuid/* path — never a kernel letter (sda, vdb, nvme0n1, ...).
# Letters shift with probe order, hotplug, reboots and bus changes, so a
# letter-targeted op can hit the wrong disk.  Non-letter /dev names (md,
# mapper/dm, loop, VG/LV) are stable names, not volatile letters, and pass.
#
# Sole exception: scsi_debug test emulation (integration-test scaffolding),
# detected via its sysfs model — never for real disks.

_LETTER_DISK_RE = re.compile(
    r"^/dev/(?:sd[a-z]+\d*|vd[a-z]+\d*|hd[a-z]+\d*|xvd[a-z]+\d*|sr\d+"
    r"|nvme\d+n\d+(?:p\d+)?|mmcblk\d+(?:p\d+)?)$"
)
_SCSI_DEBUG_MODEL = "scsi_debug"


def is_emulated_disk(path: str) -> bool:
    """True if a letter-family device is scsi_debug test emulation."""
    if not _LETTER_DISK_RE.match(path or ""):
        return False
    name = path.rsplit("/", 1)[-1]
    try:
        with open(f"/sys/class/block/{name}/device/model") as fh:
            return fh.read().strip() == _SCSI_DEBUG_MODEL
    except OSError:
        return False


def v_diskid(value: str) -> str:
    """Hard-rule validator: stable disk ID only, never kernel letters.

    Accepted: /dev/disk/by-id/*, /dev/disk/by-uuid/*, and non-letter /dev
    names (md*, mapper/*, loop*, VG/LV ...).  Rejected: letter-family block
    devices (sd*, vd*, nvme*, hd*, xvd*, mmcblk*, sr*), unless the device is
    scsi_debug emulation.  Returns the value unchanged.
    """
    if not value or not isinstance(value, str):
        raise ValidationError(f"invalid disk ID: {value!r}")
    if any(p in (".", "..") for p in value.split("/")):
        raise ValidationError(f"invalid disk ID (relative component): {value!r}")
    if value.startswith("/dev/disk/by-"):
        return value
    # Normalize away duplicate slashes ("/dev//sda" -> "/dev/sda") so the
    # letter check cannot be bypassed, then apply it to the real node.
    real = os.path.realpath(value)
    if _LETTER_DISK_RE.match(real) and not is_emulated_disk(real):
        raise ValidationError(
            f"hard rule: {value!r} is a volatile kernel letter — target the "
            f"disk by its stable ID (/dev/disk/by-id/... or /dev/disk/by-uuid/...), "
            f"not by letter. Letters shift across reboots/hotplug/bus changes.")
    return value


def link_map(directory: str = _BY_ID) -> dict[str, str]:
    """Return {resolved_target: link_name} for one-shot readable symlinks.

    Broken/unreadable links are skipped.  Never raises.
    """
    out: dict[str, str] = {}
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return out
    for name in names:
        path = os.path.join(directory, name)
        if not os.path.islink(path):
            continue
        try:
            target = os.path.realpath(path)
        except OSError:
            continue
        if target and os.path.exists(target):
            out[target] = name
    return out


def byid_link_path(name: str) -> str:
    """Full path of a /dev/disk/by-id symlink name."""
    return f"{_BY_ID}/{name}"


def disk_id(disk: dict, byids: dict[str, str] | None = None) -> tuple[str, str]:
    """Stable ID for a whole-disk inventory record.

    `disk` is a disks-probe record (path, wwn, serial, model, uuid).
    Returns (id, basis) where basis is one of: by-id, wwn, serial,
    by-uuid, path.
    """
    byids = byids if byids is not None else link_map(_BY_ID)
    path = disk.get("path") or ""
    if path in byids:
        return byids[path], "by-id"
    if disk.get("wwn"):
        return f"wwn-{disk['wwn']}", "wwn"
    serial = disk.get("serial")
    if serial:
        model = (disk.get("model") or "").strip()
        return (f"{model}-{serial}" if model else serial), "serial"
    if disk.get("uuid"):
        return f"uuid-{disk['uuid']}", "by-uuid"
    return path or (disk.get("name") or "?"), "path"


def part_id(part: dict, parent_id: str) -> tuple[str, str]:
    """Stable ID for a partition: parent stable ID + partition kernel name.

    e.g. parent "pci-0000:00:09.0" + partition "vdb1" -> "pci-0000:00:09.0/vdb1".
    Partitions of the same disk share the parent's basis.
    """
    name = part.get("name") or ""
    return f"{parent_id}/{name}" if name else parent_id, "parent+name"


def fs_ref(part: dict) -> str | None:
    """UUID= reference for persistent mounts, if the partition has a UUID."""
    uuid = part.get("uuid")
    return f"UUID={uuid}" if uuid else None