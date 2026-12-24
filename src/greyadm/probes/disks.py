"""Disks and partitions probe (lsblk -J, read-only).

Contract: collect() -> {
  "available": True,
  "disks": [{
     "name": "sda", "path": "/dev/sda", "model": ..., "serial": ...,
     "wwn": ..., "rev": ..., "size": int|None, "rota": bool|None, "rm": bool|None,
     "fstype": str|None, "uuid": str|None,
     "byid": str|None, "byid_path": str|None,
     "partitions": [{ "name": "sda1", "path": ..., "size": ..., "fstype": ...,
                     "uuid": ..., "parttype": ...,
                     "byid": str|None, "byid_path": str|None }]
  }]
}

`byid`/`byid_path` carry the udev stable symlink (/dev/disk/by-id/...) when
one exists — the hard-rule target for disk manipulation (never kernel
letters).  None when the disk exposes no stable ID.
"""
from __future__ import annotations

import json
import os

from greyadm.core import storage_ids
from greyadm.probes.base import have, run, unavailable

LSBLK_FIELDS = ",".join([
    "NAME", "PATH", "MODEL", "SERIAL", "WWN", "REV", "SIZE", "ROTA", "RM",
    "TYPE", "FSTYPE", "UUID", "PARTTYPE", "STATE",
])


def _bool(v):
    return True if v == "1" else (False if v == "0" else None)


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _node(n: dict, byids: dict[str, str]) -> dict:
    path = n.get("path")
    link = byids.get(path) if path else None
    return {
        "name": n.get("name"),
        "path": path,
        "model": n.get("model") or None,
        "serial": n.get("serial") or None,
        "wwn": n.get("wwn") or None,
        "rev": n.get("rev") or None,
        "size": _int(n.get("size")),
        "rota": _bool(n.get("rota")),
        "rm": _bool(n.get("rm")),
        "fstype": n.get("fstype") or None,
        "uuid": n.get("uuid") or None,
        "parttype": n.get("parttype") or None,
        "state": n.get("state") or None,
        "byid": link,
        "byid_path": storage_ids.byid_link_path(link) if link else None,
    }


def collect() -> dict:
    if not have("lsblk"):
        return unavailable("lsblk not found")
    ok, out, err = run(["lsblk", "-J", "-b", "-o", LSBLK_FIELDS])
    if not ok:
        return unavailable(f"lsblk failed: {err.strip()}")
    try:
        data = json.loads(out)
    except json.JSONDecodeError as e:
        return unavailable(f"lsblk JSON parse error: {e}")

    byids = storage_ids.link_map()
    disks = []
    for dev in data.get("blockdevices", []):
        if dev.get("type") != "disk":
            continue
        parts = []
        for child in dev.get("children", []) or []:
            if child.get("type") == "part" or child.get("parttype"):
                p = _node(child, byids)
                parts.append(p)
            else:
                # raid members, crypt, lvm under a disk: keep as generic children
                parts.append({**_node(child, byids), "parttype": None})
        disks.append({**_node(dev, byids), "partitions": parts})
    return {"available": True, "disks": disks}
