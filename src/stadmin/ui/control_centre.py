#!/usr/bin/env python3
"""YaST-style NCurses control centre entry point for stadmin.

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

from stadmin.inventory import collect_snapshot
from stadmin.modules import get as get_module, load_all, MODULES, categories
from stadmin.modules.base import (
    ModuleContext, draw_box, draw_keyhints, init_colors, attr_color,
)

MIN_W, MIN_H = 60, 12


def pane_layout(w: int, h: int) -> tuple[int, int]:
    """Pure geometry: (body_height, left_pane_width) for the two frames."""
    return max(4, h - 2), min(30, max(18, w // 3))


def _clamp(idx: int, n: int) -> int:
    return max(0, min(idx, max(0, n - 1)))


def _control_centre(stdscr, snap: dict) -> None:
    """Main control centre: category frame (left) + module frame (right)."""
    colors_ok = init_colors(stdscr)
    load_all()
    ctx = ModuleContext(stdscr, lambda: snap)
    ctx._colors = colors_ok

    cats = categories()
    pane = 0            # 0 = categories, 1 = modules
    cat_idx = 0
    mod_idx = 0

    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        if h < MIN_H or w < MIN_W:
            stdscr.addnstr(0, 0, f"terminal too small ({w}x{h}, need {MIN_W}x{MIN_H})",
                           w - 1, attr_color(stdscr, colors_ok, 3))
            stdscr.addnstr(1, 0, "resize, or press q to quit", w - 1,
                           attr_color(stdscr, colors_ok, 4))
            stdscr.refresh()
            if stdscr.getch() in (ord("q"), ord("Q"), 27):
                return
            continue

        # title bar
        title = "STAdmin — YaST-style Control Centre"
        stdscr.addnstr(0, 1, title[:w - 2], w - 2, attr_color(stdscr, colors_ok, 5, True))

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
            stdscr.addnstr(y, 2, f"{'>' if sel else ' '} {c}"[:lw - 3], lw - 3,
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
            stdscr.addnstr(y, lw + 2, f"{'>' if sel else ' '} {label}"[:labw + 1], labw + 1, base)
            if desc:
                dx = lw + 4 + labw
                dattr = base if sel else (attr_color(stdscr, colors_ok, 5) | curses.A_DIM)
                stdscr.addnstr(y, dx, desc[:max(0, w - dx - 1)], max(0, w - dx - 1), dattr)

        draw_keyhints(stdscr,
                      [("Tab/→", "switch frame"), ("↑↓", "move"), ("Enter", "select"),
                       ("Esc/q", "back" if pane == 1 else "quit")],
                      colors_ok)
        stdscr.refresh()

        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            continue
        if pane == 0:
            if key in (27, ord("q"), ord("Q")):
                return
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
    try:
        curses.wrapper(_control_centre, snap)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())