"""LUKS probe (read-only).

Detects LUKS containers from the kernel's view via lsblk (fstype=crypto_*)
rather than cryptsetup CLI actions, which vary between versions (no `list`
action before cryptsetup 2.8). Never reads or prompts for passphrases.

Contract: collect() -> {
  "available": True,
  "luks": [{"device": "/dev/x", "fstype": "crypto_LUKS", "mapper": str|None}]
}
`mapper` is the /dev/mapper name for actively opened containers (lsblk type
"crypt"); None when closed.
"""
from __future__ import annotations

import json

from stadmin.probes.base import have, run, unavailable


def _walk(nodes, found, mapper_of):
    for n in nodes or []:
        fst = n.get("fstype") or ""
        if fst.startswith("crypto_"):
            found.append({
                "device": n.get("path"),
                "fstype": fst,
                "mapper": mapper_of.get(n.get("path")),
            })
        elif n.get("type") == "crypt":
            # opened mapping: its children hold the backing crypto device
            mapper_of[n.get("path")] = None
            for ch in n.get("children", []) or []:
                cpath = ch.get("path")
                if cpath:
                    mapper_of[cpath] = n.get("path")
        _walk(n.get("children"), found, mapper_of)


def collect() -> dict:
    if not have("lsblk"):
        return unavailable("lsblk not found")
    ok, out, err = run(["lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,FSTYPE"])
    if not ok:
        return unavailable(f"lsblk failed: {err.strip()}")
    try:
        data = json.loads(out)
    except json.JSONDecodeError as e:
        return unavailable(f"lsblk JSON parse error: {e}")

    found: list[dict] = []
    mapper_of: dict = {}
    # two passes: first learn mapper names for children, then collect
    _walk(data.get("blockdevices", []), [], mapper_of)
    _walk(data.get("blockdevices", []), found, mapper_of)
    # de-duplicate by device path
    seen, uniq = set(), []
    for f in found:
        if f["device"] not in seen:
            seen.add(f["device"])
            uniq.append(f)
    return {"available": True, "luks": uniq}
