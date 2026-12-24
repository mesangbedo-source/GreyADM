"""Zoned/SMR block-device probe (read-only, sysfs only).

Lists devices whose /sys/block/<dev>/queue/zoned is host-managed or
host-aware.  Detailed `blkzone report` ioctls require root, so they live
in the ops layer (zoned_report); this probe only inventories.

Contract: collect() -> {
  "available": True,
  "zoned": [{"device": "/dev/nullb0", "mode": "host-managed",
             "byid_path": "/dev/disk/by-id/..."|None}]
}
`available` is False only when /sys/block cannot be read.  `byid_path`
carries the udev stable symlink when one exists (hard-rule target for
manipulation); None for emulated/ID-less devices.
"""
from __future__ import annotations

import os

from greyadm.core import storage_ids
from greyadm.probes.base import unavailable

_ZONED_MODES = ("host-managed", "host-aware")


def collect() -> dict:
    try:
        entries = sorted(os.listdir("/sys/block"))
    except OSError as e:
        return unavailable(f"cannot read /sys/block: {e}")
    byids = storage_ids.link_map()
    zoned: list[dict] = []
    for name in entries:
        path = f"/sys/block/{name}/queue/zoned"
        try:
            with open(path, encoding="ascii") as f:
                mode = f.read().strip()
        except OSError:
            continue  # no zoned attribute (older kernel / non-block entry)
        if mode in _ZONED_MODES:
            dev = f"/dev/{name}"
            link = byids.get(dev)
            zoned.append({"device": dev, "mode": mode,
                          "byid_path": storage_ids.byid_link_path(link)
                          if link else None})
    return {"available": True, "zoned": zoned}
