"""MD RAID probe (read-only).

Primary source: /proc/mdstat (no privileges needed).
Optional detail: `mdadm --detail` when running with sufficient privileges;
detail failures degrade gracefully to sysfs/basic info.

Contract: collect() -> {
  "available": True,
  "arrays": [{"name": "md0", "path": "/dev/md0", "level": ..., "devices": [...],
              "state": ..., "detail": {...}|None}]
}
"""
from __future__ import annotations

import re

from stadmin.probes.base import have, run, unavailable

# e.g. "md0 : active raid1 sda1[1](F) sdb1[0]"
_MDSTAT = re.compile(r"^(md\d+)\s*:\s*(\w+)\s*(\S+)?\s*(.*)$")
_DEV = re.compile(r"(\S+)\[(\d+)\](\(F\))?")


def _parse_mdstat(text: str) -> list[dict]:
    arrays = []
    for line in text.splitlines():
        m = _MDSTAT.match(line.strip())
        if not m:
            continue
        name, status, level, rest = m.groups()
        devices = []
        if level and level != "active":
            for d in _DEV.finditer(rest or ""):
                devices.append({
                    "device": d.group(1),
                    "slot": int(d.group(2)),
                    "failed": d.group(3) == "(F)",
                })
        arrays.append({
            "name": name,
            "path": f"/dev/{name}",
            "status": status,
            "level": level if level and level != "active" else None,
            "devices": devices,
            "detail": None,
        })
    return arrays


def collect() -> dict:
    try:
        with open("/proc/mdstat") as f:
            text = f.read()
    except OSError:
        return unavailable("/proc/mdstat not readable (no md driver?)")
    arrays = _parse_mdstat(text)
    if arrays and have("mdadm"):
        for a in arrays:
            ok, out, err = run(["mdadm", "--detail", a["path"], "--export"])
            if ok:
                fields = dict(
                    l.split("=", 1) for l in out.splitlines() if "=" in l
                )
                a["detail"] = {
                    "raid_disks": fields.get("Raid_Disks") or fields.get("raid_disks"),
                    "state": fields.get("State") or fields.get("activity_state"),
                    "uuid": fields.get("UUID") or fields.get("uuid"),
                }
    return {"available": True, "arrays": arrays}
