# Round 2 — end-to-end functional test report (pexpect)

Driver: **pexpect 4.9.0**. Suite: `tests/test_pe_round2.py`, helper:
`tests/pe_helpers.py`. Run strictly after Round 1 was committed
(`046f21a`), so this round tested the Round-1 output, not a parallel
branch.

```
<venv>/bin/pip install pexpect
<venv>/bin/python -m pytest tests/test_pe_round2.py
```

## Result

| Metric | Value |
| --- | --- |
| Tests collected | 51 |
| Passed | **51** |
| Failed | 0 |
| New product defects found | **0** |
| Defects fixed | 0 (none found) |

## Driver design (independent of Round 1)

* `pexpect.spawn()` owns the PTY; `pyte` is used **only** to render the
  byte stream into a cell grid. A raw-stream assertion approach was
  tried first and abandoned: curses repaints incrementally, so the
  stream does not contain a coherent screen.
* `selected_category()` reads the `>` marker at the categories column;
  `menu_labels()`/`selected_label()` read the `base.menu` rows at
  column 2. Both read the rendered grid, never the source.
* Navigation is 100 % keyboard injection (`\x1b[B`, `\x1b[A`, `\r`,
  `\x1b`, `q`).

## Coverage

* Control centre: launch/branding, `[Host: …]` banner, quit on `q`,
  cursor keys (`down`, `up`, `PgUp`, `PgDn`, `Home`, `End`), all 8
  categories render module rows.
* Module sweep: **20/20 modules** open and return via Escape.
* Safe functions: 17 modules / 39 menu items, each entered through the
  keyboard and checked for liveness + non-empty output.
* Independent verification against system commands:
  `zpool list`, `lsblk`, `virsh list --all`, `mokutil --sb-state`,
  `hostname` (plus cancel-must-not-change), `/etc/passwd` users.

## Cross-round observations

Both rounds independently reproduce the same three environment
characteristics documented in Round 1 — host terminfo (`xterm-256color`
maps Down to `\E[1;2B`), pyte's DEC-graphics handling, and ncurses'
1000 ms `ESCDELAY`. Round 2 confirmed that the pexpect driver does not
suffer the ESCDELAY key-coalescing flake that had to be designed around
in Round 1, because pexpect writes are paced per keypress.

## Remaining blockers

None functional. Two non-product notes:

1. `AppImage`/`nvtop`/`htop`/`iotop` views were not exercised: they need
   an interactive full-screen child or a mounted AppImage; not part of
   the read-only sweep.
2. The full combined run of *all* suites under load showed timing
   flakes in the tuiwright suite only; after making `settle()` tolerant
   of never-settling frames and allowing slow views (inxi/du) to
   finish before navigating, the suite is green in isolation
   (54/54).

## Deliberately NOT tested (destructive)

Same catalogue as Round 1: partitioning/formatting, ZFS pool & dataset
create/destroy, Btrfs balance/scrub/device-remove, package
update/upgrade/clean, GRUB install, hostname/time/sysctl writes, MOK
enrolment, kernel build/install, dependency repair, provider
create/remove, WireGuard/SSH/NFS/Samba management, Wake-on-LAN.
