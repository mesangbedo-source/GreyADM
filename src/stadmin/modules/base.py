"""Shared module infrastructure: context object, curses helpers, operation
runner with preview/confirm/execute, and interactive list widgets."""
from __future__ import annotations

import os
import re
import subprocess
import sys

from stadmin.core import ops as opsmod
from stadmin.core.execute import plan_execute, prepare_local, run_helper
from stadmin.core.util import fmt_bytes

# ---------------------------------------------------------------- context


class ModuleContext:
    """What every module gets from the control centre."""

    def __init__(self, stdscr, snap_getter=None):
        self.stdscr = stdscr
        self._snap_getter = snap_getter
        self._snap = None

    @property
    def snapshot(self) -> dict:
        if self._snap is None and self._snap_getter:
            self._snap = self._snap_getter()
        return self._snap or {}

    def invalidate(self) -> None:
        self._snap = None


# ---------------------------------------------------------------- helpers

def have(binary: str) -> bool:
    from shutil import which
    return which(binary) is not None


def run(argv: list[str], timeout: int = 20, input_text: str | None = None) -> tuple[int, str, str]:
    from stadmin.core.util import run as _run
    return _run(argv, timeout=timeout, input_text=input_text)


def redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "<redacted>")
    return text


# ---------------------------------------------------------------- curses widgets

def init_colors(stdscr):
    try:
        import curses
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_RED, -1)
        curses.init_pair(4, curses.COLOR_YELLOW, -1)
        curses.init_pair(5, curses.COLOR_WHITE, curses.COLOR_BLUE)
        curses.init_pair(6, curses.COLOR_CYAN, curses.COLOR_BLUE)
        return True
    except Exception:
        return False


def attr_color(stdscr, colors_ok: bool, which: int, bold: bool = False) -> int:
    import curses
    a = curses.A_REVERSE if which == 5 else curses.A_NORMAL
    if colors_ok:
        a |= curses.color_pair(which)
    if bold:
        a |= curses.A_BOLD
    return a


def draw_box(stdscr, top: int, left: int, height: int, width: int, title: str = "",
             colors_ok: bool = True) -> None:
    import curses
    try:
        stdscr.erase()
        win = curses.newwin(height, width, top, left)
        win.box()
        if title:
            t = f" {title} "
            win.addnstr(0, 2, t[:width - 4], width - 4, attr_color(stdscr, colors_ok, 5, True))
        win.refresh()
    except curses.error:
        pass


def status_line(stdscr, y: int, text: str, colors_ok: bool = True) -> None:
    import curses
    h, w = stdscr.getmaxyx()
    try:
        stdscr.addnstr(y, 0, text[:w - 1], w - 1, attr_color(stdscr, colors_ok, 3))
    except curses.error:
        pass


def draw_keyhints(stdscr, hints: list[tuple[str, str]], colors_ok: bool = True) -> None:
    import curses
    h, w = stdscr.getmaxyx()
    try:
        stdscr.addnstr(h - 1, 0, "  ".join(f"[{k}]{t}" for k, t in hints)[:w - 1], w - 1,
                       attr_color(stdscr, colors_ok, 1))
    except curses.error:
        pass


def menu(stdscr, title: str, items: list[tuple[str, str]], start: int = 0,
         colors_ok: bool = True, help_key: str = "") -> int:
    """Interactive vertical menu. Returns selected index or -1 (esc/q)."""
    import curses
    idx = start
    top = 0
    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        draw_box(stdscr, 0, 0, h, w, title, colors_ok)
        visible = h - 4
        if idx < top:
            top = idx
        if idx >= top + visible:
            top = idx - visible + 1
        for i, (label, desc) in enumerate(items[top:top + visible], start=top):
            sel = (i == idx)
            attr = attr_color(stdscr, colors_ok, 6 if sel else 5) if sel else curses.A_NORMAL
            stdscr.addnstr(1 + (i - top) * 1, 2, f"{'>' if sel else ' '} {label}", w - 4, attr)
            if desc:
                stdscr.addnstr(1 + (i - top) * 1, 24, desc, w - 26, curses.A_DIM)
        status_line(stdscr, 1 + visible, " " * (w - 1), colors_ok)
        status_line(stdscr, h - 2, " " * (w - 1), colors_ok)
        draw_keyhints(stdscr, [("↑↓", "move"), ("Enter", "select"), ("q/Esc", "back"),
                               ("Home/End", "top/end")] + ([("h", "help")] if help_key else []),
                      colors_ok)
        stdscr.refresh()
        key = stdscr.getch()
        if key in (ord("q"), ord("Q"), 27):
            return -1
        elif key in (curses.KEY_UP, ord("k")):
            idx = max(0, idx - 1)
        elif key in (curses.KEY_DOWN, ord("j")):
            idx = min(len(items) - 1, idx + 1)
        elif key == curses.KEY_NPAGE:
            idx = min(len(items) - 1, idx + visible)
        elif key == curses.KEY_PPAGE:
            idx = max(0, idx - visible)
        elif key == curses.KEY_HOME:
            idx = 0
        elif key == curses.KEY_END:
            idx = len(items) - 1
        elif key in (10, 13, curses.KEY_ENTER):
            return idx


def search_menu(stdscr, title: str, items: list[tuple[str, str]],
                colors_ok: bool = True) -> int:
    """Menu with incremental search (/). Returns selected index or -1."""
    import curses
    filtered = list(range(len(items)))
    idx = 0
    query = ""
    while True:
        h, w = stdscr.getmaxyx()
        visible = h - 4
        if idx < 0:
            idx = 0
        if idx >= len(filtered):
            idx = max(0, len(filtered) - 1)
        top = 0
        if idx >= top + visible:
            top = idx - visible + 1
        stdscr.erase()
        draw_box(stdscr, 0, 0, h, w, title, colors_ok)
        for i in filtered[top:top + visible]:
            label, desc = items[i]
            sel = (i == idx)
            attr = attr_color(stdscr, colors_ok, 6 if sel else 5) if sel else curses.A_NORMAL
            stdscr.addnstr(1 + (i - top), 2, f"{'>' if sel else ' '} {label}", w - 4, attr)
            if desc:
                stdscr.addnstr(1 + (i - top), 24, desc, w - 26, curses.A_DIM)
        q = f"/{query}" if query else ""
        status_line(stdscr, 1 + visible, (q + ("_" if not query else "")).strip(), colors_ok)
        draw_keyhints(stdscr, [("/", "search"), ("↑↓", "move"), ("Enter", "select"),
                               ("q/Esc", "back")], colors_ok)
        stdscr.refresh()
        key = stdscr.getch()
        if key in (ord("q"), ord("Q")) and not query:
            return -1
        elif key in (27, curses.KEY_ENTER, 10, 13):
            if key == 27 and query:
                query = ""
                filtered = list(range(len(items)))
                idx = 0
                continue
            if key != 27 and filtered:
                return filtered[idx]
            if key == 27:
                return -1
        elif key == ord("/"):
            query = ""
            filtered = list(range(len(items)))
            idx = 0
        elif query and key in (curses.KEY_BACKSPACE, 127, 8):
            query = query[:-1]
            _apply_search(items, query, filtered)
            idx = min(idx, len(filtered) - 1)
        elif query and 32 <= key < 127:
            query += chr(key)
            _apply_search(items, query, filtered)
            idx = min(idx, len(filtered) - 1)
        elif key in (curses.KEY_UP, ord("k")):
            idx -= 1
        elif key in (curses.KEY_DOWN, ord("j")):
            idx += 1
        elif key == curses.KEY_NPAGE:
            idx += visible
        elif key == curses.KEY_PPAGE:
            idx -= visible
        elif key == curses.KEY_HOME:
            idx = 0
        elif key == curses.KEY_END:
            idx = len(filtered) - 1


def _apply_search(items, query, filtered):
    q = query.lower()
    filtered = [i for i, (label, desc) in enumerate(items)
                if q in label.lower() or q in desc.lower()]
    filtered[:] = filtered


def text_input(stdscr, prompt: str, secret: bool = False, default: str = "",
               colors_ok: bool = True) -> str | None:
    """Single-line input. Returns None on cancel."""
    import curses
    value = default
    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        draw_box(stdscr, 0, 0, h, w, prompt[:max(0, w - 4)], colors_ok)
        shown = "*" * len(value) if secret else value
        stdscr.addnstr(2, 2, shown[:w - 4], w - 4, curses.A_BOLD)
        curses.curs_set(1)
        try:
            curses.move(2, 2 + min(len(shown), w - 4))
        except curses.error:
            pass
        draw_keyhints(stdscr, [("Enter", "ok"), ("Esc", "cancel")], colors_ok)
        stdscr.refresh()
        key = stdscr.getch()
        if key in (10, 13, curses.KEY_ENTER):
            curses.curs_set(0)
            return value
        elif key == 27:
            curses.curs_set(0)
            return None
        elif key in (curses.KEY_BACKSPACE, 127, 8):
            value = value[:-1]
        elif key == curses.KEY_RESIZE:
            continue
        elif 32 <= key < 127:
            value += chr(key)


def confirm(stdscr, question: str, colors_ok: bool = True) -> bool:
    """Ask yes/no. Returns True for yes."""
    import curses
    yes = False
    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        draw_box(stdscr, 0, 0, h, w, "Confirm", colors_ok)
        stdscr.addnstr(2, 2, question[:w - 4], w - 4, curses.A_BOLD)
        for i, (label, sel) in enumerate([("Yes", yes), ("No", not yes)]):
            attr = attr_color(stdscr, colors_ok, 6 if sel else 5) if sel else curses.A_NORMAL
            stdscr.addnstr(4 + i, 4, ("● " if sel else "  ") + label, w - 8, attr)
        draw_keyhints(stdscr, [("Tab", "switch"), ("Enter", "select"), ("Esc", "cancel")], colors_ok)
        stdscr.refresh()
        key = stdscr.getch()
        if key in (9, curses.KEY_BTAB):
            yes = not yes
        elif key in (10, 13, curses.KEY_ENTER):
            return yes
        elif key in (ord("y"), ord("Y")):
            return True
        elif key in (ord("n"), ord("N")):
            return False
        elif key == 27:
            return False


def message_box(stdscr, title: str, lines: list[str], colors_ok: bool = True) -> None:
    """Scrollable message box; any key dismisses."""
    import curses
    scroll = 0
    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        draw_box(stdscr, 0, 0, h, w, title[:max(0, w - 4)], colors_ok)
        visible = h - 3
        for i, line in enumerate(lines[scroll:scroll + visible]):
            attr = curses.A_NORMAL
            if any(t in line for t in ("ERROR", "FAILED", "error")):
                attr = attr_color(stdscr, colors_ok, 3)
            elif "OK" in line or line.strip().startswith("+"):
                attr = attr_color(stdscr, colors_ok, 2)
            stdscr.addnstr(1 + i, 2, line[:w - 4], w - 4, attr)
        draw_keyhints(stdscr, [("/", "any key"), ("↑↓", "scroll"), ("Esc", "close")], colors_ok)
        stdscr.refresh()
        key = stdscr.getch()
        if key in (27, ord("q")):
            return
        elif key == curses.KEY_DOWN:
            scroll += 1
        elif key == curses.KEY_UP:
            scroll = max(0, scroll - 1)
        elif key == curses.KEY_NPAGE:
            scroll += max(1, visible - 2)
        elif key == curses.KEY_PPAGE:
            scroll = max(0, scroll - visible)


def list_view(stdscr, title: str, columns: list[tuple[str, int]], rows: list[list[str]],
              colors_ok: bool = True, sortable: bool = True) -> None:
    """Scrollable table with optional column sorting (s) and search (/)."""
    import curses
    scroll = 0
    hcol = 0
    query = ""
    shown = list(range(len(rows)))
    while True:
        h, w = stdscr.getmaxyx()
        visible = h - 3
        stdscr.erase()
        draw_box(stdscr, 0, 0, h, w, f"{title}  ({len(shown)} rows)", colors_ok)
        # header
        x = 2
        for ci, (name, width) in enumerate(columns):
            attr = attr_color(stdscr, colors_ok, 1, True) if ci == hcol else curses.A_NORMAL
            stdscr.addnstr(1, x, (name[:width]).ljust(width), width, attr)
            x += width + 1
        for i, r in enumerate(shown[scroll:scroll + visible], start=scroll):
            x = 2
            row = rows[r]
            for ci, (name, width) in enumerate(columns):
                val = str(row[ci]) if ci < len(row) else ""
                attr = curses.A_NORMAL
                if ci == hcol:
                    attr |= curses.A_DIM
                stdscr.addnstr(1 + (i - scroll) + 1, x, val[:width], width, attr)
                x += width + 1
        status = f"query: /{query}" if query else ""
        status_line(stdscr, h - 2, status, colors_ok)
        draw_keyhints(stdscr, [("/", "search"), ("←→", "column"), ("s", "sort"),
                               ("↑↓", "scroll"), ("Esc", "back")], colors_ok)
        stdscr.refresh()
        key = stdscr.getch()
        if key in (27, ord("q")):
            return
        elif key in (curses.KEY_LEFT, ord("h")):
            hcol = (hcol - 1) % len(columns)
        elif key in (curses.KEY_RIGHT, ord("l")):
            hcol = (hcol + 1) % len(columns)
        elif key == ord("s") and sortable:
            ci = hcol
            try:
                shown.sort(key=lambda r: str(rows[r][ci] if ci < len(rows[r]) else ""))
            except Exception:
                pass
        elif key == ord("/"):
            query = ""
        elif query and key in (curses.KEY_BACKSPACE, 127, 8):
            query = query[:-1]
            _filter_rows(rows, query, shown)
        elif query and 32 <= key < 127:
            query += chr(key)
            _filter_rows(rows, query, shown)
        elif key in (curses.KEY_UP, ord("k")):
            scroll = max(0, scroll - 1)
        elif key in (curses.KEY_DOWN, ord("j")):
            scroll = min(max(0, len(shown) - 1), scroll + 1)
        elif key == curses.KEY_NPAGE:
            scroll = min(max(0, len(shown) - 1), scroll + visible)
        elif key == curses.KEY_PPAGE:
            scroll = max(0, scroll - visible)
        elif key == curses.KEY_HOME:
            scroll = 0
        elif key == curses.KEY_END:
            scroll = max(0, len(shown) - 1)


def _filter_rows(rows, query, shown):
    q = query.lower()
    shown[:] = [i for i, row in enumerate(rows)
                if any(q in str(c).lower() for c in row)]


# ---------------------------------------------------------------- operation runner

def run_operation(stdscr, ctx: ModuleContext, op: str, args: dict,
                  colors_ok: bool = True, secret_keys: list[str] | None = None) -> bool:
    """Prepare -> preview -> confirm -> execute via helper. Returns True on success."""
    import curses
    secret_keys = secret_keys or []
    res = prepare_local(op, args)
    if not res["ok"]:
        message_box(stdscr, "Operation rejected", [f"ERROR: {res['error']}"], colors_ok)
        return False
    prep = res["prepared"]
    if prep["irreversible"]:
        if not _double_confirm(stdscr, prep, colors_ok):
            return False
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": [{"op": op, "args": args}]})
    if not _preview_and_confirm(stdscr, prep, colors_ok):
        return False
    # gather secrets if needed (ops that require them ask via text_input before this call)
    result = run_helper(["--execute"], stdin=payload)
    lines = []
    if result.get("ok"):
        lines.append("OK: operation completed.")
        for r in result.get("results", []):
            if r.get("verify"):
                lines.append(f"verify: {r['verify']}")
    else:
        lines.append(f"ERROR: {result.get('error') or result.get('aborted') or 'failed'}")
        for r in result.get("results", []):
            if not r.get("ok"):
                lines.append(f"  {r['op']}: {r.get('error')}")
    message_box(stdscr, f"{op} result", lines, colors_ok)
    ctx.invalidate()
    return bool(result.get("ok"))


def _preview_and_confirm(stdscr, prep: dict, colors_ok: bool) -> bool:
    import curses
    lines = [prep["preview"]]
    for w in prep.get("warnings", []):
        lines.append(f"WARNING: {w}")
    if not confirm(stdscr, "Execute this operation? " + prep["description"], colors_ok):
        return False
    return True


def _double_confirm(stdscr, prep: dict, colors_ok: bool) -> bool:
    text = ("IRREVERSIBLE OPERATION\n\n" + prep["preview"] +
            "\n\nThis operation may cause data loss. Type 'YES' to continue:")
    import curses
    value = ""
    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        draw_box(stdscr, 0, 0, h, w, "Irreversible operation", colors_ok)
        shown = text.replace("\n", " ")
        for i, line in enumerate(text.splitlines()[:h - 3]):
            stdscr.addnstr(1 + i, 2, line[:w - 4], w - 4,
                           attr_color(stdscr, colors_ok, 3) if "IRREVERSIBLE" in line or "data loss" in line else curses.A_NORMAL)
        stdscr.addnstr(h - 2, 2, "Type: " + value, w - 4, curses.A_BOLD)
        draw_keyhints(stdscr, [("Enter", "confirm"), ("Esc", "cancel")], colors_ok)
        stdscr.refresh()
        key = stdscr.getch()
        if key == 27:
            return False
        elif key in (10, 13, curses.KEY_ENTER):
            return value.strip().upper() == "YES"
        elif key in (curses.KEY_BACKSPACE, 127, 8):
            value = value[:-1]
        elif 32 <= key < 127 and len(value) < 10:
            value += chr(key)


import json  # noqa: E402
