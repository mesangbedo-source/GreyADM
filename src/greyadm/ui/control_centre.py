#!/usr/bin/env python3
"""YaST-style NCurses control centre entry point for greyadm.

Main window layout follows the classic YaST text-mode control centre:
title bar on top, categories frame on the left, modules of the active
category on the right, key-hint bar at the bottom. Tab/arrow keys switch
between the two frames; Enter opens a module; Esc/q backs out (quits from
the categories frame).
"""
from __future__ import annotations

import curses
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from greyadm.inventory import collect_snapshot
from greyadm.modules import get as get_module, load_all, MODULES, categories
from greyadm.modules.base import (
    ModuleContext, draw_box, draw_keyhints, init_colors, attr_color, _ell,
)

MIN_W, MIN_H = 60, 12
TAGLINE = "Administration with less CLI."


def pane_layout(w: int, h: int) -> tuple[int, int]:
    """Pure geometry: (body_height, left_pane_width) for the two frames."""
    return max(4, h - 2), min(30, max(18, w // 3))


def _clamp(idx: int, n: int) -> int:
    return max(0, min(idx, max(0, n - 1)))


def _host_manager(stdscr, colors_ok: bool) -> None:
    """Host selection: local, saved SSH hosts, add/test/edit/remove."""
    import curses
    from greyadm.core import remote
    from greyadm.modules.base import (
        confirm, menu, message_box, set_active_host, text_input,
    )
    while True:
        cfg = remote.load_hosts()
        items = [("Local machine", "this computer")]
        for h in cfg["hosts"]:
            mark = " *" if h.get("name") == cfg.get("active") else ""
            items.append((h.get("name", "?") + mark,
                          remote.host_label(h)))
        items.append(("Add host...", "name, hostname, port, user, key"))
        items.append(("Back", ""))
        idx = menu(stdscr, "Administration hosts", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            set_active_host(None)
            message_box(stdscr, "Host", ["Active target: Local machine"], colors_ok)
            continue
        if idx == len(items) - 2:  # Add host
            name = text_input(stdscr, "Connection name:", False, "", colors_ok)
            if not name:
                continue
            hostname = text_input(stdscr, "Hostname or IP:", False, "", colors_ok)
            if not hostname:
                continue
            port = text_input(stdscr, "SSH port:", False, "22", colors_ok)
            user = text_input(stdscr, "SSH username (empty = default):", False,
                              "", colors_ok)
            key = text_input(stdscr, "Identity file (empty = ssh config/agent):",
                             False, "", colors_ok)
            cfg = remote.load_hosts()
            cfg["hosts"] = [h for h in cfg["hosts"] if h.get("name") != name]
            cfg["hosts"].append({"name": name.strip(), "hostname": hostname.strip(),
                                 "port": int(port or 22), "username": user.strip(),
                                 "key": key.strip()})
            remote.save_hosts(cfg)
            continue
        h = cfg["hosts"][idx - 1]
        while True:
            sub = [("Set as active", ""), ("Test connection", "non-interactive"),
                   ("Remove", ""), ("Back", "")]
            sidx = menu(stdscr, f"Host {h.get('name')}", sub, colors_ok)
            if sidx in (-1, len(sub) - 1):
                break
            if sidx == 0:
                set_active_host(h)
                message_box(stdscr, "Host",
                            [f"Active target: {remote.host_label(h)}",
                             "Read-only module listings now run on this host "
                             "via SSH. Privileged operations stay on the "
                             "local helper backend."], colors_ok)
            elif sidx == 1:
                ok, lines = remote.test_connection(h)
                message_box(stdscr, f"Test {h.get('name')}", lines, colors_ok)
            elif sidx == 2:
                if confirm(stdscr, f"Remove host {h.get('name')}?", colors_ok):
                    cfg = remote.load_hosts()
                    cfg["hosts"] = [x for x in cfg["hosts"]
                                    if x.get("name") != h.get("name")]
                    if cfg.get("active") == h.get("name"):
                        cfg["active"] = None
                        set_active_host(None)
                    remote.save_hosts(cfg)
                break


def _control_centre(stdscr, snap: dict) -> None:
    """Main control centre: category frame (left) + module frame (right)."""
    colors_ok = init_colors(stdscr)
    load_all()
    from greyadm.core import remote
    from greyadm.modules import base as basemod
    basemod.set_active_host(remote.active_host())
    ctx = ModuleContext(stdscr, lambda: snap)
    ctx._colors = colors_ok

    cats = categories()
    pane = 0            # 0 = categories, 1 = modules
    cat_idx = 0
    mod_idx = 0

    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        curses.curs_set(0)  # control centre has no input field
        if h < MIN_H or w < MIN_W:
            stdscr.addnstr(0, 0, f"terminal too small ({w}x{h}, need {MIN_W}x{MIN_H})",
                           w - 1, attr_color(stdscr, colors_ok, 3))
            stdscr.addnstr(1, 0, "resize, or press q to quit", w - 1,
                           attr_color(stdscr, colors_ok, 4))
            stdscr.refresh()
            if stdscr.getch() in (ord("q"), ord("Q"), 27):
                return
            continue

        # title bar (host shown prominently to avoid wrong-target execution)
        from greyadm.core import remote as _remote
        from greyadm.modules import base as _basemod
        title = "GreyADM Control Centre"
        host_txt = f"[Host: {_basemod.host_label()}] [h]osts"
        stdscr.addnstr(0, 1, title[:w - 2], w - 2,
                       attr_color(stdscr, colors_ok, 5, True))
        stdscr.addnstr(0, max(1, w - len(host_txt) - 1), host_txt,
                       len(host_txt), attr_color(stdscr, colors_ok, 4, True))
        # tagline (single display point) + version: drawn only when they fit
        # between the title and the host indicator (kept off narrow terminals)
        from greyadm import __version__ as _ver
        sx = 1 + len(title) + 2
        room = w - len(host_txt) - 2 - sx
        if room >= len(TAGLINE):
            stdscr.addnstr(0, sx, TAGLINE, len(TAGLINE),
                           attr_color(stdscr, colors_ok, 5))
            vseg = f" v{_ver}"
            if room >= len(TAGLINE) + len(vseg):
                stdscr.addnstr(0, sx + len(TAGLINE), vseg, len(vseg),
                               attr_color(stdscr, colors_ok, 5))

        body_h, lw = pane_layout(w, h)
        draw_box(stdscr, 1, 0, body_h, lw, "Categories", colors_ok, active=(pane == 0))
        cat = cats[cat_idx] if cats else ""
        draw_box(stdscr, 1, lw, body_h, w - lw, f"Modules: {cat}", colors_ok,
                 active=(pane == 1))

        visible = body_h - 2
        # categories frame
        for i, c in enumerate(cats[:visible]):
            y = 2 + i
            sel = (pane == 0 and i == cat_idx)
            if sel:
                stdscr.addnstr(y, 1, " " * (lw - 2), lw - 2,
                               attr_color(stdscr, colors_ok, 6, True))
            stdscr.addnstr(y, 2, _ell(f"{'>' if sel else ' '} {c}", lw - 3), lw - 3,
                           attr_color(stdscr, colors_ok, 6 if sel else 5, sel))

        # modules frame
        mods = [m for m in MODULES if m["category"] == cat] if cat else []
        if not mods:
            stdscr.addnstr(2, lw + 2, "(no modules)", w - lw - 4,
                           attr_color(stdscr, colors_ok, 5) | curses.A_DIM)
        for i, m in enumerate(mods[:visible]):
            y = 2 + i
            sel = (pane == 1 and i == mod_idx)
            if sel:
                stdscr.addnstr(y, lw + 1, " " * (w - lw - 2), w - lw - 2,
                               attr_color(stdscr, colors_ok, 6, True))
            label = m["title"]
            desc = m["description"]
            base = attr_color(stdscr, colors_ok, 6 if sel else 5, sel)
            labw = min(28, (w - lw) // 2)
            stdscr.addnstr(y, lw + 2, _ell(f"{'>' if sel else ' '} {label}", labw + 1),
                           labw + 1, base)
            if desc:
                dx = lw + 4 + labw
                dattr = base if sel else (attr_color(stdscr, colors_ok, 5) | curses.A_DIM)
                budget = max(0, w - dx - 1)
                stdscr.addnstr(y, dx, _ell(desc, budget), budget, dattr)

        hints = [("Tab/→", "switch frame"), ("↑↓", "move"), ("Enter", "select"),
                 ("Esc/q", "back" if pane == 1 else "quit")]
        if pane == 0:
            hints.insert(0, ("h", "hosts"))
        draw_keyhints(stdscr, hints, colors_ok, row=h - 1)  # frames end at h-2
        stdscr.refresh()

        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            continue
        if pane == 0:
            if key in (27, ord("q"), ord("Q")):
                return
            elif key in (ord("h"), ord("H")):
                _host_manager(stdscr, colors_ok)
                continue
            elif key in (curses.KEY_UP, ord("k")):
                cat_idx = _clamp(cat_idx - 1, len(cats))
            elif key in (curses.KEY_DOWN, ord("j")):
                cat_idx = _clamp(cat_idx + 1, len(cats))
            elif key == curses.KEY_NPAGE:
                cat_idx = _clamp(cat_idx + visible, len(cats))
            elif key == curses.KEY_PPAGE:
                cat_idx = _clamp(cat_idx - visible, len(cats))
            elif key == curses.KEY_HOME:
                cat_idx = 0
            elif key == curses.KEY_END:
                cat_idx = len(cats) - 1
            elif key in (9, curses.KEY_RIGHT, 10, 13, curses.KEY_ENTER):
                # Tab / Right / Enter move into the modules frame
                pane = 1
                mod_idx = 0
        else:
            mods = [m for m in MODULES if m["category"] == cat] if cat else []
            if key in (27, ord("q"), ord("Q")):
                pane = 0
            elif key in (9, curses.KEY_LEFT):
                pane = 0
            elif key in (curses.KEY_UP, ord("k")):
                mod_idx = _clamp(mod_idx - 1, len(mods))
            elif key in (curses.KEY_DOWN, ord("j")):
                mod_idx = _clamp(mod_idx + 1, len(mods))
            elif key == curses.KEY_NPAGE:
                mod_idx = _clamp(mod_idx + visible, len(mods))
            elif key == curses.KEY_PPAGE:
                mod_idx = _clamp(mod_idx - visible, len(mods))
            elif key == curses.KEY_HOME:
                mod_idx = 0
            elif key == curses.KEY_END:
                mod_idx = len(mods) - 1
            elif key in (10, 13, curses.KEY_ENTER):
                if mods:
                    mod_idx = _clamp(mod_idx, len(mods))
                    mod = mods[mod_idx]
                    mod["run"](ctx)
                    # after the module returns, keep selection sane
                    mod_idx = _clamp(mod_idx, len([m for m in MODULES
                                                   if m["category"] == cat]))


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    # UTF-8 locale: without it curses falls back to ACS escape sequences and
    # box-drawing characters render as ASCII on xterm-family terminals (SSH).
    try:
        import locale
        locale.setlocale(locale.LC_ALL, "")
    except Exception:
        pass
    # collect snapshot once at startup; modules can invalidate as needed
    snap = collect_snapshot()
    # terminal title (OSC; ignored/stripped by test harnesses and non-tty)
    if sys.stdout.isatty():
        sys.stdout.write("\033]0;GreyADM Control Centre\007")
        sys.stdout.flush()
    try:
        curses.wrapper(_control_centre, snap)
    except KeyboardInterrupt:
        pass
    finally:
        if sys.stdout.isatty():
            sys.stdout.write("\033]0;\007")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())