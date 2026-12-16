"""Filesystem probe (blkid, read-only).

Contract: collect() -> {
  "available": True,
  "filesystems": [{"device": "/dev/x", "fstype": ..., "uuid": ...,
                   "label": ..., "version": ...}]
}
Uses `blkid -o export` (supported by all util-linux versions in use).
"""
from __future__ import annotations

import re
import shlex

from stadmin.probes.base import have, run, unavailable

_PAIR = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(\S+)")
_HDR = re.compile(r"^(/dev/\S+):\s*(.*)$")


def _pairs(text: str) -> dict:
    """Extract KEY=VALUE pairs from a value string, honoring shell quotes."""
    rec = {}
    try:
        toks = shlex.split(text)
    except ValueError:
        toks = text.split()
    for tok in toks:
        m = _PAIR.match(tok)
        if m:
            rec[m.group(1)] = m.group(2).strip('"\'')
    return rec


def _parse_export(out: str) -> list[dict]:
    """Parse blkid export blocks.

    Supports two layouts:
      1. `DEVNAME=/dev/x` followed by KEY=VALUE lines (blkid -o export)
      2. `/dev/x: KEY="V" KEY2="V"` possibly with continuation lines
         (blkid default human format)
    """
    fs = []
    for block in out.split("\n\n"):
        lines = [l for l in block.splitlines() if l.strip()]
        if not lines:
            continue
        device = None
        value_text = ""
        m = _HDR.match(lines[0])
        if m:
            device = m.group(1)
            value_text = " ".join([m.group(2)] + lines[1:])
        else:
            value_text = "\n".join(lines)
        rec = _pairs(value_text)
        device = device or rec.pop("DEVNAME", None)
        if device:
            fs.append({
                "device": device,
                "fstype": rec.get("TYPE"),
                "uuid": rec.get("UUID"),
                "label": rec.get("LABEL"),
                "version": rec.get("VERSION"),
            })
    return fs


def collect() -> dict:
    if not have("blkid"):
        return unavailable("blkid not found")
    ok, out, err = run(["blkid", "-o", "export"])
    if not ok:
        return unavailable(f"blkid failed: {err.strip()}")
    return {"available": True, "filesystems": _parse_export(out)}
