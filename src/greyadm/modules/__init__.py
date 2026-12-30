"""Module registry for the YaST-style control centre.

Each module is (key, category, title, description, run_module) where
run_module(ctx) draws an interactive view and returns None (back) or a
string (quit the control centre).

Module view functions receive `ctx` from greyadm.modules.base.ModuleContext.
"""
from __future__ import annotations

MODULES: list[dict] = []
_CATEGORIES: list[str] = []

# Canonical control-centre category order, independent of module import order.
_CATEGORY_ORDER = ["Storage", "Software", "System", "Network", "Security",
                   "Hardware", "Virtualisation", "Artificial Intelligence"]

# Canonical module registration order (mirrors the load_all import
# sequence).  Registration order determines the control-centre listing,
# so a module imported before load_all() — by tests, tooling or a future
# consumer — would otherwise register out of order and silently change
# the UI ordering (UB-004).  load_all() restores this sequence.
_MODULE_ORDER = ("partitioner", "software", "services", "network", "users",
                 "bootloader", "system", "zfs", "btrfs", "zoned", "health",
                 "inspect", "perf", "hardware", "apps", "ai_updates",
                 "ai_kernel", "ai_deps", "ai_config", "sysinfo", "integrity",
                 "diskusage", "rescuescan", "mok")


def register_module(key: str, category: str, title: str, description: str,
                    run_fn) -> None:
    MODULES.append({"key": key, "category": category, "title": title,
                    "description": description, "run": run_fn})
    if category not in _CATEGORIES:
        _CATEGORIES.append(category)


def categories() -> list[str]:
    known = [c for c in _CATEGORY_ORDER if c in _CATEGORIES]
    rest = [c for c in _CATEGORIES if c not in _CATEGORY_ORDER]
    return known + rest


def get(key: str):
    for m in MODULES:
        if m["key"] == key:
            return m
    return None


def load_all() -> None:
    """Import all module implementations."""
    from greyadm.modules import (  # noqa: F401
        partitioner, software, services, network, users, bootloader,
        system, storage_zfs, storage_btrfs, storage_zoned, storage_health,
        storage_inspect, storage_perf, hardware, apps,
        ai_updates, ai_kernel, ai_deps, ai_config,
        sysinfo, integrity, diskusage, rescuescan, mok,
    )
    # UB-004: restore the canonical registration sequence.  Modules imported
    # before load_all() (tests, tooling, future consumers) register out of
    # order, which would silently change the control-centre listing.
    order = {k: i for i, k in enumerate(_MODULE_ORDER)}
    MODULES.sort(key=lambda m: order.get(m["key"], len(order)))
