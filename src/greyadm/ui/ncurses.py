"""M10: read-only ncurses inventory viewer.

Consumes only the snapshot dict from greyadm.inventory. Knows nothing about
probes or subprocesses. Pure layout logic (build_sections) is unit-testable
without a terminal; run_tui() is the interactive part.

Keys: Tab/Down/Up scroll, PageDown/PageUp jump, r = re-collect snapshot,
q = quit. Read-only: this module never runs mutating commands.
"""
from __future__ import annotations

from greyadm.render import _bytes

SECTIONS = ("disks", "filesystems", "mounts", "raid", "lvm", "luks", "btrfs", "zfs")

_TITLES = {
    "disks": "Disks & partitions", "filesystems": "Filesystems (blkid)",
    "mounts": "Mounts", "raid": "MD RAID", "lvm": "LVM", "luks": "LUKS",
    "btrfs": "Btrfs", "zfs": "ZFS",
}


def _lines_for(name: str, payload: dict) -> list[str]:
    """One-line summaries per entry; graceful degradation like render.py."""
    if not payload.get("available"):
        return [f"unavailable: {payload.get('reason', '?')}"]
    out: list[str] = []
    if name == "disks":
        for d in payload.get("disks", []):
            out.append(f"{d['path']:<14} {_bytes(d.get('size')):>10}")
            for pt in d.get("partitions", []):
                out.append(f"  {pt.get('name', '?'):<12} "
                           f"{_bytes(pt.get('size')):>10}  fs={pt.get('fstype') or '-'}")
    elif name == "filesystems":
        for r in payload.get("filesystems", []):
            out.append(f"{r['device']:<20} {r.get('fstype') or '-':<8} "
                       f"uuid={r.get('uuid') or '-'}")
    elif name == "mounts":
        for r in payload.get("mounts", []):
            out.append(f"{r.get('target', '?'):<28} <- {r.get('source', '?'):<20} "
                       f"used={_bytes(r.get('used'))} of {_bytes(r.get('size'))}")
    elif name == "raid":
        for a in payload.get("arrays", []):
            out.append(f"{a['path']:<10} {a.get('status', '?'):<8} level={a.get('level') or '?'}")
        if payload.get("available") and not payload.get("arrays"):
            out.append("(no arrays in /proc/mdstat)")
    elif name == "lvm":
        out.append(f"VGs: {len(payload.get('vgs', []))}  PVs: {len(payload.get('pvs', []))}"
                   f"  LVs: {len(payload.get('lvs', []))}")
        for vg in payload.get("vgs", []):
            out.append(f"  vg {vg.get('vg_name')}: {_bytes(vg.get('vg_size'))} "
                       f"free={_bytes(vg.get('vg_free'))}")
        for lv in payload.get("lvs", []):
            out.append(f"  lv {lv.get('lv_name')} ({lv.get('vg_name')}): {_bytes(lv.get('lv_size'))}")
    elif name == "luks":
        for c in payload.get("luks", []):
            out.append(f"{c['device']}  {c.get('fstype') or '-'}  mapper={c.get('mapper') or '(closed)'}")
        if payload.get("available") and not payload.get("luks"):
            out.append("(none detected)")
    elif name == "btrfs":
        for f in payload.get("btrfs", []):
            devs = ", ".join(d["path"] for d in f.get("devices", [])) or "-"
            out.append(f"label={f.get('label') or 'none'}  used={_bytes(f.get('used_bytes'))}  devices: {devs}")
        if payload.get("available") and not payload.get("btrfs"):
            out.append("(none detected)")
    elif name == "zfs":
        for p in payload.get("pools", []):
            out.append(f"pool {p['name']:<14} {p.get('size', '?')}  alloc={p.get('alloc')}  health={p.get('health')}")
        for ds in payload.get("datasets", []):
            out.append(f"  ds {ds['name']:<24} mount={ds.get('mountpoint')} used={ds.get('used')}")
        if payload.get("available") and not payload.get("pools"):
            out.append("(no pools)")
    return out or (["(empty)"] if payload.get("available") else [])


def build_sections(snap: dict) -> list[tuple[str, list[str]]]:
    """Snapshot -> [(section title, lines)] for every registered section."""
    probes = snap.get("probes", {})
    result = []
    for name in SECTIONS:
        result.append((_TITLES[name], _lines_for(name, probes.get(name, {"available": False}))))
    return result


def run_tui(snap: dict) -> None:
    """Interactive ncurses loop over build_sections(snap). Blocking; 'q' quits."""
    import curses
    try:
        import locale
        locale.setlocale(locale.LC_ALL, "")
    except Exception:
        pass

    def _main(stdscr):
        curses.curs_set(0)
        sections = build_sections(snap)
        flat: list[tuple[int, str]] = []  # (section index, line)
        for i, (_title, lines) in enumerate(sections):
            flat.append((i, f"== {_title} "))
            flat.extend((i, ln) for ln in lines)
        top = 0
        while True:
            h, w = stdscr.getmaxyx()
            stdscr.erase()
            from greyadm import __version__
            stdscr.addnstr(0, 0, f"greyadm {__version__} read-only inventory  {snap.get('collected_at', '?')}"
                                 f"   [q]uit [r]efresh", w - 1, curses.A_REVERSE)
            for row, (si, line) in enumerate(flat[top:top + h - 1], start=1):
                attr = curses.A_BOLD if flat[top + row - 1][1].startswith("==") else curses.A_NORMAL
                stdscr.addnstr(row, 0, line[:w - 1], w - 1, attr)
            stdscr.refresh()
            key = stdscr.getch()
            if key in (ord("q"), ord("Q")):
                return
            elif key == ord("r"):
                from greyadm.inventory import collect_snapshot
                snap.clear()
                snap.update(collect_snapshot())
                sections = build_sections(snap)
                flat = []
                for i, (_t, lines) in enumerate(sections):
                    flat.append((i, f"== {_t} "))
                    flat.extend((i, ln) for ln in lines)
                top = 0
            elif key in (curses.KEY_DOWN, ord("j")):
                top = min(top + 1, max(0, len(flat) - (h - 2)))
            elif key in (curses.KEY_UP, ord("k")):
                top = max(top - 1, 0)
            elif key == curses.KEY_NPAGE:
                top = min(top + h - 2, max(0, len(flat) - (h - 2)))
            elif key == curses.KEY_PPAGE:
                top = max(top - (h - 2), 0)

    import curses
    curses.wrapper(_main)
