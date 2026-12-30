"""Disk-health probe (read-only, lightweight).

Reports whether smartctl (smartmontools) is available.  Per-device SMART
queries are individual `smartctl` invocations (and many virtual devices do
not expose SMART at all), so they live in the ops layer
(smart_info / smart_health / smart_selftest) rather than in every snapshot.

Contract: collect() -> {
  "available": True,
  "smartctl": True|False,
  "reason": str|absent
}
`available` is False only when the probe cannot run; `smartctl` reflects
tool presence honestly (virtual disks may still report "no SMART support").
"""
from __future__ import annotations

from greyadm.probes.base import have


def collect() -> dict:
    present = have("smartctl")
    out = {"available": True, "smartctl": present}
    if not present:
        out["reason"] = "smartmontools not installed"
    return out
