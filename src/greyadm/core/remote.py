"""SSH host registry and remote command construction.

Hosts are user-managed (~/.config/greyadm/hosts.json, mode 0600). Nothing
is hardcoded. Host key verification is never disabled: ssh runs with its
default StrictHostKeyChecking behaviour and the user's existing
~/.ssh/config is used as-is.
"""
from __future__ import annotations

import json
import os

HOSTS_DIR = os.path.join(os.path.expanduser("~"), ".config", "greyadm")
LEGACY_HOSTS_DIR = os.path.join(os.path.expanduser("~"), ".config", "stadmin")
HOSTS_PATH = os.path.join(HOSTS_DIR, "hosts.json")
LEGACY_HOSTS_PATH = os.path.join(LEGACY_HOSTS_DIR, "hosts.json")


def load_hosts() -> dict:
    """Read the host registry; fall back to the pre-rename stadmin path."""
    for path in (HOSTS_PATH, LEGACY_HOSTS_PATH):
        try:
            with open(path) as f:
                data = json.load(f)
            if isinstance(data, dict):
                data.setdefault("hosts", [])
                data.setdefault("active", None)
                return data
        except (OSError, json.JSONDecodeError):
            continue
    return {"active": None, "hosts": []}


def save_hosts(cfg: dict) -> None:
    os.makedirs(HOSTS_DIR, exist_ok=True)
    tmp = HOSTS_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, HOSTS_PATH)


def active_host(cfg: dict | None = None) -> dict | None:
    cfg = cfg if cfg is not None else load_hosts()
    name = cfg.get("active")
    for h in cfg.get("hosts", []):
        if h.get("name") == name:
            return h
    return None


def host_label(host: dict | None) -> str:
    if not host:
        return "Local"
    user = host.get("username") or ""
    target = f"{user}@{host.get('hostname', '?')}" if user else host.get("hostname", "?")
    port = host.get("port")
    if port and int(port) != 22:
        target += f":{port}"
    return f"{host.get('name', '?')} ({target})"


def ssh_target(host: dict) -> str:
    user = host.get("username")
    return f"{user}@{host['hostname']}" if user else str(host["hostname"])


def ssh_argv(host: dict, remote_argv: list[str], batch: bool = False,
             timeout: int = 15) -> list[str]:
    """Build the ssh command line. Verification safeguards are kept: no
    StrictHostKeyChecking overrides; the user's ~/.ssh/config applies."""
    argv = ["ssh"]
    port = host.get("port")
    if port:
        argv += ["-p", str(port)]
    key = host.get("key")
    if key:
        argv += ["-i", os.path.expanduser(key), "-o", "IdentitiesOnly=yes"]
    if batch:
        argv += ["-o", "BatchMode=yes"]
    argv += ["-o", f"ConnectTimeout={timeout}", ssh_target(host), "--"]
    argv += list(remote_argv)
    return argv


def test_connection(host: dict) -> tuple[bool, list[str]]:
    """Non-interactive probe; passphrase-protected keys report honestly."""
    from greyadm.core.util import run
    argv = ssh_argv(host, ["echo", "greyadm-ssh-ok"], batch=True, timeout=8)
    rc, out, err = run(argv)
    if rc == 0 and "greyadm-ssh-ok" in out:
        return True, [f"OK: {host_label(host)} reachable, authentication succeeded"]
    return False, [f"ERROR: connection/authentication failed (rc={rc})",
                   (err or out).strip()[:400],
                   "Note: passphrase-protected keys cannot be used with "
                   "non-interactive testing; interactive execution works."]