"""Btrfs probe (btrfs filesystem show, read-only).

Parses the multi-device block format:

    Label: 'btrfs-raid5'  uuid: a0e34c77-...
        Total devices 6 FS bytes used 782.14GiB
        devid    1 size 195.31GiB used 165.03GiB path /dev/nvme2n1p9
        ...

Contract: collect() -> {
  "available": True,
  "btrfs": [{"label": ..., "uuid": ..., "total_bytes": int|None,
             "used_bytes": int|None, "devices": [{"path": ..., "size_bytes": ...,
                                                  "used_bytes": ...}]}]
}
"""
from __future__ import annotations

import re

from stadmin.probes.base import have, run, unavailable

_SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*(B|KiB|KB|MiB|MB|GiB|GB|TiB|TB)")
_SCALE = {"B": 1, "KiB": 1024, "KB": 1000, "MiB": 1024**2, "MB": 10**6,
          "GiB": 1024**3, "GB": 10**9, "TiB": 1024**4, "TB": 10**12}
_DEVID = re.compile(
    r"devid\s+(\d+)\s+size\s+\S+\s+used\s+(\S+)\s+path\s+(\S+)")


def _bytes(m) -> int | None:
    if not m:
        return None
    return int(float(m.group(1)) * _SCALE.get(m.group(2), 1))


def _parse(text: str) -> list[dict]:
    fs = []
    for block in text.split("\n\n"):
        if "Label:" not in block and "uuid:" not in block:
            continue
        label_m = re.search(r"Label:\s+'([^']+)'", block)
        label = label_m.group(1) if label_m else None
        uuid_m = re.search(r"uuid:\s+(\S+)", block, re.I)
        used_m = re.search(r"FS bytes used\s+(\S+)", block)
        devices = []
        for m in _DEVID.finditer(block):
            size_m = re.search(
                rf"devid\s+{m.group(1)}\s+size\s+(\S+)\s+used", block)
            devices.append({
                "path": m.group(3),
                "size_bytes": _bytes(size_m and _SIZE.match(size_m.group(1))),
                "used_bytes": _bytes(_SIZE.match(m.group(2))),
            })
        fs.append({
            "label": label,
            "uuid": uuid_m.group(1) if uuid_m else None,
            "used_bytes": _bytes(used_m and _SIZE.match(used_m.group(1))),
            "devices": devices,
        })
    return fs


def collect() -> dict:
    if not have("btrfs"):
        return unavailable("btrfs not found")
    ok, out, err = run(["btrfs", "filesystem", "show"])
    if not ok:
        return unavailable(f"btrfs filesystem show failed: {err.strip()}")
    return {"available": True, "btrfs": _parse(out)}
