"""LVM probe (vgs/pvs/lvs --reportformat json, read-only).

Contract: collect() -> {
  "available": True,
  "vgs": [...], "pvs": [...], "lvs": [...]
}
Raw-ish normalized rows; missing LVM tools degrade gracefully.
"""
from __future__ import annotations

import json

from stadmin.probes.base import have, run, unavailable

_TOOLS = {
    "vgs": ["vgs", "--reportformat", "json", "--units", "b", "-o",
            "vg_name,vg_size,vg_free,pv_count,lv_count"],
    "pvs": ["pvs", "--reportformat", "json", "--units", "b", "-o",
            "pv_name,vg_name,pv_size,pv_free,pv_uuid"],
    "lvs": ["lvs", "--reportformat", "json", "--units", "b", "-o",
            "lv_name,vg_name,lv_size,lv_attr,origin,pool_lv,data_percent"],
}


def _rows(argv: list[str]) -> list[dict]:
    ok, out, _ = run(argv)
    if not ok:
        return []
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return []
    rows = []
    for rpt in data.get("report", []):
        rows.extend(rpt.get("rows", []))
    return rows


def collect() -> dict:
    missing = [t for t in _TOOLS if not have(t.split()[0])]
    if missing:
        return unavailable(f"LVM tools not found: {', '.join(missing)}")
    vgs, pvs, lvs = _rows(_TOOLS["vgs"]), _rows(_TOOLS["pvs"]), _rows(_TOOLS["lvs"])
    # LVM with no VGs on the system returns no report key: that is fine.
    return {"available": True, "vgs": vgs, "pvs": pvs, "lvs": lvs}
