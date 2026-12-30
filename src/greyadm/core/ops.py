"""Typed privileged-operation framework.

A module never executes a command directly. It builds a Plan containing
steps (op_id + validated arguments). The helper prepares each step into
concrete argv lists and/or safe file edits, previews them, and only after
explicit confirmation executes them without a shell.

No operation accepts an arbitrary command line or shell string.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Callable

from greyadm.core.util import ValidationError, shlex_join


@dataclass
class Cmd:
    argv: list[str]
    stdin: str | None = None
    stdin_file: str | None = None
    env: dict | None = None
    stdout_file: str | None = None
    append: bool = False
    # Bounded retry (QA-D8 addendum): extra attempts on transient
    # EBUSY-class errors ONLY ("Device or resource busy"); any other
    # failure is returned immediately.  Implemented in helper._run_cmd.
    retry_busy: int = 0
    retry_delay: float = 1.0


@dataclass
class Pipeline:
    """A fixed, allow-listed pipeline of commands (no shell)."""
    cmds: list[Cmd]


@dataclass
class Ephemeral:
    """Temporary secret file created for one command and removed afterwards."""
    path: str
    content: str
    mode: int = 0o600


@dataclass
class FileEdit:
    path: str
    content: str | bytes
    mode: int | None = None
    backup: bool = True
    description: str = ""
    secret: bool = False

    def diff_preview(self, limit: int = 20) -> str:
        from greyadm.core.util import safe_read
        if self.secret:
            return f"edit sensitive file: {self.path}" + (f" ({self.description})" if self.description else "") + "\n  (content redacted)"
        old = safe_read(self.path)
        new = self.content.decode(errors="replace") if isinstance(self.content, bytes) else self.content
        old_lines = old.splitlines()
        new_lines = new.splitlines()
        out = [f"edit file: {self.path}" + (f" ({self.description})" if self.description else "")]
        # compact line-based diff
        changed = 0
        import difflib
        for line in difflib.unified_diff(old_lines, new_lines, fromfile="current",
                                         tofile="proposed", lineterm="", n=1):
            out.append("  " + line)
            changed += 1
            if changed >= limit:
                out.append("  ... (diff truncated)")
                break
        if not changed:
            out.append("  (no content change)")
        return "\n".join(out)


@dataclass
class Prepared:
    op: str
    args: dict
    description: str
    actions: list[Cmd | FileEdit] = field(default_factory=list)
    irreversible: bool = False
    rollback_hint: str = ""
    verify: list[Cmd] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    mkdirs: list[str] = field(default_factory=list)
    remove_paths: list[str] = field(default_factory=list)
    ephemeral: list[Ephemeral] = field(default_factory=list)
    secret_args: tuple[str, ...] = ()

    def preview(self) -> str:
        lines = [f"[{self.op}] {self.description or ''}".rstrip()]
        if self.irreversible:
            lines.append("  RISK: IRREVERSIBLE - data loss possible; explicit confirmation required")
        for w in self.warnings:
            lines.append(f"  WARNING: {w}")
        for a in self.actions:
            if isinstance(a, Pipeline):
                lines.append("  $ " + " | ".join(
                    redact_argv(c.argv, self.secret_args) for c in a.cmds))
                continue
            if isinstance(a, Cmd):
                suffix = f" > {a.stdout_file}" if a.stdout_file else ""
                lines.append("  $ " + redact_argv(a.argv, self.secret_args) + suffix)
                if a.stdin or a.stdin_file:
                    lines.append("    <input via " + (a.stdin_file or "stdin") + ">")
            else:
                lines.append("  " + a.diff_preview().replace("\n", "\n  "))
        for path in self.remove_paths:
            lines.append(f"  remove file: {path}")
        for path in self.mkdirs:
            lines.append(f"  create directory: {path}")
        if self.rollback_hint:
            lines.append(f"  Rollback: {self.rollback_hint}")
        prep = self
        # secret file edits are shown redacted through diff_preview
        return "\n".join(lines)


@dataclass
class OpSpec:
    name: str
    prepare: Callable[[dict], Prepared]
    mutates: bool = True
    irreversible: bool = False
    secret_keys: tuple[str, ...] = ()


REGISTRY: dict[str, OpSpec] = {}


def register(name: str, *, mutates: bool = True, irreversible: bool = False,
             secret_keys: tuple[str, ...] = ()):
    def deco(fn: Callable[[dict], Prepared]):
        if name in REGISTRY:
            raise RuntimeError(f"duplicate op: {name}")
        REGISTRY[name] = OpSpec(name, fn, mutates=mutates,
                                irreversible=irreversible, secret_keys=secret_keys)
        return fn
    return deco


def redact_args(args: dict, secret_keys: tuple[str, ...]) -> dict:
    out = {}
    for k, v in (args or {}).items():
        if k in secret_keys or "password" in k.lower() or "passphrase" in k.lower() \
                or "secret" in k.lower() or "private_key" in k.lower() or k.lower().endswith("psk"):
            out[k] = "<redacted>"
        elif isinstance(v, dict):
            out[k] = redact_args(v, secret_keys)
        else:
            out[k] = v
    return out


def redact_argv(argv: list[str], secret_args: tuple[str, ...] = ()) -> str:
    """Render argv, hiding values that follow secret argument flags."""
    secret_flags = {f"--{k.replace('_', '-')}" for k in secret_args}
    out, hide = [], False
    for a in argv:
        if hide:
            out.append("<redacted>")
            hide = False
            continue
        out.append(str(a))
        if str(a) in secret_flags:
            hide = True
    return shlex_join(out)


def prepare(op: str, args: dict) -> Prepared:
    spec = REGISTRY.get(op)
    if not spec:
        raise ValidationError(f"operation not allow-listed: {op}")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ValidationError(f"op {op}: arguments must be an object")
    prep = spec.prepare(dict(args))
    if spec.irreversible:
        prep.irreversible = True
    prep.op = op
    prep.args = args
    prep.secret_args = tuple(spec.secret_keys)
    return prep


def load_operations() -> None:
    """Import operation modules so they register themselves."""
    from greyadm.core import ops_storage, ops_software, ops_system, ops_network, ops_users, ops_virt  # noqa: F401


def list_ops() -> list[str]:
    load_operations()
    return sorted(REGISTRY)


def op_meta() -> list[dict]:
    load_operations()
    return [{"name": s.name, "mutates": s.mutates, "irreversible": s.irreversible,
             "secret_keys": list(s.secret_keys)} for s in REGISTRY.values()]


def require_root() -> None:
    if os.geteuid() != 0:
        raise ValidationError("privileged operation requires root")
