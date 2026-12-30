"""Mounts probe (findmnt -J, read-only).

Contract: collect() -> {
  "available": True,
  "mounts": [{"target": ..., "source": ..., "fstype": ...,
              "options": [..], "size": int|None, "used": int|None,
              "avail": int|None}]
}
"""
from __future__ import annotations

import json

from greyadm.probes.base import have, run, unavailable


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _flatten(node: dict, out: list) -> None:
    """findmnt -J returns a tree; flatten all nodes depth-first."""
    out.append({
        "target": node.get("target"),
        "source": node.get("source"),
        "fstype": node.get("fstype"),
        "options": (node.get("options") or "").split(","),
        "size": _int(node.get("size")),
        "used": _int(node.get("used")),
        "avail": _int(node.get("avail")),
    })
    for child in node.get("children", []) or []:
        _flatten(child, out)


def collect() -> dict:
    if not have("findmnt"):
        return unavailable("findmnt not found")
    ok, out, err = run(["findmnt", "-J", "-o",
                        "TARGET,SOURCE,FSTYPE,OPTIONS,SIZE,USED,AVAIL"])
    if not ok:
        return unavailable(f"findmnt failed: {err.strip()}")
    try:
        data = json.loads(out)
    except json.JSONDecodeError as e:
        return unavailable(f"findmnt JSON parse error: {e}")

    mounts: list[dict] = []
    for row in data.get("filesystems", []):
        _flatten(row, mounts)
    return {"available": True, "mounts": mounts}
