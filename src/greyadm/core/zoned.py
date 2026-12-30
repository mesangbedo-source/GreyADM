"""Pure zoned/SMR helpers: parse `blkzone report` output.

No subprocesses, no curses — deterministic and unit-testable.

Report line format (blkzone 2.40 / null_blk emulation):

    start: 0x000000000, len 0x020000, cap 0x020000, wptr 0x000000 \
reset:0 non-seq:0, zcond: 1(em) [type: 2(SEQ_WRITE_REQUIRED)]

All offsets/lengths are in 512-byte sectors.
"""
from __future__ import annotations

import re

_ZONE_LINE = re.compile(
    r"start:\s*(0x[0-9a-fA-F]+),\s*"
    r"len\s+(0x[0-9a-fA-F]+),\s*"
    r"cap\s+(0x[0-9a-fA-F]+),\s*"
    r"wptr\s+(0x[0-9a-fA-F]+)\s+"
    r"reset:(\d+)\s+"
    r"non-seq:(\d+),\s*"
    r"zcond:\s*(\d+)\(([^)]+)\)\s*"
    r"(?:\[type:\s*(\d+)\(([^)]+)\)\])?")


def parse_report(text: str) -> list[dict]:
    """Parse `blkzone report` stdout into zone records.

    Each record: {"start": int, "len": int, "cap": int, "wptr": int,
    "reset": bool, "non_seq": bool, "zcond": int, "zcond_name": str,
    "type": int|None, "type_name": str|None}.  Header/garbage lines are
    skipped.
    """
    out: list[dict] = []
    for line in (text or "").splitlines():
        m = _ZONE_LINE.search(line)
        if not m:
            continue
        out.append({
            "start": int(m.group(1), 16),
            "len": int(m.group(2), 16),
            "cap": int(m.group(3), 16),
            "wptr": int(m.group(4), 16),
            "reset": bool(int(m.group(5))),
            "non_seq": bool(int(m.group(6))),
            "zcond": int(m.group(7)),
            "zcond_name": m.group(8),
            "type": int(m.group(9)) if m.group(9) else None,
            "type_name": m.group(10),
        })
    return out


def sectors_to_bytes(sectors: int) -> int:
    return sectors * 512


def summarize(zones: list[dict]) -> dict:
    """Counts for the UI: total/conventional/sequential zones, per-condition
    histogram, total writable capacity in sectors."""
    by_cond: dict[str, int] = {}
    conv = seq = 0
    capacity = 0
    for z in zones:
        by_cond[z["zcond_name"]] = by_cond.get(z["zcond_name"], 0) + 1
        if z.get("type_name") == "CONVENTIONAL":
            conv += 1
        else:
            seq += 1
        capacity += z["cap"]
    return {"zones": len(zones), "conventional": conv, "sequential": seq,
            "by_condition": by_cond, "capacity_sectors": capacity}
