# Design: classic YaST blue ncurses interface (0.2.6)

Date: 2026-12-18
Status: implemented

## Intent

Make the STAdmin ncurses control centre look and behave like the classic
YaST text-mode interface (references: openSUSE Leap 15.1 "YaST in Text
Mode" chapter; screenshots yast2_ncurses_main.png / hypervisor-and-tools.png)
while keeping STAdmin's identity, all seven categories and all existing
functionality.

## Visual reference (extracted from the reference screenshots)

- background `#3465a4` (blue) → curses `COLOR_BLUE`
- selection `#06989a` (cyan) bg with `#2e3436` (dark) text → pair 6
- normal text aluminium/white → pair 5; key hints yellow `#fce94f` → pair 4
- active frame border bold white, inactive frame cyan
- errors white-on-red (pair 3), success green (pair 2)

## Approach

Chosen: restyle the existing widget layer (`stadmin/modules/base.py`) and
rewrite the control centre as the classic two-frame main window. Rejected:
a new UI framework (architectural redesign, explicitly out of scope) and
per-module restyling (duplicated, inconsistent).

Decisions (mine, per task constraints):

- `menu()` signature reordered to `(stdscr, title, items, colors_ok=True,
  start=0)`: fixes the start-at-index-1 bug at every call site at once; no
  caller passed `start` positionally (verified by grep).
- Control centre: left categories frame + right modules frame, Tab/→/←
  switch frames, Enter opens, Esc/q backs out and quits from the left
  frame (replaces the old "Quit" list entry; quit functionality retained).
- `ui/ncurses.py` (read-only `yast tui` viewer) left as-is: separate
  screen, out of the reported scope, has its own tests.
- Column layout in search_menu/list_view computed per cell to stop
  label/description overlap (seen with Docker/Podman names).
- Monochrome fallback preserved for color-less terminals; 60x12 minimum
  size with message.

## Files

- `src/stadmin/modules/base.py` — widget layer restyle + menu signature
- `src/stadmin/ui/control_centre.py` — two-frame main window
- `tests/test_ui.py` — regression tests

## Verification

Unit tests (28 total) + tmux end-to-end navigation (ordinary terminal and
TERM=xterm-256color SSH-style session), screenshots via tmux
capture-pane rendered to PNG.

### Locale / box-drawing finding

Python's curses does not call `setlocale`; all three entry points
(`ui/control_centre.py`, `__main__.py::_open_module`, `ui/ncurses.py::run_tui`)
now call `locale.setlocale(locale.LC_ALL, "")`. On xterm-family TERMs
ncurses then uses the terminfo ACS escape sequence (`ESC(0` ... `ESC(B`,
verified at byte level via `script` capture) — correct on real xterm-class
SSH terminals; tmux/screen TERMs emit Unicode box characters directly.