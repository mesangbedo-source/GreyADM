"""Disks and partitions probe (lsblk -J, read-only).

Contract: collect() -> {
  "available": True,
  "disks": [{
     "name": "sda", "path": "/dev/sda", "model": ..., "serial": ...,
     "wwn": ..., "rev": ..., "size": int|None, "rota": bool|None, "rm": bool|None,
     "fstype": str|None, "uuid": str|None,
     "partitions": [{ "name": "sda1", "path": ..., "size": ..., "fstype": ...,
                     "uuid": ..., "parttype": ... }]
  }]
}
"""
from __future__ import annotations

import json

from stadmin.probes.base import have, run, unavailable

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


def _node(n: dict) -> dict:
    return {
        "name": n.get("name"),
        "path": n.get("path"),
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

    disks = []
    for dev in data.get("blockdevices", []):
        if dev.get("type") != "disk":
            continue
        parts = []
        for child in dev.get("children", []) or []:
            if child.get("type") == "part" or child.get("parttype"):
                p = _node(child)
                parts.append(p)
            else:
                # raid members, crypt, lvm under a disk: keep as generic children
                parts.append({**_node(child), "parttype": None})
        disks.append({**_node(dev), "partitions": parts})
    return {"available": True, "disks": disks}
