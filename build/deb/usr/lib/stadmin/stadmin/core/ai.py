"""OpenAI-compatible LLM client and AI-assisted workflow helpers.

Safety model (task requirement): the LLM never receives a shell and never
gets unrestricted root execution. It sees collected system information and
may only propose allow-listed operations (op id + args) from the stadmin
ops registry. Execution happens exclusively through the existing
prepare/confirm/helper backend after explicit user approval, and every
proposed/executed step is audit-logged.

No endpoint, model or credential is hardcoded: everything comes from the
user-managed config (~/.config/stadmin/ai.json, mode 0600) with an
optional STADMIN_AI_API_KEY environment override.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "stadmin")
CONFIG_PATH = os.path.join(CONFIG_DIR, "ai.json")
AUDIT_PATH = os.path.join(os.path.expanduser("~"), ".local", "state",
                          "stadmin", "ai-audit.log")


# ---------------------------------------------------------------- config

def load_config() -> dict:
    try:
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)
        if isinstance(cfg, dict):
            return cfg
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_config(cfg: dict) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONFIG_PATH)


def api_key(cfg: dict) -> str:
    return cfg.get("api_key") or os.environ.get("STADMIN_AI_API_KEY", "")


def _bases(cfg: dict) -> tuple[str, str]:
    """(v1 base, root base) from the configured endpoint."""
    base = (cfg.get("base_url") or "").rstrip("/")
    if not base:
        raise ValueError("LLM endpoint not configured "
                         "(Artificial Intelligence > AI Configuration)")
    if base.endswith("/v1"):
        return base, base[:-3]
    return base + "/v1", base


# ---------------------------------------------------------------- HTTP

def _request(url: str, payload: dict | None = None, key: str = "",
             timeout: int = 60) -> dict:
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/json")
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, data=data, timeout=timeout) as r:
        return json.loads(r.read().decode(errors="replace"))


def list_models(cfg: dict, timeout: int = 15) -> list[str]:
    """Model ids from an OpenAI-compatible endpoint (v1/models, /models)."""
    v1, root = _bases(cfg)
    key = api_key(cfg)
    last = None
    for url in (v1 + "/models", root + "/models"):
        try:
            data = _request(url, key=key, timeout=timeout)
            items = data.get("data") if isinstance(data, dict) else data
            return [str(m.get("id", m)) if isinstance(m, dict) else str(m)
                    for m in (items or [])]
        except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError) as e:
            last = e
    raise RuntimeError(f"model discovery failed: {last}")


def chat(cfg: dict, messages: list[dict], timeout: int = 120,
         temperature: float = 0.2) -> str:
    """One chat completion; returns the assistant message content."""
    v1, _root = _bases(cfg)
    model = cfg.get("model")
    if not model:
        raise ValueError("no model selected (AI Configuration > Discover models)")
    payload = {"model": model, "messages": messages, "stream": False,
               "temperature": temperature}
    data = _request(v1 + "/chat/completions", payload=payload,
                    key=api_key(cfg), timeout=timeout)
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"unexpected reply: {json.dumps(data)[:300]}")


def test_connection(cfg: dict, ping: bool = True) -> tuple[bool, list[str]]:
    """Discovery + optional tiny chat ping. Returns (ok, lines)."""
    lines: list[str] = []
    ok = True
    try:
        models = list_models(cfg)
        lines.append(f"OK: endpoint reachable, {len(models)} model(s): "
                     + (", ".join(models[:8]) or "(none listed)"))
    except Exception as e:  # noqa: BLE001
        ok = False
        lines.append(f"ERROR: model discovery failed: {e}")
        return ok, lines
    if ping and cfg.get("model"):
        try:
            t0 = time.time()
            reply = chat(cfg, [{"role": "user",
                                "content": "Reply with exactly: OK"}],
                         timeout=60)
            lines.append(f"OK: chat ping in {time.time() - t0:.1f}s: {reply.strip()[:80]!r}")
        except Exception as e:  # noqa: BLE001
            ok = False
            lines.append(f"ERROR: chat ping failed: {e}")
    return ok, lines


# ---------------------------------------------------------------- ops proposals

def allowed_op_names() -> list[str]:
    from stadmin.core import ops as opsmod
    opsmod.load_operations()
    return sorted(opsmod.REGISTRY)


def extract_ops(text: str) -> tuple[list[dict], list[str]]:
    """Parse proposed operations out of an LLM reply.

    Accepts a ```json fenced block or a bare JSON object containing "ops".
    Each entry must be {"op": <registered op id>, "args": {...}}; anything
    else is rejected (the LLM can never introduce arbitrary commands).
    Returns (valid_ops, rejection_reasons).
    """
    from stadmin.core import ops as opsmod
    opsmod.load_operations()
    candidate = None
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if m:
        candidate = m.group(1)
    if candidate is None:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            candidate = m.group(0)
    if candidate is None:
        return [], ["no JSON object found in the reply"]
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError as e:
        return [], [f"invalid JSON: {e}"]
    ops = data.get("ops") if isinstance(data, dict) else None
    if not isinstance(ops, list):
        return [], ["reply contains no \"ops\" list"]
    valid, rejected = [], []
    for entry in ops:
        if not isinstance(entry, dict) or not isinstance(entry.get("op"), str):
            rejected.append(f"malformed entry: {entry!r}")
            continue
        op_id = entry["op"]
        if op_id not in opsmod.REGISTRY:
            rejected.append(f"op not in allow-list: {op_id!r}")
            continue
        args = entry.get("args") or {}
        if not isinstance(args, dict):
            rejected.append(f"args must be an object for {op_id}")
            continue
        valid.append({"op": op_id, "args": args})
    return valid, rejected


# ---------------------------------------------------------------- context + audit

OPS_PROMPT = ("You assist a Linux system administrator through a terminal "
              "control centre. You may only propose allow-listed operations "
              "as JSON: {\"ops\": [{\"op\": \"<id>\", \"args\": {...}}]}. "
              "Available operation ids include: ")


def ops_prompt(ops: list[str]) -> str:
    return OPS_PROMPT + ", ".join(ops)


def gather(commands: dict[str, list[str]], limit: int = 4000) -> str:
    """Run read-only commands; format '### cmd' + output (truncated)."""
    from stadmin.core.util import run
    parts = []
    for label, argv in commands.items():
        rc, out, err = run(argv, timeout=30)
        body = (out or err).strip()
        if len(body) > limit:
            body = body[:limit] + f"\n... [truncated, rc={rc}]"
        parts.append(f"### {label} (rc={rc})\n{body}")
    return "\n\n".join(parts)


def audit(action: str, detail: str) -> None:
    """Best-effort JSONL audit trail of AI-assisted actions."""
    try:
        os.makedirs(os.path.dirname(AUDIT_PATH), exist_ok=True)
        with open(AUDIT_PATH, "a") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                "action": action, "detail": detail[:4000]}) + "\n")
    except OSError:
        pass