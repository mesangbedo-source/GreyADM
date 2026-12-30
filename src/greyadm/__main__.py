"""CLI entry point for the greyadm suite.

Usage:
  greyadm                      open the NCurses control centre
  greyadm <module>             open one module directly (e.g. greyadm partitioner)
  greyadm report               read-only inventory to stdout
  greyadm json                 machine-readable snapshot
  greyadm tui                  read-only ncurses inventory viewer
  greyadm ops                  list allow-listed privileged operations
  greyadm prepare <op> <json>  preview a privileged operation (no execution)
  greyadm execute <json>       execute a confirmed plan through the helper
"""
from __future__ import annotations

import json
import sys

from greyadm.inventory import collect_snapshot
from greyadm.render import render
from greyadm.core import ops as opsmod
from greyadm.core.execute import prepare_local, run_helper


def _open_module(name: str) -> int:
    import curses
    try:
        import locale
        locale.setlocale(locale.LC_ALL, "")
    except Exception:
        pass
    from greyadm.modules import load_all, get as get_module
    from greyadm.modules.base import ModuleContext, init_colors, menu, message_box

    load_all()
    mod = get_module(name)
    if not mod:
        print(f"unknown module: {name}", file=sys.stderr)
        return 2

    def _run(stdscr):
        colors_ok = init_colors(stdscr)
        snap = collect_snapshot()
        ctx = ModuleContext(stdscr, lambda: snap)
        ctx._colors = colors_ok
        while True:
            mod["run"](ctx)

    try:
        curses.wrapper(_run)
    except KeyboardInterrupt:
        pass
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    cmd = argv[0] if argv else None

    if cmd is None:
        from greyadm.ui.control_centre import main as cc_main
        return cc_main([])

    if cmd in ("report", "json", "tui"):
        snap = collect_snapshot()
        if cmd == "json":
            print(json.dumps(snap, indent=2))
        elif cmd == "report":
            print(render(snap), end="")
        else:
            from greyadm.ui.ncurses import run_tui
            run_tui(snap)
        return 0

    if cmd == "ops":
        opsmod.load_operations()
        print(json.dumps(opsmod.op_meta(), indent=2))
        return 0

    if cmd == "prepare":
        if len(argv) < 2:
            print("usage: greyadm prepare <op> [json-args]", file=sys.stderr)
            return 2
        args = json.loads(argv[2]) if len(argv) > 2 else {}
        res = prepare_local(argv[1], args)
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    if cmd == "execute":
        if len(argv) < 2:
            print("usage: greyadm execute <json-plan>", file=sys.stderr)
            return 2
        payload = argv[1]
        if not payload.strip().startswith("{"):
            with open(payload) as f:
                payload = f.read()
        data = json.loads(payload)
        data.setdefault("root_check", "yes")
        print(json.dumps(run_helper(["--execute"], stdin=json.dumps(data)), indent=2))
        return 0

    if cmd == "modules":
        from greyadm.modules import load_all, MODULES
        load_all()
        for m in MODULES:
            print(f"{m['key']:<16} {m['category']:<16} {m['title']}")
        return 0

    # direct module invocation: greyadm <module>
    from greyadm.modules import load_all, get as get_module
    load_all()
    if get_module(cmd):
        return _open_module(cmd)

    print(f"usage: greyadm [module|report|json|tui|ops|prepare|execute|modules]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
