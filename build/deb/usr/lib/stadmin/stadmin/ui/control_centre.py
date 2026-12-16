#!/usr/bin/env python3
"""YaST-style NCurses control centre entry point for stadmin."""
from __future__ import annotations

import curses
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stadmin.inventory import collect_snapshot
from stadmin.modules import get as get_module, load_all, MODULES, categories
from stadmin.modules.base import (
    ModuleContext, draw_keyhints, init_colors, menu, search_menu, attr_color,
)


def _control_centre(stdscr, snap: dict) -> None:
    """Main control centre: category selection then module selection."""
    colors_ok = init_colors(stdscr)
    load_all()
    ctx = ModuleContext(stdscr, lambda: snap)
    ctx._colors = colors_ok

    while True:
        cats = categories() + ["Quit"]
        idx = menu(stdscr, "YaST Control Centre",
                   [(c, "") for c in cats], colors_ok)
        if idx < 0 or idx == len(cats) - 1:
            return
        cat = cats[idx]
        mods = [m for m in MODULES if m["category"] == cat]
        if not mods:
            continue
        mtitle = cat + " modules"
        sel = menu(stdscr, mtitle, [(m["key"], m["description"]) for m in mods] + [("Back", "")],
                   colors_ok)
        if sel < 0 or sel >= len(mods):
            continue
        mod = mods[sel]
        # run the module; it gets stdscr and ctx
        mod["run"](ctx)


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    # collect snapshot once at startup; modules can invalidate as needed
    snap = collect_snapshot()
    try:
        curses.wrapper(_control_centre, snap)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
