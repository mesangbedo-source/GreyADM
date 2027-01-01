"""Shared module infrastructure: context object, curses helpers, operation
runner with preview/confirm/execute, and interactive list widgets.

Visual style: classic YaST text mode — full-screen blue background, white
text, cyan selection bar, yellow key hints, white bold frame titles (the
active frame is bold white, inactive frames cyan). Monochrome fallback when
the terminal has no colors.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import unicodedata

from greyadm.core import ops as opsmod
from greyadm.core.execute import plan_execute, prepare_local, run_helper
from greyadm.core.util import fmt_bytes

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
    # canonical implementation (PATH + standard sbin dirs, cached):
    from greyadm.core.util import have as _util_have
    return _util_have(binary)


# Active administration target (None = local machine). Set by the control
# centre host selector; read-only module listings transparently run over
# SSH when a remote host is active. Privileged operations always execute
# through the local helper backend on the machine GreyADM runs on.
_active_host: dict | None = None


def set_active_host(host: dict | None) -> None:
    global _active_host
    _active_host = host


def active_host() -> dict | None:
    return _active_host


def host_label() -> str:
    from greyadm.core import remote
    return remote.host_label(_active_host)


def run(argv: list[str], timeout: int = 20, input_text: str | None = None) -> tuple[int, str, str]:
    from greyadm.core.util import run as _run
    if _active_host is not None:
        from greyadm.core import remote
        argv = remote.ssh_argv(_active_host, argv)
    return _run(argv, timeout=timeout, input_text=input_text)


def redact(text: str, secrets: list[str]) -> str:
    out = text
    for s in secrets:
        if s:
            out = out.replace(s, "<redacted>")
    return out


def section_lines(out: str, heading: str = "", max_lines: int = 40) -> list[str]:
    """Command output -> display lines for message_box (F45-R01/R03).

    message_box renders one list element per screen row: a single element
    with embedded '\\n' spills across rows (addnstr cursor movement) and
    merges/overwrites sections. Split into lines and cap by LINE count —
    a char-slice cap (e.g. out[:2000]) cuts mid-line instead."""
    ls = out.splitlines()
    if len(ls) > max_lines:
        # marker line counts within the cap: section occupies <= max_lines
        take = max(0, max_lines - 1)
        parts = ([heading] if heading else []) + ls[:take]
        parts.append(f"... [truncated: {len(ls) - take} more lines]")
    else:
        parts = ([heading] if heading else []) + ls
    return parts


# ------------------------------------------------------- install guidance
# Distribution-aware "how to install" guidance (guidance only — never
# auto-install). Package names verified 2026-12-23: Fedora via dnf
# repoquery + install dry-run (there is no package literally named
# iotop — iotop-c Provides: iotop, and `dnf install iotop` resolves);
# Debian via packages.debian.org (iotop/htop/nvtop/mokutil/flatpak/
# smartmontools/gnupg2 all exist verbatim); openSUSE via repology
# (nvtop/mokutil/htop/smartmontools/flatpak present; Tumbleweed ships
# iotop-c, the classic iotop is a gone project; Leap: iotop).
_PM_BY_DISTRO = (
    (("debian", "ubuntu", "mint"), "apt"),
    (("fedora", "rhel", "centos"), "dnf"),
    (("suse", "opensuse", "sles"), "zypper"),
)
# exe != package name (verified): gpg ships in gnupg2, smartctl in
# smartmontools (all three distros).
_PKG_FOR_EXE = {"gpg": "gnupg2", "smartctl": "smartmontools"}


def _os_release_text(local: bool = False) -> str:
    """/etc/os-release content. local=True reads this machine; the default
    goes through run(), so with a remote host active the text is the
    MANAGED host's (existing SSH probe pattern, cf. software.py)."""
    if local:
        try:
            with open("/etc/os-release") as fh:
                return fh.read()
        except OSError:
            return ""
    rc, out, _ = run(["sh", "-c", "cat /etc/os-release 2>/dev/null"])
    return out if rc == 0 else ""


def _distro_ids(text: str) -> list[str]:
    ids: list[str] = []
    for line in text.splitlines():
        key, _, val = line.partition("=")
        if key in ("ID", "ID_LIKE"):
            ids.extend(val.strip().strip('"').lower().split())
    return ids


def _pm_available(pm: str, local: bool) -> bool:
    """Package-manager availability check, scoped like the detection."""
    from shutil import which
    if local:
        return which(pm) is not None
    rc, _, _ = run(["sh", "-c", f"command -v {pm} >/dev/null 2>&1"])
    return rc == 0


def pkg_install_hint(binary: str, local: bool = False) -> str:
    """One-line install guidance for a missing tool: '<pm> install <pkg>'.

    local=True: guidance about a tool that runs on THIS machine (e.g.
    terminal monitors — checked with shutil.which, executed on the
    GreyADM terminal regardless of the active remote host). Default:
    resolves through run(), so with a remote host active the guidance
    reflects the managed host's distro/pm. Unsupported distro or missing
    pm -> neutral guidance (never a wrong pm suggestion)."""
    ids = _distro_ids(_os_release_text(local=local))
    pm = next((cand for keys, cand in _PM_BY_DISTRO
               if any(k in ids for k in keys)), "")
    if not pm or not _pm_available(pm, local):
        return f"Install it with your package manager ({binary}),"
    return f"Install it with: {pm} install {_PKG_FOR_EXE.get(binary, binary)},"


# ---------------------------------------------------------------- curses widgets
# Colour pairs (blue theme):
#   1 cyan on blue   — accents
#   2 green on blue  — success
#   3 white on red   — errors
#   4 yellow on blue — key hints / highlights
#   5 white on blue  — normal text (also the screen background)
#   6 black on cyan  — selection bar


def init_colors(stdscr):
    try:
        import curses
        if not curses.has_colors():
            return False
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, curses.COLOR_BLUE)
        curses.init_pair(2, curses.COLOR_GREEN, curses.COLOR_BLUE)
        curses.init_pair(3, curses.COLOR_WHITE, curses.COLOR_RED)
        curses.init_pair(4, curses.COLOR_YELLOW, curses.COLOR_BLUE)
        curses.init_pair(5, curses.COLOR_WHITE, curses.COLOR_BLUE)
        curses.init_pair(6, curses.COLOR_BLACK, curses.COLOR_CYAN)
        stdscr.bkgd(" ", curses.color_pair(5))
        return True
    except Exception:
        return False


def attr_color(stdscr, colors_ok: bool, which: int, bold: bool = False) -> int:
    import curses
    a = curses.A_NORMAL
    if colors_ok:
        a |= curses.color_pair(which)
    elif which in (5, 6):
        a |= curses.A_REVERSE
    if bold:
        a |= curses.A_BOLD
    return a


def draw_box(stdscr, top: int, left: int, height: int, width: int, title: str = "",
             colors_ok: bool = True, active: bool = True) -> None:
    """Framed window drawn on stdscr's buffer (subwin), so it survives the
    caller's stdscr.refresh(). Active frame: bold white border; inactive: cyan."""
    import curses
    try:
        sh, sw = stdscr.getmaxyx()
        height = min(height, sh - top)
        width = min(width, sw - left)
        if height < 2 or width < 2:
            return
        win = stdscr.subwin(height, width, top, left)
        if colors_ok:
            win.bkgd(" ", curses.color_pair(5))
            border = curses.color_pair(1) if not active else \
                curses.color_pair(5) | curses.A_BOLD
        else:
            border = 0
        win.attrset(border)
        win.box()
        if title:
            t = _ell(f" {title} ", max(0, width - 4))
            tattr = curses.A_BOLD | (curses.color_pair(5) if colors_ok else 0)
            win.addnstr(0, 2, t, max(0, width - 4), tattr)
    except curses.error:
        pass


def status_line(stdscr, y: int, text: str, colors_ok: bool = True) -> None:
    import curses
    h, w = stdscr.getmaxyx()
    try:
        # x=2 inset: clear the left border column, same as draw_keyhints
        # (F45-R06; x=0 overwrote the frame's left border on the row).
        stdscr.addnstr(y, 2, text[:w - 3], w - 3, attr_color(stdscr, colors_ok, 4))
    except curses.error:
        pass


def _dw(s: str) -> int:
    """Terminal display width (CJK wide/fullwidth chars occupy 2 cells)."""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def _ell(s: str, budget: int) -> str:
    """Truncate `s` to `budget` display cells, marking truncation with an
    ellipsis so mid-word clipping is visible (VIS-02 convention, matching
    message_box/list_view ellipsis behaviour). Width-aware (VIS-05)."""
    if budget <= 0:
        return ""
    if _dw(s) <= budget:
        return s
    ell = "…" if budget >= 2 else ""
    limit = budget - _dw(ell)
    out, w = "", 0
    for c in s:
        cw = 2 if unicodedata.east_asian_width(c) in "WF" else 1
        if w + cw > limit:
            break
        out += c
        w += cw
    return out + ell


def draw_keyhints(stdscr, hints: list[tuple[str, str]], colors_ok: bool = True,
                  row: int | None = None) -> None:
    """Key-hint bar. Default row: h-2 — inside the dialog frame, just above
    the bottom border. Writing at h-1 overwrote the box's bottom border incl.
    the corners (F45-R02). Callers whose frame ends higher than h-1 (control
    centre: frames end at h-2) pass row=h-1."""
    import curses
    h, w = stdscr.getmaxyx()
    y = h - 2 if row is None else row
    try:
        stdscr.addnstr(y, 2, "  ".join(f"[{k}]{t}" for k, t in hints)[:w - 3], w - 3,
                       attr_color(stdscr, colors_ok, 4))
    except curses.error:
        pass


def _item_row(stdscr, y: int, x: int, width: int, label: str, desc: str,
              sel: bool, colors_ok: bool) -> None:
    """One menu/list row: full-width selection bar + label + dim description."""
    import curses
    if sel:
        stdscr.addnstr(y, x - 1, " " * (width + 1), width + 1,
                       attr_color(stdscr, colors_ok, 6, True))
    base = attr_color(stdscr, colors_ok, 6 if sel else 5, sel)
    lab = _ell(f"{'>' if sel else ' '} {label}", width - 2)
    stdscr.addnstr(y, x, lab, width - 2, base)
    if desc:
        dx = min(x + len(lab) + 2, x + width - 10)
        dattr = base if sel else (attr_color(stdscr, colors_ok, 5) | curses.A_DIM)
        stdscr.addnstr(y, dx, _ell(desc, max(0, x + width - dx - 1)),
                       max(0, x + width - dx - 1), dattr)


def menu(stdscr, title: str, items: list[tuple[str, str]], colors_ok: bool = True,
         start: int = 0, help_key: str = "") -> int:
    """Interactive vertical menu. Returns selected index or -1 (esc/q).

    NOTE: the 4th positional parameter is colors_ok (was start, which made
    every caller that passed colors_ok positionally start at index 1).
    """
    import curses
    idx = max(0, min(start, len(items) - 1)) if items else 0
    top = 0
    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        curses.curs_set(0)  # menu: no editing; hide stray hardware cursor
        visible = h - 4
        if idx < top:
            top = idx
        if idx >= top + visible:
            top = idx - visible + 1
        box_title = title
        if len(items) > visible:
            box_title = f"{title}  ({idx + 1}/{len(items)})"
        draw_box(stdscr, 0, 0, h, w, box_title, colors_ok)
        for i, (label, desc) in enumerate(items[top:top + visible], start=top):
            _item_row(stdscr, 1 + (i - top), 2, w - 3, label, desc, i == idx, colors_ok)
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
        elif key == curses.KEY_RESIZE:
            continue
        elif key in (10, 13, curses.KEY_ENTER):
            if items:
                return idx


def search_menu(stdscr, title: str, items: list[tuple[str, str]],
                colors_ok: bool = True) -> int:
    """Menu with incremental search (/). Returns selected index or -1."""
    import curses
    filtered = list(range(len(items)))
    idx = 0
    query = ""
    searching = False
    while True:
        h, w = stdscr.getmaxyx()
        visible = h - 4
        if idx < 0:
            idx = 0
        if idx >= len(filtered):
            idx = max(0, len(filtered) - 1)
        top = 0
        if idx < top:
            top = idx
        if idx >= top + visible:
            top = idx - visible + 1
        stdscr.erase()
        box_title = title
        if len(filtered) > visible:
            box_title = f"{title}  ({idx + 1}/{len(filtered)})"
        draw_box(stdscr, 0, 0, h, w, box_title, colors_ok)
        curses.curs_set(0)  # no input field: keep the hardware cursor hidden
        # label column keeps descriptions from overlapping long labels
        labelw = min(30, max(10, (w - 10) // 2))
        descx = 4 + labelw + 2
        for pos, i in enumerate(filtered[top:top + visible]):
            label, desc = items[i]
            # pos = position in the window; idx is a position too. The old
            # `y = 1 + (i - top)` / `sel = (i == idx)` used the ORIGINAL
            # index — correct only for the contiguous full-range list (the
            # dead-search era); sparse filtered subsets ran y off screen
            # (mvwaddnwstr ERR, F45-R05 follow-up).
            y = 1 + pos
            sel = (top + pos == idx)
            if sel:
                stdscr.addnstr(y, 1, " " * (w - 2), w - 2,
                               attr_color(stdscr, colors_ok, 6, True))
            base = attr_color(stdscr, colors_ok, 6 if sel else 5, sel)
            stdscr.addnstr(y, 3, _ell(f"{'>' if sel else ' '}{label}", labelw + 1),
                           labelw + 1, base)
            if desc:
                dattr = base if sel else (attr_color(stdscr, colors_ok, 5) | curses.A_DIM)
                stdscr.addnstr(y, descx, _ell(desc, max(0, w - descx - 1)),
                               max(0, w - descx - 1), dattr)
        q = f"/{query}" if query else ""
        status_line(stdscr, 1 + visible, q, colors_ok)
        draw_keyhints(stdscr, [("/", "search"), ("↑↓", "move"), ("Enter", "select"),
                               ("q/Esc", "back")], colors_ok)
        stdscr.refresh()
        key = stdscr.getch()
        if key in (ord("q"), ord("Q")) and not searching:
            return -1
        elif key in (27, curses.KEY_ENTER, 10, 13):
            if key == 27 and searching:
                # Esc exits search mode first; a second Esc closes (F45-R05).
                searching = False
                query = ""
                filtered = list(range(len(items)))
                idx = 0
                continue
            if key != 27 and filtered:
                return filtered[idx]
            if key == 27:
                return -1
        elif key == ord("/"):
            searching = True
            query = ""
            filtered = list(range(len(items)))
            idx = 0
        elif searching and key in (curses.KEY_BACKSPACE, 127, 8):
            query = query[:-1]
            _apply_search(items, query, filtered)
            idx = min(idx, len(filtered) - 1)
        elif searching and 32 <= key < 127:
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
        elif key == curses.KEY_RESIZE:
            continue


def _apply_search(items, query, filtered):
    q = query.lower()
    filtered[:] = [i for i, (label, desc) in enumerate(items)
                   if q in label.lower() or q in desc.lower()]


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
        stdscr.addnstr(2, 2, shown[:w - 4], w - 4, attr_color(stdscr, colors_ok, 5, True))
        # Hints first, cursor last: drawing hints after move() left the
        # hardware cursor parked at the end of the hint bar (VIS-01).
        draw_keyhints(stdscr, [("Enter", "ok"), ("Esc", "cancel")], colors_ok)
        curses.curs_set(1)
        try:
            stdscr.move(2, 2 + min(len(shown), w - 4))
        except curses.error:
            pass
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
        curses.curs_set(0)
        draw_box(stdscr, 0, 0, h, w, "Confirm", colors_ok)
        stdscr.addnstr(2, 2, question[:w - 4], w - 4, attr_color(stdscr, colors_ok, 5, True))
        for i, (label, sel) in enumerate([("Yes", yes), ("No", not yes)]):
            _item_row(stdscr, 4 + i, 4, w - 6, label, "", sel, colors_ok)
        draw_keyhints(stdscr, [("Tab", "switch"), ("Enter", "select"), ("Esc", "cancel")],
                      colors_ok)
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
        elif key == curses.KEY_RESIZE:
            continue


def message_box(stdscr, title: str, lines: list[str], colors_ok: bool = True) -> None:
    """Scrollable message box; any key dismisses."""
    import curses
    scroll = 0
    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        curses.curs_set(0)
        draw_box(stdscr, 0, 0, h, w, title[:max(0, w - 4)], colors_ok)
        visible = h - 3
        # width-aware clipping (F45-R03): content window w-6 starting at col
        # 2 keeps rendered text clear of the truncation edge; overlong lines
        # end in a visible ellipsis. The w-4 addnstr cut stays as a
        # last-resort guard.
        window = max(0, w - 6)
        for i, line in enumerate(lines[scroll:scroll + visible]):
            attr = attr_color(stdscr, colors_ok, 5)
            if any(t in line for t in ("ERROR", "FAILED", "error")):
                attr = attr_color(stdscr, colors_ok, 3)
            elif "OK" in line or line.strip().startswith("+"):
                attr = attr_color(stdscr, colors_ok, 2)
            if len(line) <= window:
                shown = line
            elif window >= 2:
                shown = line[:window - 1] + "…"
            else:
                shown = ""
            stdscr.addnstr(1 + i, 2, shown[:w - 4], w - 4, attr)
        draw_keyhints(stdscr, [("↑↓", "scroll"), ("PgUp/PgDn", "page"), ("Esc", "close")],
                      colors_ok)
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
        elif key == curses.KEY_RESIZE:
            continue


def _fit_columns(columns: list[tuple[str, int]], budget: int) -> list[int]:
    """Shrink fixed column widths proportionally so their sum fits `budget`
    (F45-R04: fixed Σ widths overflowed the screen — curses crash/wrap).
    Min 3 columns each; overflow trimmed off the widest first."""
    widths = [w for _, w in columns]
    total = sum(widths)
    if total <= budget:
        return widths
    fitted = [max(3, int(w * budget / total)) for w in widths]
    while sum(fitted) > budget and max(fitted) > 3:
        fitted[fitted.index(max(fitted))] -= 1
    return fitted


def _cell(text, width: int) -> str:
    """Truncate cell/header text to `width` display cells with a visible
    ellipsis (F45-R03/R04). Width-aware (VIS-05)."""
    text = str(text)
    if _dw(text) <= width:
        return text
    ell = "…" if width >= 2 else ""
    limit = width - _dw(ell)
    out, w = "", 0
    import unicodedata
    for c in text:
        cw = 2 if unicodedata.east_asian_width(c) in "WF" else 1
        if w + cw > limit:
            break
        out += c
        w += cw
    return out + ell


def list_view(stdscr, title: str, columns: list[tuple[str, int]], rows: list[list[str]],
              colors_ok: bool = True, sortable: bool = True) -> None:
    """Scrollable table with optional column sorting (s) and search (/).

    Columns shrink proportionally when the fixed widths exceed the terminal
    width (F45-R04); the query indicator lives in the box title so the hint
    row (h-2) stays clear of the bottom border (F45-R02)."""
    import curses
    scroll = 0
    hcol = 0
    query = ""
    searching = False
    shown = list(range(len(rows)))
    while True:
        h, w = stdscr.getmaxyx()
        visible = h - 4
        stdscr.erase()
        curses.curs_set(0)
        box_title = f"{title}  ({len(shown)} rows)"
        if query:
            box_title += f"  /{query}"
        draw_box(stdscr, 0, 0, h, w, box_title, colors_ok)
        # header + columns fitted to the screen width (F45-R04)
        widths = _fit_columns(columns, max(0, w - 3 - 2 * (len(columns) - 1)))
        x = 2
        for ci, (name, _ow) in enumerate(columns):
            cw = widths[ci]
            attr = attr_color(stdscr, colors_ok, 4, True) if ci == hcol \
                else attr_color(stdscr, colors_ok, 1, True)
            n = min(cw, max(0, w - 1 - x))  # last-resort screen clamp
            if n > 0:
                stdscr.addnstr(1, x, _cell(name, cw)[:n].ljust(n), n, attr)
            x += cw + 2
        for i, r in enumerate(shown[scroll:scroll + visible], start=scroll):
            x = 2
            row = rows[r]
            for ci, (name, _ow) in enumerate(columns):
                cw = widths[ci]
                val = str(row[ci]) if ci < len(row) else ""
                attr = attr_color(stdscr, colors_ok, 5)
                if ci == hcol:
                    attr |= curses.A_BOLD
                n = min(cw, max(0, w - 1 - x))  # last-resort screen clamp
                if n > 0:
                    stdscr.addnstr(2 + (i - scroll), x, _cell(val, cw)[:n], n, attr)
                x += cw + 2
        draw_keyhints(stdscr, [("/", "search"), ("←→", "column"), ("s", "sort"),
                               ("↑↓", "scroll"), ("Esc", "back")], colors_ok)
        stdscr.refresh()
        key = stdscr.getch()
        if key in (27, ord("q")) and not searching:
            return
        elif searching and key == 27:
            # Esc exits search mode first; a second Esc closes the view
            # (F45-R05).
            searching = False
            query = ""
            _filter_rows(rows, query, shown)
        elif not searching and key in (curses.KEY_LEFT, ord("h")):
            hcol = (hcol - 1) % len(columns)
        elif not searching and key in (curses.KEY_RIGHT, ord("l")):
            hcol = (hcol + 1) % len(columns)
        elif not searching and key == ord("s") and sortable:
            ci = hcol
            try:
                shown.sort(key=lambda r: str(rows[r][ci] if ci < len(rows[r]) else ""))
            except Exception:
                pass
        elif key == ord("/"):
            searching = True
            query = ""
        elif searching and key in (curses.KEY_BACKSPACE, 127, 8):
            query = query[:-1]
            _filter_rows(rows, query, shown)
        elif searching and 32 <= key < 127:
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
        elif key == curses.KEY_RESIZE:
            continue


def _filter_rows(rows, query, shown):
    q = query.lower()
    shown[:] = [i for i, row in enumerate(rows)
                if any(q in str(c).lower() for c in row)]


# Client-side patience for operations whose transactions can legitimately
# outlast run_helper's 120s default (dnf metadata refresh, download and
# rpm scriptlets).  The helper runs commands without a timeout; this only
# extends the client's wait.  Apt/storage ops keep the default.
OP_TIMEOUT_OVERRIDES = {
    "dnf_install": 600,
    "dnf_upgrade": 600,
    "dnf_remove": 600,
    "dnf_makecache": 300,
}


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
    result = run_helper(["--execute"], stdin=payload,
                        timeout=OP_TIMEOUT_OVERRIDES.get(op, 120))
    lines = []
    if result.get("ok"):
        lines.append("OK: operation completed.")
        for r in result.get("results", []):
            if r.get("verify"):
                lines.append(f"verify: {r['verify']}")
            # read-only ops carry their data back via stdout (helper.py);
            # surface it or the op's whole purpose is invisible (QA-D1)
            out = (r.get("stdout") or "").rstrip()
            if out:
                lines.append(f"--- {r.get('op', 'output')} output " + "-" * 12)
                lines.extend(out.splitlines())
    else:
        lines.append(f"ERROR: {result.get('error') or result.get('aborted') or 'failed'}")
        for r in result.get("results", []):
            if not r.get("ok"):
                lines.append(f"  {r['op']}: {r.get('error')}")
    message_box(stdscr, f"{op} result", lines, colors_ok)
    ctx.invalidate()
    return bool(result.get("ok"))


def _preview_and_confirm(stdscr, prep: dict, colors_ok: bool) -> bool:
    # Warnings are shown before confirming (QA-D4: the old preview/warning
    # lines were built but never displayed; the preview itself is already
    # shown verbatim by _double_confirm for irreversible ops).
    for w in prep.get("warnings") or []:
        message_box(stdscr, "Warning", [f"WARNING: {w}"], colors_ok)
    return confirm(stdscr, "Execute this operation? " + prep["description"],
                   colors_ok)


def _double_confirm(stdscr, prep: dict, colors_ok: bool) -> bool:
    text = ("IRREVERSIBLE OPERATION\n\n" + prep["preview"] +
            "\n\nThis operation may cause data loss. Type 'YES' to continue:")
    import curses
    value = ""
    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        curses.curs_set(0)
        draw_box(stdscr, 0, 0, h, w, "Irreversible operation", colors_ok)
        shown = text.replace("\n", " ")
        for i, line in enumerate(text.splitlines()[:h - 4]):
            stdscr.addnstr(1 + i, 2, line[:w - 4], w - 4,
                           attr_color(stdscr, colors_ok, 3) if "IRREVERSIBLE" in line or "data loss" in line else attr_color(stdscr, colors_ok, 5))
        stdscr.addnstr(h - 3, 2, "Type: " + value, w - 4, attr_color(stdscr, colors_ok, 5, True))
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
        elif key == curses.KEY_RESIZE:
            continue


import json  # noqa: E402