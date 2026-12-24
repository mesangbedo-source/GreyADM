"""Universal storage inspector: one read-only view over every storage probe.

Merges disks/partitions, filesystems, mounts, LVM, MD RAID, LUKS, Btrfs,
ZFS and zoned devices into a single object table.  Every object carries a
stable ID (greyadm.core.storage_ids) so the same object can be recognised
across reboots even when kernel names shift.

Strictly read-only: no operations, no confirmation prompts.
"""
from __future__ import annotations

from greyadm.core import storage_ids
from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, fmt_bytes, list_view, message_box,
)


def _probes(ctx: ModuleContext) -> dict:
    return ctx.snapshot.get("probes", {})


def build_objects(snap: dict) -> list[dict]:
    """Flatten all storage probes into [{id, kind, path, detail, ...}].

    Pure: consumes only the snapshot dict.  Unavailable probes contribute
    nothing (honest omission, never fabricated rows).
    """
    p = snap.get("probes", {})
    objs: list[dict] = []
    byids = storage_ids.link_map()

    d = p.get("disks", {})
    if d.get("available"):
        for disk in d.get("disks", []):
            did, basis = storage_ids.disk_id(disk, byids)
            objs.append({
                "id": did, "kind": "disk", "path": disk.get("path"),
                "basis": basis,
                "detail": " ".join(x for x in (disk.get("model"),
                                               disk.get("serial"),
                                               disk.get("wwn")) if x) or "?",
                "size": disk.get("size"),
            })
            for part in disk.get("partitions", []) or []:
                pid, _ = storage_ids.part_id(part, did)
                objs.append({
                    "id": pid, "kind": "partition", "path": part.get("path"),
                    "basis": f"{basis}+name",
                    "detail": " ".join(x for x in (part.get("fstype"),
                                                   part.get("uuid")) if x),
                    "size": part.get("size"),
                })

    fs = p.get("filesystems", {})
    if fs.get("available"):
        for f in fs.get("filesystems", []):
            objs.append({
                "id": f"fs:{f.get('device')}", "kind": "filesystem",
                "path": f.get("device"), "basis": "blkid",
                "detail": " ".join(x for x in (f.get("fstype"),
                                               f.get("label")) if x) or "?",
                "size": None, "uuid": f.get("uuid"),
            })

    m = p.get("mounts", {})
    if m.get("available"):
        for mo in m.get("mounts", []):
            objs.append({
                "id": f"mount:{mo.get('target')}", "kind": "mount",
                "path": mo.get("source"), "basis": "findmnt",
                "detail": f"{mo.get('fstype')} -> {mo.get('target')}",
                "size": mo.get("size"), "used": mo.get("used"),
            })

    for kind, key, itemk, pathk in (("lvm", "lvm", "vgs", None),
                                    ("raid", "raid", "arrays", "path"),
                                    ("luks", "luks", "luks", "device"),
                                    ("zfs", "zfs", "pools", None),
                                    ("zoned", "zoned", "zoned", "device")):
        pr = p.get(key, {})
        if not pr.get("available"):
            continue
        for it in pr.get(itemk, []) or []:
            ident = it.get(pathk) if pathk else (it.get("name")
                                                 or it.get("device")
                                                 or it.get("path") or "?")
            objs.append({
                "id": f"{kind}:{ident}", "kind": kind,
                "path": it.get(pathk) if pathk else None,
                "basis": key, "detail": _detail(it),
                "size": it.get("size") or it.get("total_bytes"),
            })

    b = p.get("btrfs", {})
    if b.get("available"):
        for fsx in b.get("btrfs", []) or []:
            devs = ",".join(d.get("path", "?") for d in fsx.get("devices", []))
            objs.append({
                "id": f"btrfs:{fsx.get('uuid') or fsx.get('label') or '?'}",
                "kind": "btrfs", "path": None,
                "basis": "btrfs",
                "detail": f"{fsx.get('label') or '?'} [{devs}]",
                "size": fsx.get("total_bytes"),
                "used": fsx.get("used_bytes"),
            })
    return objs


def _detail(it: dict) -> str:
    bits = []
    for k in ("state", "health", "mode", "fstype", "profile", "version",
              "raid", "level", "status"):
        v = it.get(k)
        if v not in (None, "", "?"):
            bits.append(f"{k}={v}")
    return " ".join(bits) or "?"


def _rows(objs: list[dict]) -> list[list]:
    return [[o["kind"], o["id"], o.get("path") or "-",
             fmt_bytes(o.get("size")) if o.get("size") else "-",
             o["detail"]] for o in objs]


def run_inspector(ctx: ModuleContext) -> None:
    while True:
        objs = build_objects(ctx.snapshot)
        if not objs:
            message_box(ctx.stdscr, "Storage Inspector",
                        ["no storage objects found (all probes unavailable)"],
                        ctx._colors)
            return
        idx = list_view(
            ctx.stdscr,
            f"Storage Inspector — {len(objs)} objects "
            f"(stable IDs, read-only)",
            [("Kind", 10), ("Object ID", 34), ("Path", 16),
             ("Size", 10), ("Detail", 30)],
            _rows(objs), ctx._colors)
        if idx in (-1, None):
            return
        o = objs[idx]
        lines = [
            f"Kind:      {o['kind']}",
            f"Object ID: {o['id']}  (basis: {o['basis']})",
            f"Path:      {o.get('path') or '-'}",
        ]
        if o.get("size"):
            lines.append(f"Size:      {fmt_bytes(o['size'])}")
        if o.get("used") is not None:
            lines.append(f"Used:      {fmt_bytes(o['used'])} of "
                         f"{fmt_bytes(o['size'])}")
        if o.get("uuid"):
            lines.append(f"UUID:      {o['uuid']}")
            lines.append(f"fstab ref: {storage_ids.fs_ref(o)}")
        lines.append(f"Detail:    {o['detail']}")
        message_box(ctx.stdscr, "Object", lines, ctx._colors)


register_module("inspect", "Storage", "Storage Inspector",
                "Unified read-only view of all storage objects with stable IDs",
                run_inspector)