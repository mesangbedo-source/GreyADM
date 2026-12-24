"""Network operations: NetworkManager, links, bridges/VLANs/bonds, DNS,
routes, proxies, WireGuard, VPN helpers, SSH, NFS, Samba, WoL."""
from __future__ import annotations

import os
import re

from greyadm.core.ops import Cmd, FileEdit, Prepared, register
from greyadm.core.util import (
    ValidationError, safe_read, v_choice, v_device, v_iface, v_int, v_opt,
    v_req, v_user,
)

CONN_RE = re.compile(r"^[A-Za-z0-9_.:@ +-]{1,128}$")
CIDR_RE = re.compile(r"^[0-9a-fA-F:.]+/[0-9]{1,3}$")
IP_RE = re.compile(r"^[0-9a-fA-F:.]+$")
MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
WG_NAME_RE = re.compile(r"^[A-Za-z0-9_=+-]{1,15}$")
WG_KEY_RE = re.compile(r"^[A-Za-z0-9+/]{42,44}={0,2}$")

NM_KEYS = {
    "ipv4.method", "ipv4.addresses", "ipv4.gateway", "ipv4.dns", "ipv4.dns-search",
    "ipv4.dns-priority", "ipv4.ignore-auto-dns", "ipv4.ignore-auto-routes",
    "ipv4.never-default", "ipv4.routes", "ipv4.route-metric", "ipv4.may-fail",
    "ipv6.method", "ipv6.addresses", "ipv6.gateway", "ipv6.dns", "ipv6.dns-search",
    "ipv6.ignore-auto-dns", "ipv6.never-default", "ipv6.routes",
    "connection.autoconnect", "connection.autoconnect-priority",
    "connection.interface-name", "connection.id", "connection.type",
    "connection.zone", "connection.metered", "connection.multi-connect",
    "802-11-wireless.ssid", "802-11-wireless.mode", "802-11-wireless.band",
    "802-11-wireless.channel", "wifi-sec.key-mgmt", "wifi-sec.psk",
    "802-3-ethernet.mtu", "802-3-ethernet.wake-on-lan", "802-3-ethernet.cloned-mac-address",
    "802-3-ethernet.speed", "802-3-ethernet.duplex",
    "bridge.stp", "bridge.forward-delay", "bridge.priority",
    "vlan.parent", "vlan.id", "vlan.flags",
    "bond.mode", "bond.miimon", "bond.lacp_rate", "bond.options",
    "ipv4.dhcp-client-id", "ipv4.dhcp-timeout", "ipv6.addr-gen-mode",
}
NM_SECRET_KEYS = {"wifi-sec.psk"}


def v_conn(value: str) -> str:
    value = v_opt({"v": value}, "v", maxlen=128)
    if not value or not CONN_RE.match(value):
        raise ValidationError(f"invalid connection name: {value!r}")
    return value


def v_cidr(value: str) -> str:
    if not value or not CIDR_RE.match(value):
        raise ValidationError(f"invalid CIDR address: {value!r}")
    return value


def v_ip(value: str, what: str = "IP address") -> str:
    if not value or not IP_RE.match(value):
        raise ValidationError(f"invalid {what}: {value!r}")
    return value


def v_nm_value(key: str, value: str) -> str:
    s = v_opt({"v": value}, "v", maxlen=512)
    if "\n" in s or "\r" in s or "\x00" in s:
        raise ValidationError(f"invalid value for {key}")
    if key in NM_SECRET_KEYS:
        if len(s) < 8 or len(s) > 63:
            raise ValidationError("Wi-Fi passphrase must be 8-63 characters")
        return s
    if key in ("ipv4.addresses", "ipv6.addresses", "ipv4.dns", "ipv6.dns", "ipv4.routes", "ipv6.routes"):
        if not re.match(r"^[A-Za-z0-9_.,:/ -]+$", s):
            raise ValidationError(f"invalid address list for {key}")
        return s
    if key in ("ipv4.method",):
        return v_choice(s, ("auto", "manual", "link-local", "disabled", "shared"), key)
    if key in ("ipv6.method",):
        return v_choice(s, ("auto", "dhcp", "manual", "link-local", "disabled",
                            "ignore", "shared"), key)
    if not re.match(r"^[A-Za-z0-9_.,:=@/+ -]*$", s):
        raise ValidationError(f"invalid value for {key}: {s!r}")
    return s


def _nm_pairs(a) -> list[str]:
    props = a.get("properties") or {}
    if not isinstance(props, dict):
        raise ValidationError("properties must be an object")
    args = []
    for k, v in props.items():
        key = str(k)
        if key not in NM_KEYS:
            raise ValidationError(f"NetworkManager property not permitted: {key!r}")
        args += [key, v_nm_value(key, str(v))]
    return args


@register("nmcli_connection", secret_keys=("properties",))
def op_nmcli_connection(a):
    action = v_choice(v_req(a, "action"),
                      ("up", "down", "modify", "add", "delete", "reload", "show"),
                      "NetworkManager action")
    name = v_opt(a, "name")
    if action != "reload" and not name:
        raise ValidationError("connection name required")
    if name:
        v_conn(name)
    if action == "reload":
        return Prepared("nmcli_connection", a, "Reload NetworkManager connections",
                        [Cmd(["nmcli", "connection", "reload"])])
    if action in ("up", "down"):
        argv = ["nmcli", "connection", action, name]
        return Prepared("nmcli_connection", a, f"Bring connection {name} {action}",
                        [Cmd(argv)], rollback_hint=f"nmcli connection {'down' if action == 'up' else 'up'} {name}")
    if action == "delete":
        return Prepared("nmcli_connection", a, f"Delete connection {name}",
                        [Cmd(["nmcli", "connection", "delete", name])], irreversible=True)
    if action == "modify":
        pairs = _nm_pairs(a)
        if not pairs:
            raise ValidationError("no properties supplied")
        argv = ["nmcli", "connection", "modify", name] + pairs
        return Prepared("nmcli_connection", a, f"Modify connection {name}",
                        [Cmd(argv)], rollback_hint="Restore previous properties and reactivate the connection.")
    if action == "add":
        ctype = v_choice(v_opt(a, "type", "ethernet"),
                         ("ethernet", "wifi", "bridge", "vlan", "bond", "dummy",
                          "wireguard", "loopback", "tun"), "connection type")
        ifname = v_opt(a, "ifname")
        if ifname:
            v_iface(ifname)
        pairs = _nm_pairs(a)
        argv = ["nmcli", "connection", "add", "type", ctype, "con-name", name]
        if ifname:
            argv += ["ifname", ifname]
        argv += pairs
        return Prepared("nmcli_connection", a, f"Add {ctype} connection {name}",
                        [Cmd(argv)], rollback_hint=f"nmcli connection delete {name}")
    return Prepared("nmcli_connection", a, f"Show connection {name}",
                    [Cmd(["nmcli", "connection", "show", name])])


@register("nmcli_device")
def op_nmcli_device(a):
    action = v_choice(v_req(a, "action"), ("connect", "disconnect", "reapply"),
                      "device action")
    iface = v_iface(v_req(a, "iface"))
    return Prepared("nmcli_device", a, f"NetworkManager {action} {iface}",
                    [Cmd(["nmcli", "device", action, iface])])


@register("nmcli_radio")
def op_nmcli_radio(a):
    radio = v_choice(v_req(a, "radio"), ("wifi", "wwan", "all"), "radio")
    state = v_choice(v_req(a, "state"), ("on", "off"), "state")
    return Prepared("nmcli_radio", a, f"Turn {radio} radio {state}",
                    [Cmd(["nmcli", "radio", radio, state])])


@register("ip_link_add")
def op_ip_link_add(a):
    name = v_iface(v_req(a, "name"))
    kind = v_choice(v_req(a, "kind"), ("bridge", "vlan", "bond", "dummy"), "link kind")
    if kind == "bridge":
        argv = ["ip", "link", "add", "name", name, "type", "bridge"]
    elif kind == "dummy":
        argv = ["ip", "link", "add", "name", name, "type", "dummy"]
    elif kind == "vlan":
        parent = v_iface(v_req(a, "parent"))
        vid = v_int(v_req(a, "vlan_id"), "VLAN id", 1, 4094)
        argv = ["ip", "link", "add", "link", parent, "name", name, "type", "vlan", "id", str(vid)]
    else:
        mode = v_choice(v_opt(a, "bond_mode", "802.3ad"),
                        ("balance-rr", "active-backup", "balance-xor", "broadcast",
                         "802.3ad", "balance-tlb", "balance-alb"), "bond mode")
        argv = ["ip", "link", "add", "name", name, "type", "bond", "mode", mode]
        if a.get("bond_options"):
            opts = str(a["bond_options"])
            if not re.match(r"^[A-Za-z0-9_.,=:-]+$", opts):
                raise ValidationError("invalid bond options")
            argv += ["options", opts]
        if a.get("members"):
            members = a["members"]
            if isinstance(members, str):
                members = members.split()
            for m in members:
                v_iface(str(m))
    prep = Prepared("ip_link_add", a, f"Create {kind} interface {name}", [Cmd(argv)],
                    rollback_hint=f"ip link delete {name}")
    if kind == "bond" and a.get("members"):
        members = a["members"]
        if isinstance(members, str):
            members = members.split()
        for m in members:
            prep.actions.append(Cmd(["ip", "link", "set", "dev", str(m), "master", name]))
    return prep


@register("ip_link_del", irreversible=True)
def op_ip_link_del(a):
    name = v_iface(v_req(a, "name"))
    return Prepared("ip_link_del", a, f"Delete interface {name}",
                    [Cmd(["ip", "link", "del", "dev", name])], irreversible=True)


@register("ip_link_set")
def op_ip_link_set(a):
    name = v_iface(v_req(a, "name"))
    cmds = []
    desc = []
    if a.get("state"):
        state = v_choice(str(a["state"]), ("up", "down"), "link state")
        cmds.append(Cmd(["ip", "link", "set", "dev", name, state]))
        desc.append(state)
    if a.get("mtu"):
        mtu = v_int(a["mtu"], "MTU", 68, 65536)
        cmds.append(Cmd(["ip", "link", "set", "dev", name, "mtu", str(mtu)]))
        desc.append(f"mtu {mtu}")
    if a.get("master"):
        master = v_iface(str(a["master"]))
        cmds.append(Cmd(["ip", "link", "set", "dev", name, "master", master]))
        desc.append(f"master {master}")
    if a.get("nomaster"):
        cmds.append(Cmd(["ip", "link", "set", "dev", name, "nomaster"]))
        desc.append("nomaster")
    if not cmds:
        raise ValidationError("no link change specified")
    return Prepared("ip_link_set", a, f"Configure {name}: {', '.join(desc)}", cmds)


@register("ip_addr")
def op_ip_addr(a):
    action = v_choice(v_req(a, "action"), ("add", "del", "flush"), "address action")
    iface = v_iface(v_req(a, "iface"))
    if action == "flush":
        return Prepared("ip_addr", a, f"Flush addresses on {iface} (temporary)",
                        [Cmd(["ip", "addr", "flush", "dev", iface])])
    cidr = v_cidr(v_req(a, "cidr"))
    return Prepared("ip_addr", a, f"{action} address {cidr} on {iface} (temporary)",
                    [Cmd(["ip", "addr", action, cidr, "dev", iface])])


@register("ip_route")
def op_ip_route(a):
    action = v_choice(v_req(a, "action"), ("add", "del", "replace"), "route action")
    dest = v_req(a, "destination", 64)
    if dest != "default":
        v_cidr(dest)
    argv = ["ip", "route", action, dest]
    if a.get("via"):
        argv += ["via", v_ip(str(a["via"]), "gateway")]
    if a.get("dev"):
        argv += ["dev", v_iface(str(a["dev"]))]
    if a.get("metric"):
        argv += ["metric", str(v_int(a["metric"], "metric", 0, 100000))]
    if len(argv) == 4 and dest != "default":
        raise ValidationError("route requires via or dev")
    return Prepared("ip_route", a, f"{action} route {dest} (temporary)",
                    [Cmd(argv)], warnings=["Route added with `ip` is not persistent across reboot."])


@register("hosts_entry")
def op_hosts_entry(a):
    action = v_choice(v_opt(a, "action", "add"), ("add", "remove"), "action")
    ip = v_ip(v_req(a, "ip"))
    hostname = v_req(a, "hostname", 255)
    if not re.match(r"^[A-Za-z0-9_.-]+$", hostname):
        raise ValidationError(f"invalid hostname/alias: {hostname!r}")
    if action == "add":
        old = safe_read("/etc/hosts")
        for l in old.splitlines():
            s = l.strip()
            if s and not s.startswith("#") and s.split()[0] == ip:
                names = s.split()[1:]
                if hostname in names:
                    raise ValidationError(f"/etc/hosts already maps {ip} {hostname}")
        line = f"{ip}\t{hostname}"
        new = old + ("" if old.endswith("\n") or not old else "\n") + line + "\n"
        edit = FileEdit("/etc/hosts", new, 0o644, description=f"add {ip} {hostname}")
        return Prepared("hosts_entry", a, f"Add /etc/hosts entry {ip} {hostname}", [edit])
    old = safe_read("/etc/hosts")
    lines = old.splitlines()
    out, removed = [], False
    for l in lines:
        s = l.strip()
        if s and not s.startswith("#"):
            parts = s.split()
            if parts[0] == ip and hostname in parts[1:]:
                names = [n for n in parts[1:] if n != hostname]
                removed = True
                if names:
                    out.append("\t".join([ip] + names))
                continue
        out.append(l)
    if not removed:
        raise ValidationError(f"/etc/hosts entry not found for {ip} {hostname}")
    edit = FileEdit("/etc/hosts", "\n".join(out) + "\n", 0o644,
                    description=f"remove {ip} {hostname} from /etc/hosts")
    return Prepared("hosts_entry", a, f"Remove /etc/hosts entry {ip} {hostname}", [edit])


# ---------------- proxy / WireGuard / VPN ----------------

PROXY_RE = re.compile(r"^https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+$")


@register("proxy_set")
def op_proxy_set(a):
    http = v_opt(a, "http_proxy", "", 512)
    https = v_opt(a, "https_proxy", "", 512)
    noproxy = v_opt(a, "no_proxy", "localhost,127.0.0.1,::1", 512)
    for u in (http, https):
        if u and not PROXY_RE.match(u):
            raise ValidationError(f"invalid proxy URL: {u!r}")
    if not re.match(r"^[A-Za-z0-9_.,:* /-]*$", noproxy):
        raise ValidationError("invalid no_proxy value")
    old = safe_read("/etc/environment")
    updates = {}
    if http:
        updates["http_proxy"] = http
        updates["HTTP_PROXY"] = http
    if https:
        updates["https_proxy"] = https
        updates["HTTPS_PROXY"] = https
    if noproxy:
        updates["no_proxy"] = noproxy
        updates["NO_PROXY"] = noproxy
    lines, seen = [], set()
    for line in old.splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in updates:
                lines.append(f'{k}="{updates[k]}"')
                seen.add(k)
                continue
        lines.append(line)
    for k, v in updates.items():
        if k not in seen:
            lines.append(f'{k}="{v}"')
    edit = FileEdit("/etc/environment", "\n".join(lines) + "\n", 0o644,
                    description="update system proxy environment")
    return Prepared("proxy_set", a, "Configure system-wide HTTP(S) proxy", [edit])


@register("apt_proxy_set")
def op_apt_proxy_set(a):
    url = v_req(a, "url", 512)
    if not PROXY_RE.match(url):
        raise ValidationError(f"invalid proxy URL: {url!r}")
    path = "/etc/apt/apt.conf.d/99greyadm-proxy"
    content = f'Acquire::http::Proxy "{url}";\nAcquire::https::Proxy "{url}";\n'
    edit = FileEdit(path, content, 0o644, description="set APT proxy")
    return Prepared("apt_proxy_set", a, "Configure APT proxy", [edit])


@register("apt_proxy_remove")
def op_apt_proxy_remove(a):
    path = "/etc/apt/apt.conf.d/99greyadm-proxy"
    if not os.path.exists(path):
        raise ValidationError("APT proxy config not found")
    prep = Prepared("apt_proxy_remove", a, "Remove APT proxy configuration", [])
    prep.remove_paths.append(path)
    return prep


# rpm-host equivalents of the APT proxy ops (F45-D05): dnf reads its proxy
# from proxy= in /etc/dnf/dnf.conf ([main]); edit that file, never the
# Debian apt.conf.d path.
@register("dnf_proxy_set")
def op_dnf_proxy_set(a):
    url = v_req(a, "url", 512)
    if not PROXY_RE.match(url):
        raise ValidationError(f"invalid proxy URL: {url!r}")
    path = "/etc/dnf/dnf.conf"
    old = safe_read(path)
    lines, found = [], False
    for line in old.splitlines():
        if line.strip().startswith("proxy=") and not line.strip().startswith("#"):
            lines.append(f"proxy={url}")
            found = True
            continue
        lines.append(line)
    if not found:
        lines.append(f"proxy={url}")
    edit = FileEdit(path, "\n".join(lines) + "\n", 0o644,
                    description="set DNF proxy")
    return Prepared("dnf_proxy_set", a, "Configure DNF proxy", [edit])


@register("dnf_proxy_remove")
def op_dnf_proxy_remove(a):
    path = "/etc/dnf/dnf.conf"
    old = safe_read(path)

    def _is_proxy(ln):
        s = ln.strip()
        return s.startswith("proxy=") and not s.startswith("#")

    if not any(_is_proxy(ln) for ln in old.splitlines()):
        raise ValidationError("DNF proxy config not found")
    lines = [ln for ln in old.splitlines() if not _is_proxy(ln)]
    edit = FileEdit(path, "\n".join(lines) + "\n", 0o644,
                    description="remove DNF proxy")
    return Prepared("dnf_proxy_remove", a, "Remove DNF proxy configuration",
                    [edit])


WG_LINE_RE = re.compile(r"^(Address|ListenPort|PrivateKey|PublicKey|AllowedIPs|Endpoint|"
                        r"PersistentKeepalive|DNS|MTU|PreUp|PostUp|PreDown|PostDown)\s*=\s*(.+)$")


def _validate_wg(content: str) -> str:
    if len(content) > 32768 or not content.strip():
        raise ValidationError("WireGuard config is empty or too large")
    section = None
    for line in content.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1].strip()
            if section not in ("Interface", "Peer"):
                raise ValidationError(f"invalid WireGuard section: {section}")
            continue
        m = WG_LINE_RE.match(s)
        if not m:
            raise ValidationError(f"invalid WireGuard line: {s[:80]}")
        key, val = m.group(1), m.group(2).strip()
        if key in ("PreUp", "PostUp", "PreDown", "PostDown"):
            raise ValidationError("hook commands are not permitted in managed WireGuard configs")
        if key in ("PrivateKey", "PublicKey"):
            if not WG_KEY_RE.match(val):
                raise ValidationError("invalid WireGuard key")
        if "\x00" in val or "`" in val or "$(" in val:
            raise ValidationError("invalid characters in WireGuard value")
    return content


@register("wireguard_write", secret_keys=("content",))
def op_wireguard_write(a):
    name = v_req(a, "name")
    if not WG_NAME_RE.match(name):
        raise ValidationError(f"invalid WireGuard interface name: {name!r}")
    content = _validate_wg(str(a.get("content", "")))
    if not content.endswith("\n"):
        content += "\n"
    path = f"/etc/wireguard/{name}.conf"
    edit = FileEdit(path, content, 0o600, description=f"write WireGuard config {name}",
                    secret=True)
    return Prepared("wireguard_write", a, f"Write WireGuard configuration {name}", [edit])


@register("wireguard_up")
def op_wireguard_up(a):
    name = v_req(a, "name")
    if not WG_NAME_RE.match(name):
        raise ValidationError(f"invalid WireGuard interface name: {name!r}")
    return Prepared("wireguard_up", a, f"Bring up WireGuard interface {name}",
                    [Cmd(["wg-quick", "up", name])], rollback_hint=f"wg-quick down {name}")


@register("wireguard_down")
def op_wireguard_down(a):
    name = v_req(a, "name")
    if not WG_NAME_RE.match(name):
        raise ValidationError(f"invalid WireGuard interface name: {name!r}")
    return Prepared("wireguard_down", a, f"Bring down WireGuard interface {name}",
                    [Cmd(["wg-quick", "down", name])])


@register("tailscale_action")
def op_tailscale_action(a):
    action = v_choice(v_req(a, "action"), ("up", "down", "reconnect", "logout"), "Tailscale action")
    argv = ["tailscale", action]
    if action == "up":
        if a.get("advertise_routes"):
            routes = str(a["advertise_routes"])
            if not re.match(r"^[0-9a-fA-F:.,/ -]+$", routes):
                raise ValidationError("invalid route list")
            argv += ["--advertise-routes", routes]
        if a.get("accept_routes"):
            argv.append("--accept-routes")
        if a.get("exit_node"):
            argv += ["--exit-node", v_ip(str(a["exit_node"]), "exit node")]
        if a.get("ssh"):
            argv.append("--ssh")
    return Prepared("tailscale_action", a, f"Tailscale {action}", [Cmd(argv)])


@register("zerotier_join")
def op_zerotier_join(a):
    nid = v_req(a, "network_id", 32)
    if not re.match(r"^[0-9a-fA-F]{16}$", nid):
        raise ValidationError("ZeroTier network id must be 16 hex digits")
    return Prepared("zerotier_join", a, f"Join ZeroTier network {nid}",
                    [Cmd(["zerotier-cli", "join", nid])])


@register("zerotier_leave")
def op_zerotier_leave(a):
    nid = v_req(a, "network_id", 32)
    if not re.match(r"^[0-9a-fA-F]{16}$", nid):
        raise ValidationError("ZeroTier network id must be 16 hex digits")
    return Prepared("zerotier_leave", a, f"Leave ZeroTier network {nid}",
                    [Cmd(["zerotier-cli", "leave", nid])])


@register("netbird_action")
def op_netbird_action(a):
    action = v_choice(v_req(a, "action"), ("up", "down", "status"), "NetBird action")
    return Prepared("netbird_action", a, f"NetBird {action}", [Cmd(["netbird", action])])


# ---------------- SSH server ----------------

SSHD_KEYS = {
    "Port": lambda v: str(v_int(v, "Port", 1, 65535)),
    "PermitRootLogin": lambda v: v_choice(v, ("yes", "no", "prohibit-password",
                                              "forced-commands-only"), "PermitRootLogin"),
    "PasswordAuthentication": lambda v: v_choice(v, ("yes", "no"), "PasswordAuthentication"),
    "PubkeyAuthentication": lambda v: v_choice(v, ("yes", "no"), "PubkeyAuthentication"),
    "KbdInteractiveAuthentication": lambda v: v_choice(v, ("yes", "no"), "KbdInteractiveAuthentication"),
    "X11Forwarding": lambda v: v_choice(v, ("yes", "no"), "X11Forwarding"),
    "AllowUsers": lambda v: _safe_sshd_list(v),
    "AllowGroups": lambda v: _safe_sshd_list(v),
    "DenyUsers": lambda v: _safe_sshd_list(v),
    "MaxAuthTries": lambda v: str(v_int(v, "MaxAuthTries", 1, 20)),
    "ClientAliveInterval": lambda v: str(v_int(v, "ClientAliveInterval", 0, 86400)),
    "ClientAliveCountMax": lambda v: str(v_int(v, "ClientAliveCountMax", 0, 1000)),
    "PermitEmptyPasswords": lambda v: v_choice(v, ("yes", "no"), "PermitEmptyPasswords"),
    "UsePAM": lambda v: v_choice(v, ("yes", "no"), "UsePAM"),
    "ListenAddress": lambda v: v_ip(v, "ListenAddress"),
    "LoginGraceTime": lambda v: _safe_sshd_list(v),
    "MaxStartups": lambda v: _sshd_maxstartups(v),
}
SSHD_DROPIN = "/etc/ssh/sshd_config.d/99-greyadm.conf"


def _safe_sshd_list(v: str) -> str:
    v = v.strip()
    if not re.match(r"^[A-Za-z0-9_.@* -]{1,256}$", v):
        raise ValidationError(f"invalid sshd value: {v!r}")
    return v


def _sshd_maxstartups(v: str) -> str:
    v = re.sub(r"\s+", "", v.strip())
    if re.match(r"^[0-9]+$", v):
        return str(v_int(v, "MaxStartups", 1, 1000))
    parts = v.split(":")
    if len(parts) == 3:
        for p in parts:
            v_int(p, "MaxStartups", 0, 1000)
        return v
    raise ValidationError(f"invalid MaxStartups: {v!r}")


@register("sshd_set")
def op_sshd_set(a):
    key = v_req(a, "key")
    if key not in SSHD_KEYS:
        raise ValidationError(f"unsupported sshd directive: {key!r}")
    value = SSHD_KEYS[key](v_req(a, "value", 256))
    old = safe_read(SSHD_DROPIN)
    lines, found = [], False
    for line in old.splitlines():
        s = line.strip()
        if s and not s.startswith("#") and s.split()[0].lower() == key.lower():
            lines.append(f"{key} {value}")
            found = True
        else:
            lines.append(line)
    if not found:
        lines.append(f"{key} {value}")
    header = "# Managed by greyadm\n"
    # drop any previous header line, including the pre-rename "yaist" one
    _old_headers = {header.strip(), "# Managed by yaist"}
    content = header + "\n".join([l for l in lines if l not in _old_headers]) + "\n"
    edits = [FileEdit(SSHD_DROPIN, content, 0o644, description=f"set sshd {key}")]
    cmds = [Cmd(["sshd", "-t"])]
    if os.path.exists("/run/systemd/system"):
        cmds.append(Cmd(["systemctl", "reload", "ssh"]))
    prep = Prepared("sshd_set", a, f"Set sshd {key} {value}", edits + cmds,
                    warnings=["Verify sshd -t output and keep an existing session open."])
    prep.mkdirs.append("/etc/ssh/sshd_config.d")
    return prep


# ---------------- NFS / Samba ----------------

NFS_CLIENT_RE = re.compile(r"^[A-Za-z0-9:.*/\[\]-]+\([a-z0-9_,()=.:-]+\)$")


@register("nfs_export_add")
def op_nfs_export_add(a):
    path = v_req(a, "path")
    if not path.startswith("/") or ".." in path.split("/") or not re.match(r"^[A-Za-z0-9_./@+-]+$", path):
        raise ValidationError(f"invalid export path: {path!r}")
    client = v_req(a, "client", 256)
    if not NFS_CLIENT_RE.match(client):
        raise ValidationError(f"invalid NFS client/options: {client!r}")
    line = f"{path} {client}"
    old = safe_read("/etc/exports")
    if any(l.strip() == line for l in old.splitlines()):
        raise ValidationError("identical export already present")
    new = old + ("" if old.endswith("\n") or not old else "\n") + line + "\n"
    edit = FileEdit("/etc/exports", new, 0o644, description=f"export {path}")
    return Prepared("nfs_export_add", a, f"Add NFS export {path} {client}",
                    [edit, Cmd(["exportfs", "-ra"])])


@register("nfs_export_remove")
def op_nfs_export_remove(a):
    path = v_req(a, "path")
    if not path.startswith("/") or ".." in path.split("/"):
        raise ValidationError("invalid export path")
    old = safe_read("/etc/exports")
    lines = old.splitlines()
    kept = [l for l in lines if not (l.strip() and not l.strip().startswith("#")
                                     and l.split()[0] == path)]
    if len(kept) == len(lines):
        raise ValidationError(f"no export found for {path}")
    edit = FileEdit("/etc/exports", "\n".join(kept) + ("\n" if kept else ""), 0o644,
                    description=f"remove export {path}")
    return Prepared("nfs_export_remove", a, f"Remove NFS export {path}",
                    [edit, Cmd(["exportfs", "-ra"])])


SMB_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


@register("samba_share_write")
def op_samba_share_write(a):
    name = v_req(a, "name")
    if name.lower() in ("global", "printers", "print$") or not SMB_NAME_RE.match(name):
        raise ValidationError(f"invalid share name: {name!r}")
    path = v_req(a, "path")
    if not path.startswith("/") or ".." in path.split("/") or any(c in path for c in " \t\n"):
        raise ValidationError(f"invalid share path: {path!r}")
    comment = v_opt(a, "comment", "", 128)
    if any(c in comment for c in "\n\r\x00"):
        raise ValidationError("invalid comment")
    writable = bool(a.get("writable", False))
    browseable = bool(a.get("browseable", True))
    guest = bool(a.get("guest", False))
    lines = [f"[{name}]", f"   path = {path}", f"   browseable = {'yes' if browseable else 'no'}",
             f"   read only = {'no' if writable else 'yes'}", f"   guest ok = {'yes' if guest else 'no'}"]
    if comment:
        lines.append(f"   comment = {comment}")
    old = safe_read("/etc/samba/smb.conf")
    if not old:
        raise ValidationError("/etc/samba/smb.conf not found")
    out = []
    skip = False
    for line in old.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            skip = s[1:-1].strip().lower() == name.lower()
        if not skip:
            out.append(line)
    out.extend([""] + lines)
    edit = FileEdit("/etc/samba/smb.conf", "\n".join(out) + "\n", 0o644,
                    description=f"write Samba share {name}")
    cmds = [Cmd(["testparm", "-s"])]
    if os.path.exists("/run/systemd/system"):
        cmds.append(Cmd(["systemctl", "reload", "smbd"]))
    return Prepared("samba_share_write", a, f"Configure Samba share {name}",
                    [edit] + cmds)


@register("samba_share_remove")
def op_samba_share_remove(a):
    name = v_req(a, "name")
    if not SMB_NAME_RE.match(name):
        raise ValidationError(f"invalid share name: {name!r}")
    old = safe_read("/etc/samba/smb.conf")
    lines = old.splitlines()
    out, skip, removed = [], False, False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if s[1:-1].strip().lower() == name.lower():
                skip = True
                removed = True
                continue
            skip = False
        if not skip:
            out.append(line)
    if not removed:
        raise ValidationError(f"Samba share not found: {name}")
    edit = FileEdit("/etc/samba/smb.conf", "\n".join(out).rstrip() + "\n", 0o644,
                    description=f"remove Samba share {name}")
    cmds = [Cmd(["testparm", "-s"])]
    if os.path.exists("/run/systemd/system"):
        cmds.append(Cmd(["systemctl", "reload", "smbd"]))
    return Prepared("samba_share_remove", a, f"Remove Samba share {name}", [edit] + cmds)


@register("samba_user_add", secret_keys=("password",))
def op_samba_user_add(a):
    user = v_user(v_req(a, "username"))
    pw = a.get("password")
    if not isinstance(pw, str) or len(pw) < 1 or "\n" in pw:
        raise ValidationError("valid password required")
    return Prepared("samba_user_add", a, f"Add/update Samba user {user}",
                    [Cmd(["smbpasswd", "-a", "-s", user], stdin=pw + "\n" + pw + "\n")])


@register("samba_user_remove")
def op_samba_user_remove(a):
    user = v_user(v_req(a, "username"))
    return Prepared("samba_user_remove", a, f"Remove Samba user {user}",
                    [Cmd(["smbpasswd", "-x", user])])


@register("wol_enable")
def op_wol_enable(a):
    iface = v_iface(v_req(a, "iface"))
    mode = v_choice(v_opt(a, "mode", "g"), ("g", "magic", "a", "b", "d"), "WoL mode")
    if mode == "magic":
        mode = "g"
    return Prepared("wol_enable", a, f"Enable Wake-on-LAN ({mode}) on {iface}",
                    [Cmd(["ethtool", "-s", iface, "wol", mode])])


@register("wol_wake")
def op_wol_wake(a):
    mac = v_req(a, "mac", 32)
    if not MAC_RE.match(mac):
        raise ValidationError(f"invalid MAC address: {mac!r}")
    iface = v_opt(a, "iface")
    if iface:
        v_iface(iface)
    return Prepared("wol_wake", a, f"Send Wake-on-LAN magic packet to {mac}",
                    [Cmd(["wakeonlan", mac] if not iface else ["etherwake", "-i", iface, mac])])
