"""LLM client (multi-provider) and AI-assisted workflow helpers.

Protocols (verified against official API docs):
- openai / openai-compatible: POST {base}/chat/completions (Bearer key),
  GET {base}/models.  Covers OpenAI, DeepSeek, Ollama, LM Studio, Basalt,
  llama.cpp, vLLM, Strata and similar engines.
- anthropic: POST {base}/v1/messages with x-api-key + anthropic-version
  headers; GET {base}/v1/models.
- gemini: POST {base}/models/{model}:generateContent with x-goog-api-key;
  GET {base}/models.

Safety model: the LLM never receives a shell. It may only propose
allow-listed operations (op id + args) from the greyadm ops registry;
execution goes through the existing prepare/confirm/helper backend after
explicit user approval. Credentials are stored 0600, masked in displays,
and redacted from logs/audit/diagnostics. Nothing (endpoint, model, key)
is hardcoded as a default.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "greyadm")
# Pre-rename config locations, read as fallbacks so saved providers survive
# the naming transitions stadmin -> yaist -> greyadm (never written to).
YAIST_CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "yaist")
LEGACY_CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "stadmin")
CONFIG_PATH = os.path.join(CONFIG_DIR, "ai.json")
YAIST_CONFIG_PATH = os.path.join(YAIST_CONFIG_DIR, "ai.json")
LEGACY_CONFIG_PATH = os.path.join(LEGACY_CONFIG_DIR, "ai.json")
AUDIT_PATH = os.path.join(os.path.expanduser("~"), ".local", "state",
                          "greyadm", "ai-audit.log")

# Built-in provider presets: (default API URL, protocol). All editable.
PROVIDERS = {
    "OpenAI": ("https://api.openai.com/v1", "openai"),
    "Anthropic": ("https://api.anthropic.com", "anthropic"),
    "Google Gemini": ("https://generativelanguage.googleapis.com/v1beta", "gemini"),
    "DeepSeek": ("https://api.deepseek.com", "openai-compatible"),
    "Ollama": ("http://localhost:11434/v1", "openai-compatible"),
    "LM Studio": ("http://localhost:1234/v1", "openai-compatible"),
    "Custom Provider": ("", "openai-compatible"),
}
PROTOCOLS = ("openai", "openai-compatible", "anthropic", "gemini")
ANTHROPIC_VERSION = "2023-06-01"


# ---------------------------------------------------------------- config

def load_config() -> dict:
    """Load provider config; migrate the legacy flat format transparently.

    Reads the current path first, falling back to the pre-rename yaist and
    stadmin paths so saved providers survive the naming transitions.
    """
    cfg = None
    for path in (CONFIG_PATH, YAIST_CONFIG_PATH, LEGACY_CONFIG_PATH):
        try:
            with open(path) as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg = data
                break
        except (OSError, json.JSONDecodeError):
            continue
    if cfg is None:
        return {"providers": [], "active": None}
    if "providers" not in cfg:
        # legacy flat {base_url, model, api_key}
        legacy = {k: v for k, v in cfg.items() if k in ("base_url", "model", "api_key")}
        cfg = {"providers": [dict({"name": "default", "protocol": "openai-compatible",
                                   "base_url": legacy.get("base_url", ""),
                                   "api_key": legacy.get("api_key", ""),
                                   "model": legacy.get("model", "")})]
                       if legacy.get("base_url") else [],
               "active": "default" if legacy.get("base_url") else None}
    cfg.setdefault("providers", [])
    cfg.setdefault("active", None)
    return cfg


def save_config(cfg: dict) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONFIG_PATH)


def active_provider(cfg: dict | None = None) -> dict | None:
    cfg = cfg if cfg is not None else load_config()
    for p in cfg.get("providers", []):
        if p.get("name") == cfg.get("active"):
            return p
    return None


def mask_secret(key: str) -> str:
    if not key:
        return "(not set)"
    if len(key) > 12:
        return key[:4] + "..." + key[-4:]
    return "(set)"


def _redact(obj):
    """Recursively redact credential values for logs/audit/display."""
    if isinstance(obj, dict):
        return {k: ("***" if "key" in k.lower() or "secret" in k.lower()
                    else _redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    if isinstance(obj, str):
        return obj
    return obj


# ---------------------------------------------------------------- HTTP

def _request(url: str, payload: dict | None = None, headers: dict | None = None,
             timeout: int = 60) -> dict:
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, data=data, timeout=timeout) as r:
        return json.loads(r.read().decode(errors="replace"))


def _norm_base(prov: dict) -> str:
    base = (prov.get("base_url") or "").rstrip("/")
    if not base:
        raise ValueError("provider API URL not configured")
    return base


def _to_anthropic(messages: list[dict]) -> tuple[str, list[dict]]:
    system = "\n\n".join(m["content"] for m in messages if m.get("role") == "system")
    conv = [{"role": m["role"], "content": m["content"]}
            for m in messages if m.get("role") in ("user", "assistant")]
    return system, conv


def _to_gemini(messages: list[dict]) -> tuple[dict | None, list[dict]]:
    sysparts = [m["content"] for m in messages if m.get("role") == "system"]
    sysi = {"parts": [{"text": "\n\n".join(sysparts)}]} if sysparts else None
    contents = []
    for m in messages:
        if m.get("role") == "system":
            continue
        role = "model" if m.get("role") == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": m["content"]}]})
    return sysi, contents


def list_models(prov: dict, timeout: int = 15) -> list[str]:
    """Model ids via the provider's API where supported."""
    base = _norm_base(prov)
    proto = prov.get("protocol", "openai-compatible")
    key = prov.get("api_key") or ""
    if proto == "anthropic":
        url = base + "/v1/models" if not base.endswith("/v1") else base + "/models"
        data = _request(url, headers={"x-api-key": key,
                                      "anthropic-version": ANTHROPIC_VERSION},
                        timeout=timeout)
        return [str(m.get("id")) for m in (data.get("data") or [])]
    if proto == "gemini":
        data = _request(base + "/models", headers={"x-goog-api-key": key},
                        timeout=timeout)
        out = []
        for m in data.get("models", []):
            name = str(m.get("name", ""))
            out.append(name[len("models/"):] if name.startswith("models/") else name)
        return out
    # openai / openai-compatible
    url = base + "/models" if base.endswith("/v1") else base + "/v1/models"
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    data = _request(url, headers=headers, timeout=timeout)
    items = data.get("data") if isinstance(data, dict) else data
    return [str(m.get("id", m)) if isinstance(m, dict) else str(m)
            for m in (items or [])]


def chat(prov: dict, messages: list[dict], timeout: int = 120,
         temperature: float = 0.2) -> str:
    """One completion; protocol-dispatched."""
    base = _norm_base(prov)
    model = prov.get("model")
    if not model:
        raise ValueError("no model selected for this provider")
    proto = prov.get("protocol", "openai-compatible")
    key = prov.get("api_key") or ""
    if proto == "anthropic":
        url = base + "/v1/messages" if not base.endswith("/v1") else base + "/messages"
        system, conv = _to_anthropic(messages)
        payload = {"model": model, "max_tokens": 4096, "messages": conv}
        if system:
            payload["system"] = system
        data = _request(url, payload=payload,
                        headers={"x-api-key": key,
                                 "anthropic-version": ANTHROPIC_VERSION},
                        timeout=timeout)
        try:
            return "".join(p.get("text", "") for p in data.get("content", [])
                           if p.get("type") == "text")
        except (KeyError, TypeError):
            raise RuntimeError(f"unexpected reply: {json.dumps(data)[:300]}")
    if proto == "gemini":
        url = f"{base}/models/{model}:generateContent"
        sysi, contents = _to_gemini(messages)
        payload: dict = {"contents": contents}
        if sysi:
            payload["systemInstruction"] = sysi
        data = _request(url, payload=payload,
                        headers={"x-goog-api-key": key}, timeout=timeout)
        try:
            return "".join(p.get("text", "") for p in
                           data["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError, TypeError):
            raise RuntimeError(f"unexpected reply: {json.dumps(data)[:300]}")
    # openai / openai-compatible
    url = base + "/chat/completions" if base.endswith("/v1") else base + "/v1/chat/completions"
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    data = _request(url, payload={"model": model, "messages": messages,
                                  "stream": False, "temperature": temperature},
                    headers=headers, timeout=timeout)
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"unexpected reply: {json.dumps(data)[:300]}")


def test_connection(prov: dict, ping: bool = True) -> tuple[bool, list[str]]:
    lines: list[str] = []
    try:
        models = list_models(prov)
        lines.append(f"OK: endpoint reachable, {len(models)} model(s): "
                     + (", ".join(models[:8]) or "(none listed)"))
    except Exception as e:  # noqa: BLE001
        return False, [f"ERROR: model discovery failed: {e}"]
    if ping and prov.get("model"):
        try:
            t0 = time.time()
            reply = chat(prov, [{"role": "user", "content": "Reply with exactly: OK"}],
                         timeout=60)
            lines.append(f"OK: chat ping in {time.time() - t0:.1f}s: {reply.strip()[:80]!r}")
        except Exception as e:  # noqa: BLE001
            return False, lines + [f"ERROR: chat ping failed: {e}"]
    return True, lines


# Backwards-compatible shims (old flat-config call sites)
def _bases(cfg):
    prov = active_provider(cfg) or {}
    if not prov.get("base_url"):
        raise ValueError("LLM endpoint not configured")
    base = prov["base_url"].rstrip("/")
    return (base, base[:-3] if base.endswith("/v1") else base)


def api_key(cfg) -> str:
    prov = active_provider(cfg) or {}
    return prov.get("api_key") or os.environ.get("GREYADM_AI_API_KEY") \
        or os.environ.get("YAIST_AI_API_KEY") \
        or os.environ.get("STADMIN_AI_API_KEY", "")


# ---------------------------------------------------------------- ops proposals

def extract_ops(text: str) -> tuple[list[dict], list[str]]:
    """Parse proposed operations out of an LLM reply; allow-list enforced."""
    from greyadm.core import ops as opsmod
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


OPS_PROMPT = ("You assist a Linux system administrator through a terminal "
              "control centre. You may only propose allow-listed operations "
              "as JSON: {\"ops\": [{\"op\": \"<id>\", \"args\": {...}}]}. "
              "Available operation ids include: ")


def ops_prompt(ops: list[str]) -> str:
    return OPS_PROMPT + ", ".join(ops)


# ---------------------------------------------------------------- context + audit

def gather(commands: dict[str, list[str]], limit: int = 4000) -> str:
    """Run read-only commands; format '### cmd' + output (truncated)."""
    from greyadm.core.util import run
    parts = []
    for label, argv in commands.items():
        rc, out, err = run(argv, timeout=30)
        body = (out or err).strip()
        if len(body) > limit:
            body = body[:limit] + f"\n... [truncated, rc={rc}]"
        parts.append(f"### {label} (rc={rc})\n{body}")
    return "\n\n".join(parts)


def audit(action: str, detail: str) -> None:
    """Best-effort JSONL audit trail; credentials are redacted."""
    try:
        os.makedirs(os.path.dirname(AUDIT_PATH), exist_ok=True)
        entry = _redact({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                         "action": action, "detail": detail[:4000]})
        with open(AUDIT_PATH, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- AI OK loop

AI_OK_SYSTEM = ("You are an AI operations assistant inside a terminal system "
                "administration tool. Pursue the stated objective on the "
                "target machine using ONLY allow-listed operations, emitting "
                "{\"ops\": [{\"op\": \"<id>\", \"args\": {...}}]}. Use the "
                "history of previous attempts (including their failures) to "
                "inform the next step; never repeat an identical failing "
                "attempt. Never propose destructive removals unless the "
                "objective explicitly requires them. When the objective is "
                "achieved or genuinely blocked, reply with a plain-text "
                "summary instead of ops JSON.")


def run_ai_ok(stdscr, ctx, objective: str, context_fn, allowed_ops: list[str],
              max_rounds: int = 5, target_label: str = "Local",
              chat_fn=None) -> tuple[bool, list[str]]:
    """AI OK: iterative investigate -> propose -> approved-execute -> verify.

    context_fn() collects current machine state; execution of each proposed
    op goes through prepare/confirm/helper with explicit user approval.
    chat_fn(messages, timeout) is injectable for tests.
    Returns (solved, report_lines).
    """
    from greyadm.core.execute import prepare_local, run_helper
    from greyadm.modules import base

    _chat = chat_fn if chat_fn is not None else chat

    colors_ok = ctx._colors
    prov = active_provider()
    if not prov or not prov.get("base_url"):
        base.message_box(stdscr, "AI OK",
                         ["No LLM provider configured.",
                          "Open Artificial Intelligence > AI Configuration."],
                         colors_ok)
        return False, ["no provider configured"]

    history: list[str] = []
    attempted: set[tuple] = set()
    report: list[str] = [f"objective: {objective}", f"target: {target_label}"]

    def _exec(op_entry: dict) -> str:
        res = prepare_local(op_entry["op"], op_entry["args"])
        if not res["ok"]:
            return f"REJECTED by validation: {res['error']}"
        prep = res["prepared"]
        if prep["irreversible"]:
            if not base._double_confirm(stdscr, prep, colors_ok):
                return "cancelled by user (irreversible)"
        elif not base.confirm(stdscr, "Execute this operation? " + prep["description"],
                              colors_ok):
            return "cancelled by user"
        payload = json.dumps({"root_check": "yes", "confirm": "YES",
                              "plan": [{"op": op_entry["op"], "args": op_entry["args"]}]})
        result = run_helper(["--execute"], stdin=payload)
        if result.get("ok"):
            return f"success: {json.dumps(_redact(result))[:600]}"
        return f"failure: {json.dumps(_redact(result))[:600]}"

    for rnd in range(1, max_rounds + 1):
        context = context_fn()
        messages = [
            {"role": "system", "content":
             AI_OK_SYSTEM + " Available operation ids: " + ", ".join(allowed_ops)},
            {"role": "user", "content":
             f"Target machine: {target_label}\nObjective: {objective}\n\n"
             f"Current state:\n{context}\n\n"
             f"Attempt history:\n" + ("\n".join(history) if history else "(none)")},
        ]
        try:
            reply = _chat(prov, messages, timeout=180)
        except Exception as e:  # noqa: BLE001
            report.append(f"ERROR round {rnd}: {e}")
            base.message_box(stdscr, "AI OK", report + [f"ERROR: {e}"], colors_ok)
            return False, report
        ops, rejected = extract_ops(reply)
        fresh = []
        for o in ops:
            sig = (o["op"], json.dumps(o["args"], sort_keys=True))
            if sig in attempted:
                rejected.append(f"duplicate attempt skipped: {o['op']}")
                continue
            attempted.add(sig)
            fresh.append(o)
        for r in rejected:
            report.append("rejected: " + r)
        if not fresh:
            # nothing new to try: verify and report
            verdict = _chat(prov, messages + [
                {"role": "assistant", "content": reply},
                {"role": "user", "content":
                 "No new operations were proposed (or all were duplicates). "
                 "State clearly whether the objective is achieved or blocked "
                 "and why."}], timeout=90)
            solved = not re.search(r"\bblocked\b|\bcannot\b|\bfailed\b",
                                   verdict, re.I)
            report.append("verdict: " + verdict.strip()[:800])
            audit("ai-ok", f"objective={objective} solved={solved} rounds={rnd}")
            base.message_box(stdscr, "AI OK result",
                             report + ["", verdict.strip()[:1500]], colors_ok)
            return solved, report
        base.message_box(stdscr, f"AI OK round {rnd}",
                         reply.splitlines()[:60], colors_ok)
        for o in fresh:
            outcome = _exec(o)
            history.append(f"round {rnd}: {o['op']} {json.dumps(o['args'])} -> {outcome}")
            report.append(f"round {rnd}: {o['op']} -> {outcome[:200]}")
        ctx.invalidate()

    audit("ai-ok", f"objective={objective} exhausted rounds={max_rounds}")
    blocker = (f"unresolved blocker: reached round limit ({max_rounds}) "
               "without a plain-text verdict")
    report.append(blocker)
    base.message_box(stdscr, "AI OK result", report + ["", blocker], colors_ok)
    return False, report