"""Plain-text report renderer (read-only snapshot -> human-readable tables).

This module knows nothing about subprocesses or probes; it consumes only the
snapshot dict produced by greyadm.inventory.
"""
from __future__ import annotations

import json


def _bytes(n):
    if n is None:
        return "-"
    n = int(n)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(n) < 1024 or unit == "PiB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
    return str(n)


def _section(title: str) -> str:
    return f"\n== {title} " + "=" * max(0, 60 - len(title))


def _row(state: dict, cols: list, get) -> str:
    return "  " + "  ".join(str(get(c) if callable(get) else c) for c in cols)


def render(snap: dict) -> str:
    from greyadm import __version__
    out = [f"greyadm {__version__} read-only inventory  ({snap.get('collected_at', '?')})"]
    p = snap.get("probes", {})

    d = p.get("disks", {})
    out.append(_section("Disks & partitions"))
    if d.get("available"):
        for disk in d.get("disks", []):
            idbits = " ".join(x for x in (disk.get("model"), disk.get("serial"),
                                          disk.get("wwn")) if x)
            out.append(f"{disk['path']:<14} {_bytes(disk.get('size')):>10}  "
                       f"{'(rotational)' if disk.get('rota') else '(ssd)' if disk.get('rota') is False else ''} {idbits}")
            for part in disk.get("partitions", []):
                fst = part.get("fstype") or "-"
                out.append(f"  {part.get('name', '?'):<12} {_bytes(part.get('size')):>10}  fs={fst}")
    else:
        out.append(f"  unavailable: {d.get('reason', '?')}")

    fs = p.get("filesystems", {})
    out.append(_section("Filesystems (blkid)"))
    if fs.get("available") and fs.get("filesystems"):
        for r in fs["filesystems"]:
            out.append(f"  {r['device']:<20} {r.get('fstype') or '-':<10} "
                       f"uuid={r.get('uuid') or '-'}  label={r.get('label') or '-'}")
    elif fs.get("available"):
        out.append("  (none detected)")
    else:
        out.append(f"  unavailable: {fs.get('reason', '?')}")

    m = p.get("mounts", {})
    out.append(_section("Mounts"))
    if m.get("available"):
        for r in m.get("mounts", []):
            out.append(f"  {r.get('target', '?'):<30} <- {r.get('source', '?'):<24} "
                       f"{r.get('fstype') or '-':<8} used={_bytes(r.get('used'))} "
                       f"of {_bytes(r.get('size'))}")
    else:
        out.append(f"  unavailable: {m.get('reason', '?')}")

    r = p.get("raid", {})
    out.append(_section("MD RAID"))
    if r.get("available") and r.get("arrays"):
        for a in r["arrays"]:
            devs = ", ".join(x["device"] + ("(F)" if x.get("failed") else "")
                             for x in a["devices"]) or "-"
            # mdadm --export has no state key (QA-D6); the real state comes
            # from mdstat: (F) member markers mean a degraded array.
            failed = any(x.get("failed") for x in a.get("devices", []))
            state = "degraded" if failed else (a.get("status") or "?")
            out.append(f"  {a['path']:<10} {a.get('status', '?'):<8} "
                       f"level={a.get('level') or '?'}  state={state}  devices: {devs}")
    elif r.get("available"):
        out.append("  (no arrays in /proc/mdstat)")
    else:
        out.append(f"  unavailable: {r.get('reason', '?')}")

    l = p.get("lvm", {})
    out.append(_section("LVM"))
    if l.get("available"):
        out.append(f"  VGs: {len(l.get('vgs', []))}  PVs: {len(l.get('pvs', []))}  LVs: {len(l.get('lvs', []))}")
        for vg in l.get("vgs", []):
            out.append(f"    vg {vg.get('vg_name')}: size={_bytes(vg.get('vg_size'))} "
                       f"free={_bytes(vg.get('vg_free'))}")
        for lv in l.get("lvs", []):
            out.append(f"    lv {lv.get('lv_name')} ({lv.get('vg_name')}): "
                       f"{_bytes(lv.get('lv_size'))}")
    else:
        out.append(f"  unavailable: {l.get('reason', '?')}")

    k = p.get("luks", {})
    out.append(_section("LUKS"))
    if k.get("available") and k.get("luks"):
        for c in k["luks"]:
            out.append(f"  {c['device']}  {c.get('fstype') or '-'}  "
                       f"mapper={c.get('mapper') or '(closed)'}")
    elif k.get("available"):
        out.append("  (none detected)")
    else:
        out.append(f"  unavailable: {k.get('reason', '?')}")

    b = p.get("btrfs", {})
    out.append(_section("Btrfs"))
    if b.get("available") and b.get("btrfs"):
        for fs_ in b["btrfs"]:
            devs = ", ".join(d["path"] for d in fs_.get("devices", [])) or "-"
            out.append(f"  label={fs_.get('label') or 'none':<14} "
                       f"used={_bytes(fs_.get('used_bytes')):<10} devices: {devs}")
    elif b.get("available"):
        out.append("  (none detected)")
    else:
        out.append(f"  unavailable: {b.get('reason', '?')}")

    z = p.get("zfs", {})
    out.append(_section("ZFS"))
    if z.get("available") and z.get("pools"):
        for pool in z["pools"]:
            out.append(f"  pool {pool['name']:<16} size={pool['size']} "
                       f"alloc={pool['alloc']} cap={pool['cap']} health={pool['health']}")
        for ds in z.get("datasets", []):
            out.append(f"    ds {ds['name']:<24} mount={ds['mountpoint']} used={ds['used']}")
    elif z.get("available"):
        out.append("  (no pools)")
    else:
        out.append(f"  unavailable: {z.get('reason', '?')} (normal if OpenZFS absent)")

    return "\n".join(out) + "\n"
