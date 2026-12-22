"""Zoned/SMR block-device probe (read-only, sysfs only).

Lists devices whose /sys/block/<dev>/queue/zoned is host-managed or
host-aware.  Detailed `blkzone report` ioctls require root, so they live
in the ops layer (zoned_report); this probe only inventories.

Contract: collect() -> {
  "available": True,
  "zoned": [{"device": "/dev/nullb0", "mode": "host-managed"}]
}
`available` is False only when /sys/block cannot be read.
"""
from __future__ import annotations

import os

from yaist.probes.base import unavailable

_ZONED_MODES = ("host-managed", "host-aware")


def collect() -> dict:
    try:
        entries = sorted(os.listdir("/sys/block"))
    except OSError as e:
        return unavailable(f"cannot read /sys/block: {e}")
    zoned: list[dict] = []
    for name in entries:
        path = f"/sys/block/{name}/queue/zoned"
        try:
            with open(path, encoding="ascii") as f:
                mode = f.read().strip()
        except OSError:
            continue  # no zoned attribute (older kernel / non-block entry)
        if mode in _ZONED_MODES:
            zoned.append({"device": f"/dev/{name}", "mode": mode})
    return {"available": True, "zoned": zoned}
