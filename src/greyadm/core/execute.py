"""Client side: prepare an operation, preview it, ask for confirmation,
execute through the privileged helper, verify results."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

from greyadm.core import ops as opsmod
from greyadm.core.util import ValidationError

HERE = os.path.dirname(os.path.abspath(__file__))
# helper.py lives next to execute.py (core/) in both the source tree and the
# installed package layout.
HELPER = os.path.join(HERE, "helper.py")
INSTALLED_HELPER = "/usr/lib/greyadm/greyadm/core/helper.py"
PY = sys.executable or "/usr/bin/python3"


def helper_available() -> bool:
    return os.path.exists(HELPER) or os.path.exists(INSTALLED_HELPER)


def run_helper(args: list[str], stdin: str | None = None, sudo: bool = True,
               timeout: int = 120) -> dict:
    helper = HELPER if os.path.exists(HELPER) else INSTALLED_HELPER
    if os.geteuid() == 0:
        argv = [PY, helper] + args
    elif sudo:
        argv = ["sudo", "-n", PY, helper] + args
    else:
        return {"ok": False, "error": "privileged operation requires root"}
    # Security model (0.7): installing GreyADM never auto-grants
    # privileges; a non-root privileged op relies on an admin-authorized
    # sudoers rule.  When elevation is unavailable or refused, say so
    # informatively (nothing is executed) instead of an opaque stderr.
    elevation_hint = (
        "privileged operation requires root or an admin-authorized "
        "sudoers rule; hint: run "
        "`python3 /usr/lib/greyadm/greyadm/core/helper.py --install-sudo` "
        "as admin, or add a rule via visudo; root invocation works directly")
    try:
        p = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "helper timed out"}
    except FileNotFoundError:
        return {"ok": False,
                "error": f"{elevation_hint} (sudo command not found on this system)"}
    out = p.stdout.strip()
    if not out:
        err = p.stderr
        if p.returncode != 0 and any(tok in err for tok in
                                     ("sudo:", "password is required", "not allowed")):
            return {"ok": False,
                    "error": f"{elevation_hint} (elevation refused: {err[:200]})"}
        return {"ok": False, "error": f"helper produced no output: {err[:500]}"}
    try:
        return json.loads(out.splitlines()[-1])
    except json.JSONDecodeError:
        return {"ok": False, "error": f"invalid helper output: {out[:500]}"}


def prepare_local(op: str, args: dict) -> dict:
    """Prepare without privilege; returns the same shape as the helper."""
    try:
        opsmod.load_operations()
        prep = opsmod.prepare(op, args)
        return {"ok": True, "prepared": {
            "op": prep.op, "description": prep.description,
            "irreversible": prep.irreversible, "warnings": prep.warnings,
            "rollback_hint": prep.rollback_hint,
            "args_redacted": opsmod.redact_args(args, prep.secret_args),
            "preview": prep.preview()}}
    except (ValidationError, Exception) as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def plan_execute(plan: list[dict], ui_confirm) -> dict:
    """Execute a prepared plan through the helper.

    ui_confirm(text) -> bool must be called before execution.
    """
    if not plan:
        return {"ok": False, "error": "empty plan"}
    # prepare each step locally first for preview
    preps = []
    for i, step in enumerate(plan):
        res = prepare_local(step["op"], step.get("args") or {})
        if not res["ok"]:
            return res
        preps.append(res["prepared"])
    preview = "\n\n".join(p["preview"] for p in preps)
    text = ("Execute this plan?\n\n" + preview + "\n\nType 'YES' to proceed, anything else cancels: ")
    if not ui_confirm(text):
        return {"ok": False, "error": "cancelled by user", "cancelled": True}
    payload = json.dumps({"root_check": "yes", "confirm": "YES",
                          "plan": plan})
    return run_helper(["--execute"], stdin=payload)
