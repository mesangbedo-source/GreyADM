"""AI Configuration module: LLM endpoint, credentials, model discovery."""
from __future__ import annotations

from stadmin.core import ai
from stadmin.modules import register_module
from stadmin.modules.base import (
    ModuleContext, menu, message_box, search_menu, text_input,
)


def _show_config(ctx: ModuleContext, cfg: dict) -> None:
    colors_ok = ctx._colors
    key = cfg.get("api_key") or ""
    masked = (key[:4] + "..." + key[-4:]) if len(key) > 12 else ("(set)" if key else "(not set)")
    message_box(ctx.stdscr, "AI configuration", [
        f"endpoint: {cfg.get('base_url') or '(not set)'}",
        f"model:    {cfg.get('model') or '(not selected)'}",
        f"api key:  {masked}",
        f"config:   {ai.CONFIG_PATH}",
        "(OpenAI-compatible endpoints, e.g. local Basalt/ollama/vLLM "
        "servers; nothing is hardcoded)",
    ], colors_ok)


def run_ai_config(ctx: ModuleContext) -> None:
    colors_ok = ctx._colors
    while True:
        cfg = ai.load_config()
        items = [("Set endpoint", "OpenAI-compatible base URL"),
                 ("Set API key", "stored 0600, optional"),
                 ("Discover models", "query endpoint /models"),
                 ("Select model", "from discovered list"),
                 ("Test connection", "discovery + chat ping"),
                 ("Show configuration", ""),
                 ("Back", "")]
        idx = menu(ctx.stdscr, "AI Configuration", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            url = text_input(ctx.stdscr, "Endpoint URL (e.g. http://host:port/v1):",
                             False, cfg.get("base_url", ""), colors_ok)
            if url:
                cfg["base_url"] = url.strip()
                ai.save_config(cfg)
                ai.audit("config", f"endpoint set to {cfg['base_url']}")
        elif idx == 1:
            key = text_input(ctx.stdscr, "API key (empty to clear):", True, "",
                             colors_ok)
            if key is not None:
                cfg["api_key"] = key.strip()
                ai.save_config(cfg)
                ai.audit("config", "api key updated")
        elif idx in (2, 3):
            try:
                models = ai.list_models(cfg)
            except Exception as e:  # noqa: BLE001
                message_box(ctx.stdscr, "Model discovery",
                            [f"ERROR: {e}"], colors_ok)
                continue
            if not models:
                message_box(ctx.stdscr, "Model discovery",
                            ["endpoint returned no models"], colors_ok)
                continue
            sel = search_menu(ctx.stdscr, "Select model",
                              [(m, "") for m in models], colors_ok)
            if sel >= 0:
                cfg["model"] = models[sel]
                ai.save_config(cfg)
                ai.audit("config", f"model selected: {cfg['model']}")
        elif idx == 4:
            try:
                ok, lines = ai.test_connection(cfg)
            except Exception as e:  # noqa: BLE001
                ok, lines = False, [f"ERROR: {e}"]
            message_box(ctx.stdscr, "Connection test", lines, colors_ok)
            ai.audit("config", f"connection test ok={ok}: {lines[0][:200]}")
        elif idx == 5:
            _show_config(ctx, cfg)


register_module("ai_config", "Artificial Intelligence", "AI Configuration",
                "LLM endpoint, model discovery, connection test", run_ai_config)