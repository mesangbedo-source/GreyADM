"""MD RAID probe (read-only).

Primary source: /proc/mdstat (no privileges needed).
Optional detail: `mdadm --detail` when running with sufficient privileges;
detail failures degrade gracefully to sysfs/basic info.
Sync/resilver monitoring: /proc/mdstat progress lines plus
/sys/block/md*/md/sync_action — both read-only and unprivileged.

Contract: collect() -> {
  "available": True,
  "arrays": [{"name": "md0", "path": "/dev/md0", "level": ..., "devices": [...],
              "state": ..., "detail": {...}|None,
              "sync": {"action": ..., "percent": float|None}|None}]
`detail` carries the verbatim `mdadm --detail --export` key=value pairs
(real MD_* keys; None when mdadm is unavailable or the call fails).
}
`sync` is None when the array is idle; `action` is the sysfs sync_action
value ("recover", "reshape", "check", "resize") or the /proc/mdstat
progress word ("recovery", ...) when sysfs is unreadable; `percent` is
the resync progress in % (None when not reported).
"""
from __future__ import annotations

import re

from greyadm.probes.base import have, run, unavailable

# Kernel mdstat grammar: "<name> : <status> [(state-token)...] <level> <devices…>"
# e.g. "md0 : active raid1 sda1[1](F) sdb1[0]" and
# "md127 : active (auto-read-only) raid1 sdg5[0] sdg6[1]".  Parenthesised
# state tokens ((auto-read-only), (frozen), ...) sit between the status word
# and the level and must not be captured as the level (TW-001); the level
# itself never carries parentheses.
_MDSTAT = re.compile(
    r"^(md\d+)\s*:\s*(\w+)"
    r"((?:\s*\([^)]*\))*)"
    r"\s*(\S+)?\s*(.*)$")
_DEV = re.compile(r"(\S+)\[(\d+)\](\(F\))?")
# modern progress line: "[>....................]  check =  10.5% (11018496/104857600) ..."
_SYNC_PROGRESS = re.compile(r"(\w+)\s*=\s*([\d.]+)%")
# legacy progress line: "recovery = 58560MB (20%)"
_SYNC_PROGRESS_OLD = re.compile(r"(\w+)\s*=\s*[\d.]+\w*\s*\(([\d.]+)%\)")


def _parse_mdstat(text: str) -> list[dict]:
    arrays = []
    current = None
    for line in text.splitlines():
        m = _MDSTAT.match(line.strip())
        if m:
            # group 3 is the (possibly empty) run of parenthesised state
            # tokens — parsed for grammar correctness, not surfaced (TW-001).
            name, status, _state, level, rest = m.groups()
            devices = []
            if level and level != "active":
                for d in _DEV.finditer(rest or ""):
                    devices.append({
                        "device": d.group(1),
                        "slot": int(d.group(2)),
                        "failed": d.group(3) == "(F)",
                    })
            current = {
                "name": name,
                "path": f"/dev/{name}",
                "status": status,
                "level": level if level and level != "active" else None,
                "devices": devices,
                "detail": None,
                "progress": "",
            }
            arrays.append(current)
        elif current is not None:
            # indented continuation: block/device summary or progress line
            current["progress"] += line + "\n"
    return arrays


def _sync_state(array: dict) -> dict | None:
    """Merge sysfs sync_action with /proc/mdstat progress (read-only).

    Returns None for idle arrays; otherwise {"action": str,
    "percent": float|None}.  Pure w.r.t. the array dict (sysfs access is
    the only I/O and degrades to mdstat-only)."""
    action = None
    name = array["name"]
    try:
        with open(f"/sys/block/{name}/md/sync_action") as fh:
            value = fh.read().strip()
            if value:
                action = value
    except OSError:
        pass
    progress = array.get("progress") or ""
    m = _SYNC_PROGRESS.search(progress) or _SYNC_PROGRESS_OLD.search(progress)
    if m:
        if action is None or action == "idle":
            action = m.group(1)
        try:
            percent = float(m.group(2))
        except ValueError:
            percent = None
        if percent is not None or action != "idle":
            return {"action": action, "percent": percent}
    if action and action != "idle":
        return {"action": action, "percent": None}
    return None


def collect() -> dict:
    try:
        with open("/proc/mdstat") as f:
            text = f.read()
    except OSError:
        return unavailable("/proc/mdstat not readable (no md driver?)")
    arrays = _parse_mdstat(text)
    for a in arrays:
        a["sync"] = _sync_state(a)
        del a["progress"]
    if arrays and have("mdadm"):
        for a in arrays:
            ok, out, err = run(["mdadm", "--detail", a["path"], "--export"])
            if ok:
                # Pass the real mdadm --export key=value pairs through
                # verbatim (MD_LEVEL, MD_UUID, MD_DEVICES, ...).  QA-D6:
                # the old code read invented keys (Raid_Disks/State/UUID)
                # that mdadm 4.4 never emits, so detail was always empty.
                a["detail"] = dict(
                    l.split("=", 1) for l in out.splitlines() if "=" in l
                )
    return {"available": True, "arrays": arrays}
