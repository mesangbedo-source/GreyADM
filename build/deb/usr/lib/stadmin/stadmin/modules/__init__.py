"""Module registry for the YaST-style control centre.

Each module is (key, category, title, description, run_module) where
run_module(ctx) draws an interactive view and returns None (back) or a
string (quit the control centre).

Module view functions receive `ctx` from stadmin.modules.base.ModuleContext.
"""
from __future__ import annotations

MODULES: list[dict] = []
_CATEGORIES: list[str] = []


def register_module(key: str, category: str, title: str, description: str,
                    run_fn) -> None:
    MODULES.append({"key": key, "category": category, "title": title,
                    "description": description, "run": run_fn})
    if category not in _CATEGORIES:
        _CATEGORIES.append(category)


def categories() -> list[str]:
    return list(_CATEGORIES)


def get(key: str):
    for m in MODULES:
        if m["key"] == key:
            return m
    return None


def load_all() -> None:
    """Import all module implementations."""
    from stadmin.modules import (  # noqa: F401
        partitioner, software, services, network, users, bootloader,
        system, storage_zfs, storage_btrfs, hardware, apps,
    )
