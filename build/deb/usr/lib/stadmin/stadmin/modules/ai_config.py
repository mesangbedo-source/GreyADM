"""AI Configuration: multi-provider LLM settings (openai/anthropic/gemini/
openai-compatible). All URLs editable; keys stored 0600, masked in
display, redacted from logs. Nothing hardcoded as an active default."""
from __future__ import annotations

from stadmin.core import ai
from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, confirm, menu, message_box, search_menu, text_input,
)


def _edit_provider(ctx: ModuleContext, prov: dict) -> dict:
    """Edit one provider dict (copy); returns the edited copy."""
    colors_ok = ctx._colors
    prov = dict(prov)
    while True:
        items = [("Provider name", prov.get("name", "")),
                 ("API protocol", prov.get("protocol", "openai-compatible")),
                 ("API base URL", prov.get("base_url", "")),
                 ("API key", ai.mask_secret(prov.get("api_key", ""))),
                 ("Select model", "discover from endpoint"),
                 ("Enter model manually", ""),
                 ("Save", ""), ("Cancel", "discard changes")]
        idx = menu(ctx.stdscr, f"Provider: {prov.get('name') or '(new)'}",
                   items, colors_ok)
        if idx in (-1, len(items) - 1):
            return {}
        if idx == 0:
            v = text_input(ctx.stdscr, "Provider name:", False,
                           prov.get("name", ""), colors_ok)
            if v:
                prov["name"] = v.strip()
        elif idx == 1:
            v = text_input(ctx.stdscr, "Protocol (openai, openai-compatible, "
                                       "anthropic, gemini):", False,
                           prov.get("protocol", "openai-compatible"), colors_ok)
            if v:
                proto = v.strip().lower()
                if proto in ai.PROTOCOLS:
                    prov["protocol"] = proto
                else:
                    message_box(ctx.stdscr, "Protocol",
                                [f"unknown protocol {proto!r}; allowed: "
                                 + ", ".join(ai.PROTOCOLS)], colors_ok)
        elif idx == 2:
            v = text_input(ctx.stdscr, "API base URL:", False,
                           prov.get("base_url", ""), colors_ok)
            if v:
                prov["base_url"] = v.strip()
        elif idx == 3:
            v = text_input(ctx.stdscr, "API key (empty allowed; empty clears):",
                           True, "", colors_ok)
            if v is not None:
                prov["api_key"] = v.strip()
        elif idx == 4:
            if not prov.get("base_url"):
                message_box(ctx.stdscr, "Models", ["set the API base URL first"],
                            colors_ok)
                continue
            try:
                models = ai.list_models(prov)
            except Exception as e:  # noqa: BLE001
                message_box(ctx.stdscr, "Model discovery", [f"ERROR: {e}"],
                            colors_ok)
                continue
            if not models:
                message_box(ctx.stdscr, "Model discovery",
                            ["no models listed; use manual entry"], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Select model",
                              [(m, "") for m in models], colors_ok)
            if sel >= 0:
                prov["model"] = models[sel]
        elif idx == 5:
            v = text_input(ctx.stdscr, "Model identifier:", False,
                           prov.get("model", ""), colors_ok)
            if v:
                prov["model"] = v.strip()
        elif idx == 6:  # Save
            if not prov.get("name") or not prov.get("base_url"):
                message_box(ctx.stdscr, "Provider",
                            ["name and API base URL are required"], colors_ok)
                continue
            return prov
    return {}


def run_ai_config(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    while True:
        cfg = ai.load_config()
        items = []
        for p in cfg.get("providers", []):
            mark = " *" if p.get("name") == cfg.get("active") else ""
            items.append((p.get("name", "?") + mark,
                          f"{p.get('protocol', '?')} {p.get('base_url', '')}"))
        items += [("Add provider from preset", "OpenAI/Anthropic/Gemini/"
                   "DeepSeek/Ollama/LM Studio/Custom"),
                  ("Add custom provider", ""),
                  ("Test connection (active)", ""),
                  ("Refresh models (active)", ""),
                  ("Remove active provider", ""),
                  ("Back", "")]
        idx = menu(ctx.stdscr, "AI Configuration", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        n_providers = len(cfg.get("providers", []))
        if idx < n_providers:
            # edit existing -> becomes active on save
            prov = _edit_provider(ctx, cfg["providers"][idx])
            if prov:
                cfg = ai.load_config()
                cfg["providers"] = [p for p in cfg["providers"]
                                    if p.get("name") != cfg["providers"][idx].get("name")]
                cfg["providers"].append(prov)
                cfg["active"] = prov["name"]
                ai.save_config(cfg)
                ai.audit("ai-config", f"provider saved: {prov['name']} "
                                      f"protocol={prov.get('protocol')}")
        elif idx == n_providers:  # preset
            names = list(ai.PROVIDERS)
            sel = search_menu(ctx.stdscr, "Preset provider",
                              [(n, f"{ai.PROVIDERS[n][0] or '(user-defined)'} "
                                   f"[{ai.PROVIDERS[n][1]}]") for n in names],
                              colors_ok)
            if sel < 0:
                continue
            name = names[sel]
            url, proto = ai.PROVIDERS[name]
            prov = _edit_provider(ctx, {"name": name, "protocol": proto,
                                        "base_url": url, "api_key": "",
                                        "model": ""})
            if prov:
                cfg = ai.load_config()
                cfg["providers"] = [p for p in cfg["providers"]
                                    if p.get("name") != prov.get("name")]
                cfg["providers"].append(prov)
                cfg["active"] = prov["name"]
                ai.save_config(cfg)
                ai.audit("ai-config", f"provider saved: {prov['name']}")
        elif idx == n_providers + 1:  # custom
            prov = _edit_provider(ctx, {"name": "", "protocol": "openai-compatible",
                                        "base_url": "", "api_key": "", "model": ""})
            if prov:
                cfg = ai.load_config()
                cfg["providers"].append(prov)
                cfg["active"] = prov["name"]
                ai.save_config(cfg)
                ai.audit("ai-config", f"custom provider saved: {prov['name']}")
        elif idx == n_providers + 2:  # test connection
            prov = ai.active_provider(cfg)
            if not prov:
                message_box(ctx.stdscr, "Test connection",
                            ["no active provider configured"], colors_ok)
                continue
            try:
                ok, lines = ai.test_connection(prov)
            except Exception as e:  # noqa: BLE001
                ok, lines = False, [f"ERROR: {e}"]
            message_box(ctx.stdscr, f"Test {prov.get('name')}", lines, colors_ok)
            ai.audit("ai-config", f"test {prov.get('name')} ok={ok}: "
                                  + lines[0][:200])
        elif idx == n_providers + 3:  # refresh models
            prov = ai.active_provider(cfg)
            if not prov:
                message_box(ctx.stdscr, "Refresh models",
                            ["no active provider configured"], colors_ok)
                continue
            try:
                models = ai.list_models(prov)
            except Exception as e:  # noqa: BLE001
                message_box(ctx.stdscr, "Refresh models", [f"ERROR: {e}"],
                            colors_ok)
                continue
            if models:
                sel = search_menu(ctx.stdscr, f"Models ({prov.get('name')})",
                                  [(m, "") for m in models], colors_ok)
                if sel >= 0:
                    prov["model"] = models[sel]
                    cfg["providers"] = [p if p.get("name") != prov.get("name")
                                        else prov for p in cfg["providers"]]
                    ai.save_config(cfg)
            else:
                message_box(ctx.stdscr, "Refresh models",
                            ["endpoint listed no models; use manual entry"],
                            colors_ok)
        elif idx == n_providers + 4:  # remove active
            prov = ai.active_provider(cfg)
            if not prov:
                continue
            if confirm(ctx.stdscr, f"Remove provider {prov.get('name')}?",
                       colors_ok):
                cfg["providers"] = [p for p in cfg["providers"]
                                    if p.get("name") != prov.get("name")]
                cfg["active"] = cfg["providers"][0]["name"] if cfg["providers"] else None
                ai.save_config(cfg)


register_module("ai_config", "Artificial Intelligence", "AI Configuration",
                "LLM providers, protocols, models, connection test", run_ai_config)