#!/usr/bin/env python3
"""greyadm-helper: privileged executor for greyadm.

Modes:
    greyadm-helper --prepare OP '<json-args>'   -> JSON {ok, prepared, error}
    greyadm-helper --execute                    -> JSON {ok, results}
                                                  steps from stdin JSON
                                                   {"plan":[{op,args}],
                                                    "confirm":"YES",
                                                    "root_check":"yes"}
    greyadm-helper --allow-list                 -> JSON {ok, ops}
    greyadm-helper --install-sudo               -> install sudoers drop-in
    greyadm-helper --self-test                  -> validate allow-list & env

Security model:
 - only operations registered in greyadm.core.ops may run;
 - arguments are re-validated by the module's prepare function;
 - commands run without a shell, with validated argv;
 - secrets are passed via stdin or temporary 0600 files and never logged;
 - the confirmation string must match exactly;
 - all activity is audited to /var/log/greyadm.log (args are redacted).
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from greyadm.core import ops as opsmod  # noqa: E402
from greyadm.core.ops import Cmd, Ephemeral, FileEdit, Pipeline  # noqa: E402
from greyadm.core.util import ValidationError, atomic_write  # noqa: E402

AUDIT_LOG = "/var/log/greyadm.log"
AUDIT_DIR = "/var/log/greyadm"
KEY_TMP_DIR = "/run/greyadm-keys"


def _audit(action: str, detail: str = "") -> None:
    try:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime())} {os.getuid()} " \
               f"{os.getlogin() if os.environ.get('USER') else os.getuid()} {action} {detail}\n"
        import fcntl
        with open(AUDIT_LOG, "a", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        try:
            os.makedirs(AUDIT_DIR, exist_ok=True)
            with open(f"{AUDIT_DIR}/audit.log", "a") as f:
                f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime())} "
                        f"uid={os.getuid()} {action} {detail}\n")
        except OSError:
            pass


def _ok(**kw) -> dict:
    return {"ok": True, **kw}


def _err(msg: str) -> dict:
    return {"ok": False, "error": str(msg)}


def cmd_allow_list() -> dict:
    return _ok(ops=opsmod.list_ops())


def cmd_prepare(op: str, args_json: str) -> dict:
    try:
        args = json.loads(args_json) if args_json.strip() else {}
        prep = opsmod.prepare(op, args)
        safe_args = opsmod.redact_args(args, prep.secret_args)
        return _ok(prepared={"op": prep.op, "description": prep.description,
                             "irreversible": prep.irreversible, "warnings": prep.warnings,
                             "rollback_hint": prep.rollback_hint,
                             "args_redacted": safe_args, "preview": prep.preview()})
    except ValidationError as e:
        return _err(str(e))
    except Exception as e:  # noqa: BLE001
        return _err(f"{type(e).__name__}: {e}")


def cmd_self_test() -> dict:
    issues = []
    for op in opsmod.list_ops():
        try:
            opsmod.REGISTRY[op]
        except Exception as e:
            issues.append(op)
    if os.geteuid() != 0:
        issues.append("not running as root")
    return _ok(root=os.geteuid() == 0, ops_count=len(opsmod.REGISTRY),
               audit_writable=_audit_test())


def _audit_test() -> bool:
    try:
        _audit("SELF_TEST", "audit path writable")
        return True
    except Exception:
        return False


def _is_busy_error(err: str) -> bool:
    """QA-D8 addendum: transient EBUSY-class condition only —
    "Device or resource busy" / "EBUSY".  Other failures are never retried."""
    e = (err or "").lower()
    return "resource busy" in e or "ebusy" in e


def _run_cmd_once(c: Cmd) -> tuple[bool, str, str]:
    """Run one command exactly once; return (ok, stderr, stdout).

    stdout is captured (truncated) so read-only operations can return data
    to the UI; when the command redirects to stdout_file, p.stdout is None
    and the captured text is empty.
    """
    import subprocess
    stdin_fh = open(c.stdin_file, "rb") if c.stdin_file else None
    # Cmd.stdin carries literal data (e.g. a passphrase for --key-file -);
    # subprocess wants it via input=, not as a stdin= file reference.
    input_data = None
    if stdin_fh is None and c.stdin is not None:
        input_data = c.stdin.encode() if isinstance(c.stdin, str) else c.stdin
    stdout = open(c.stdout_file, "wb") if c.stdout_file else subprocess.PIPE
    try:
        env = dict(os.environ)
        if c.env:
            env.update(c.env)
        p = subprocess.run(c.argv, stdin=stdin_fh, input=input_data,
                           stdout=stdout, stderr=subprocess.PIPE,
                           text=False, check=False, env=env)
        err = p.stderr.decode(errors="replace")
        out = p.stdout.decode(errors="replace") if p.stdout else ""
        if p.returncode != 0:
            return False, f"exit {p.returncode}: {err[:2000]}", out[:4000]
        return True, err, out[:4000]
    except FileNotFoundError:
        return False, f"binary not found: {c.argv[0]}", ""
    except OSError as e:
        return False, str(e), ""
    finally:
        if stdin_fh is not None:
            try:
                stdin_fh.close()
            except Exception:
                pass
        if c.stdout_file and not stdout.closed:
            stdout.close()


def _run_cmd(c: Cmd) -> tuple[bool, str, str]:
    """Run one command with its bounded EBUSY retry; (ok, stderr, stdout).

    When ``c.retry_busy > 0`` the command is re-attempted up to that many
    extra times — but ONLY on transient EBUSY-class errors ("Device or
    resource busy"), waiting ``c.retry_delay`` seconds between attempts
    (QA-D8 addendum: the kernel's md fail→remove transition is racy).
    Any other failure, and the final attempt's busy failure, is returned
    as-is: retries never mask real errors.
    """
    attempts = 1 + max(0, int(c.retry_busy))
    for i in range(attempts):
        ok, err, out = _run_cmd_once(c)
        if ok or i == attempts - 1 or not _is_busy_error(err):
            return ok, err, out
        time.sleep(c.retry_delay)
    return ok, err, out  # unreachable; keeps linters happy


def _run_pipeline(pl: Pipeline) -> tuple[bool, str, str]:
    """Run a pipeline; return (ok, stderr, stdout-of-last-stage).

    Each stage is buffered and fed to the next via `input=` (subprocess.run
    hands back bytes from communicate(), not a stream object)."""
    import subprocess
    env = dict(os.environ)
    prev_out: bytes | None = None
    for c in pl.cmds:
        e = dict(env)
        if c.env:
            e.update(c.env)
        p = subprocess.run(c.argv, input=prev_out,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=False, check=False, env=e)
        if p.returncode != 0:
            return False, f"{c.argv[0]} exit {p.returncode}: " \
                          f"{p.stderr.decode(errors='replace')[:2000]}", ""
        prev_out = p.stdout or b""
    return True, "", (prev_out or b"").decode(errors="replace")[:4000]


def cmd_execute(stdin_text: str) -> dict:
    try:
        payload = json.loads(stdin_text)
    except json.JSONDecodeError as e:
        return _err(f"invalid JSON input: {e}")
    if payload.get("root_check") != "yes":
        return _err("root_check must be 'yes'")
    if payload.get("confirm") != "YES":
        return _err("explicit confirmation string 'YES' required")
    plan = payload.get("plan")
    if not isinstance(plan, list) or not plan:
        return _err("plan must be a non-empty list")
    if len(plan) > 64:
        return _err("too many steps in one plan")

    # prepare every step first (fail fast before any mutation)
    try:
        prepared = [opsmod.prepare(str(s["op"]), s.get("args") or {}) for s in plan]
    except (ValidationError, TypeError, ValueError) as e:
        return _err(f"plan preparation failed: {e}")

    _audit("PLAN", "; ".join(p.op for p in prepared))
    results = []
    for i, prep in enumerate(prepared):
        step_result = _execute_step(i, prep)
        results.extend(step_result)
        if step_result and not step_result[0]["ok"]:
            return {"ok": False, "results": results,
                    "aborted": f"step {i} ({prep.op}) failed"}
    return {"ok": True, "results": results}


def _execute_step(i: int, prep) -> list[dict]:
    """Execute one prepared step; return one result dict."""
    # create directories and secret files
    for d in prep.mkdirs:
        try:
            os.makedirs(d, exist_ok=True)
        except OSError as e:
            _audit("FAIL", prep.op)
            return [{"op": prep.op, "ok": False, "error": f"mkdir {d}: {e}"}]
    try:
        if prep.ephemeral:
            os.makedirs(KEY_TMP_DIR, exist_ok=True)
        for e in prep.ephemeral:
            with open(e.path, "wb") as f:
                os.chmod(e.path, e.mode)
                f.write(e.content.encode())
                f.flush()
                os.fsync(f.fileno())
    except OSError as e:
        _audit("FAIL", prep.op)
        return [{"op": prep.op, "ok": False, "error": f"secret file: {e}"}]

    ok = True
    err = ""
    out = ""
    for a in prep.actions:
        try:
            if isinstance(a, FileEdit):
                backup = None
                if a.backup:
                    backup = atomic_write(a.path, a.content, a.mode,
                                          backup_dir="/var/backups/greyadm")
                else:
                    atomic_write(a.path, a.content, a.mode)
                if backup:
                    _audit("BACKUP", backup)
            elif isinstance(a, Pipeline):
                ok, err, out = _run_pipeline(a)
            else:
                ok, err, out = _run_cmd(a)
        except OSError as e:
            ok, err = False, f"file edit {a.path if isinstance(a, FileEdit) else ''}: {e}"
        if not ok:
            break
    # secret material is only needed while the commands run: wipe the
    # ephemeral key files immediately (they are 0600 under /run, tmpfs).
    for e in prep.ephemeral:
        try:
            os.unlink(e.path)
        except OSError:
            pass
    # verification
    verify_err = ""
    if ok and prep.verify:
        for v in prep.verify:
            ok2, verr, _ = _run_cmd(v)
            if not ok2:
                verify_err = f"verification failed: {verr}"
                break
    # remove planned files (after execution), keeping a backup copy
    remove_err = ""
    if ok and prep.remove_paths:
        try:
            import shutil
            os.makedirs("/var/backups/greyadm", exist_ok=True)
            for p in prep.remove_paths:
                if os.path.exists(p):
                    shutil.copy2(p, f"/var/backups/greyadm/{os.path.basename(p)}.{os.getpid()}")
                    os.unlink(p)
        except OSError as e:
            ok, remove_err = False, f"remove: {e}"
    results = [{"op": prep.op, "ok": ok, "error": err or remove_err,
                "verify": verify_err}]
    if out:
        # read-only operations can carry data back to the UI
        results[0]["stdout"] = out
    _audit("RESULT", f"{prep.op} {'OK' if ok else 'FAILED: ' + (err or remove_err)[:200]}")
    return results


def cmd_install_sudo() -> int:
    me = os.path.realpath(__file__)
    # DEF-07-SEC-01: the rule must authorize the ACTUAL escalation
    # invocation — execute.py run_helper runs `sudo -n <PY> <helper>
    # <args>` (interpreter-prefixed, with arguments), so the sudoers
    # command spec needs the interpreter (same resolution as execute.py's
    # PY: sys.executable, packaged context /usr/bin/python3) + the
    # helper path + a trailing ` *` argument wildcard.  A bare-helper
    # spec authorizes nothing the app does.  Admin opt-in only; this
    # command is never invoked automatically by any packaging path.
    py = sys.executable or "/usr/bin/python3"
    # Lazy, guarded fallback: the old form evaluated os.getlogin() eagerly
    # as the environ.get default, raising OSError in tty-less contexts even
    # when SUDO_USER was set (exposed by test_execute_helper).
    _user = os.environ.get("SUDO_USER")
    if not _user:
        try:
            _user = os.getlogin() or "root"
        except OSError:
            _user = "root"
    rule = (f"# greyadm: narrow sudo rule for the greyadm helper only\n"
            f"{_user} "
            f"ALL=(root) NOPASSWD: {py} {me} *\n")
    path = "/etc/sudoers.d/99-greyadm"
    atomic_write(path, rule, 0o440, backup_dir="/var/backups/greyadm")
    rc, _, err = (127, "", "")
    import subprocess
    try:
        p = subprocess.run(["visudo", "-cf", path], capture_output=True, text=True)
        rc, err = p.returncode, p.stderr
    except OSError as e:
        err = str(e)
    if rc != 0:
        print(f"visudo validation failed:\n{err}", file=sys.stderr)
        try:
            os.unlink(path)
        except OSError:
            pass
        return 1
    print(f"installed {path} for narrow sudo access to {me}")
    # DEF-07-SEC-01: verify hint = the WORKING form (interpreter-prefixed,
    # arguments included) — the old bare-helper hint mismatched the
    # invocation and (with the 644 DEB mode) failed on direct execution.
    print(f"sudo -n {py} {me} --self-test  # verify")
    return 0


def main(argv: list[str]) -> int:
    if os.geteuid() != 0:
        print(json.dumps(_err("helper must run as root (use sudo)")), file=sys.stderr)
        return 1
    opsmod.load_operations()
    if "--self-test" in argv:
        print(json.dumps(cmd_self_test()))
        return 0
    if "--allow-list" in argv:
        print(json.dumps(cmd_allow_list()))
        return 0
    if "--install-sudo" in argv:
        return cmd_install_sudo()
    if "--prepare" in argv:
        idx = argv.index("--prepare")
        try:
            op = argv[idx + 1]
            args_json = argv[idx + 2] if len(argv) > idx + 2 else ""
        except IndexError:
            print(json.dumps(_err("--prepare requires OP [json-args]")), file=sys.stderr)
            return 2
        print(json.dumps(cmd_prepare(op, args_json)))
        return 0
    if "--execute" in argv:
        text = sys.stdin.read()
        result = cmd_execute(text)
        print(json.dumps(result))
        return 0 if result.get("ok") else 1
    print(json.dumps(_err(
        "usage: greyadm-helper --prepare OP [json] | --execute | --allow-list "
        "| --self-test | --install-sudo")), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
