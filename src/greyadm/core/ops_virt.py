"""Virtualisation (libvirt/QEMU), containers (Docker/Podman), and personal
backup/replication operations."""
from __future__ import annotations

import os
import re
import shlex
import shutil

from greyadm.core.ops import Cmd, FileEdit, Pipeline, Prepared, register
from greyadm.core.util import (
    ValidationError, v_choice, v_int, v_opt, v_req, v_user,
)

DOMAIN_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")
VIRT_URI_RE = re.compile(r"^(qemu|kvm|libvirt|test)(\+(ssh|tls))?://"
                         r"[A-Za-z0-9@:./_~-]+$")
IMAGE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./:@-]{0,255}$")
CONTAINER_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")
SIZE_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?[KMGTPE]?$")
PORT_RE = re.compile(r"^(?:[0-9.:]+:)?[0-9]+(?::[0-9]+)?(?:/(tcp|udp))?$")


def v_abs_path(path: str, what: str = "path") -> str:
    path = v_opt({"p": path}, "p", maxlen=1024)
    if not path.startswith("/") or ".." in path.split("/") or any(
            c in path for c in "\n\r\x00;`$|&<>"):
        raise ValidationError(f"invalid absolute {what}: {path!r}")
    return path


def v_size(value: str) -> str:
    if not SIZE_RE.match(value):
        raise ValidationError(f"invalid size: {value!r}")
    return value


# ---------------- libvirt / QEMU ----------------

VIRT_ACTIONS = {
    "start": ["virsh", "start"],
    "shutdown": ["virsh", "shutdown"],
    "reboot": ["virsh", "reboot"],
    "destroy": ["virsh", "destroy"],
    "suspend": ["virsh", "suspend"],
    "resume": ["virsh", "resume"],
    "autostart": ["virsh", "autostart"],
    "no-autostart": ["virsh", "autostart", "--disable"],
    "undefine": ["virsh", "undefine"],
    "managedsave": ["virsh", "managedsave"],
    "snapshot-create": ["virsh", "snapshot-create-as"],
}


@register("virt_domain_action", irreversible=True)
def op_virt_domain_action(a):
    action = v_choice(v_req(a, "action"), tuple(VIRT_ACTIONS), "virt action")
    domain = v_req(a, "domain")
    if not DOMAIN_RE.match(domain):
        raise ValidationError(f"invalid domain name: {domain!r}")
    uri = v_opt(a, "uri", "")
    if uri and not VIRT_URI_RE.match(uri):
        raise ValidationError(f"invalid libvirt connection URI: {uri!r}")
    argv = list(VIRT_ACTIONS[action])
    if uri:
        argv += ["-c", uri]
    if action in ("snapshot-create", "snapshot-revert", "snapshot-delete"):
        snap = v_req(a, "snapshot")
        if not DOMAIN_RE.match(snap):
            raise ValidationError(f"invalid snapshot name: {snap!r}")
    if action == "snapshot-create":
        argv += [domain, snap]
    elif action == "snapshot-revert":
        argv = ["virsh", "snapshot-revert", domain, snap]
    elif action == "snapshot-delete":
        argv = ["virsh", "snapshot-delete", domain, snap]
    else:
        argv.append(domain)
    irreversible = action in ("undefine", "destroy", "snapshot-revert", "snapshot-delete")
    desc = f"Libvirt {action.replace('-', ' ')} {domain}"
    prep = Prepared("virt_domain_action", a, desc, [Cmd(argv)],
                    irreversible=irreversible,
                    rollback_hint="Domain definition can be restored from XML backup." if action == "undefine" else "")
    if action in ("snapshot-create", "snapshot-revert", "snapshot-delete") or "snapshot" in a:
        pass
    return prep


@register("virt_define")
def op_virt_define(a):
    path = v_abs_path(v_req(a, "path"), "XML path")
    if not path.lower().endswith(".xml"):
        raise ValidationError("domain definition must be an .xml file")
    if not os.path.isfile(path):
        raise ValidationError(f"XML file not found: {path}")
    return Prepared("virt_define", a, f"Define libvirt domain from {path}",
                    [Cmd(["virsh", "define", path])])


@register("virt_create")
def op_virt_create(a):
    name = v_req(a, "name")
    if not DOMAIN_RE.match(name):
        raise ValidationError(f"invalid VM name: {name!r}")
    mem = v_int(v_req(a, "memory"), "memory (MiB)", 128, 4 * 1024 * 1024)
    vcpus = v_int(v_opt(a, "vcpus", "2"), "vCPUs", 1, 1024)
    disk = v_opt(a, "disk")
    if disk:
        v_abs_path(disk, "disk path")
    size = v_opt(a, "disk_size")
    if size:
        v_size(size)
    if not disk and not a.get("cdrom"):
        raise ValidationError("disk path or installation ISO required")
    argv = ["virt-install", "--name", name, "--memory", str(mem),
            "--vcpus", str(vcpus)]
    if disk:
        argv += ["--disk", f"path={disk}" + (f",size={size}" if size and not os.path.exists(disk) else "")]
        if not os.path.exists(disk) and not size:
            raise ValidationError("new disk requires disk_size")
    cdrom = v_opt(a, "cdrom")
    if cdrom:
        v_abs_path(cdrom, "ISO path")
        argv += ["--cdrom", cdrom]
    network = v_opt(a, "network", "default")
    if network:
        v_choice(network, ("default", "none"), "network") if network in ("default", "none") else None
        if network not in ("default", "none") and not re.match(r"^[A-Za-z0-9_.-]+$", network):
            raise ValidationError("invalid libvirt network name")
        argv += ["--network", "none" if network == "none" else f"network={network}"]
    if a.get("no_graphics", True):
        argv += ["--graphics", "none"]
    if a.get("import_disk"):
        argv.append("--import")
    if a.get("os_variant"):
        variant = str(a["os_variant"])
        if not re.match(r"^[A-Za-z0-9_.-]+$", variant):
            raise ValidationError("invalid os-variant")
        argv += ["--os-variant", variant]
    return Prepared("virt_create", a, f"Create virtual machine {name}",
                    [Cmd(argv)], rollback_hint=f"virsh undefine {name} --remove-all-storage (if appropriate)")


@register("qemu_img_create")
def op_qemu_img_create(a):
    path = v_abs_path(v_req(a, "path"), "image path")
    if os.path.exists(path):
        raise ValidationError(f"image path already exists: {path}")
    fmt = v_choice(v_opt(a, "format", "qcow2"), ("qcow2", "raw", "vmdk", "vdi", "vhdx"), "format")
    size = v_size(v_req(a, "size"))
    prep = Prepared("qemu_img_create", a, f"Create {fmt} disk image {path} ({size})",
                    [Cmd(["qemu-img", "create", "-f", fmt, path, size])],
                    rollback_hint=f"rm {path}")
    return prep


@register("qemu_img_resize")
def op_qemu_img_resize(a):
    path = v_abs_path(v_req(a, "path"), "image path")
    if not os.path.isfile(path):
        raise ValidationError(f"image not found: {path}")
    size = v_size(v_req(a, "size"))
    argv = ["qemu-img", "resize", path, size]
    if a.get("shrink"):
        argv.insert(2, "--shrink")
    return Prepared("qemu_img_resize", a, f"Resize disk image {path} to {size}", [Cmd(argv)])


@register("virsh_vol_create")
def op_virsh_vol_create(a):
    pool = v_req(a, "pool")
    if not DOMAIN_RE.match(pool):
        raise ValidationError("invalid storage pool name")
    name = v_req(a, "name")
    if not DOMAIN_RE.match(name):
        raise ValidationError("invalid volume name")
    cap = v_size(v_req(a, "capacity"))
    argv = ["virsh", "vol-create-as", pool, name, cap]
    if a.get("format"):
        fmt = v_choice(str(a["format"]), ("qcow2", "raw", "vmdk"), "format")
        argv += ["--format", fmt]
    return Prepared("virsh_vol_create", a, f"Create libvirt volume {pool}/{name}",
                    [Cmd(argv)], rollback_hint=f"virsh vol-delete --pool {pool} {name}")


@register("virsh_net_action")
def op_virsh_net_action(a):
    action = v_choice(v_req(a, "action"), ("start", "destroy", "autostart", "no-autostart"),
                      "network action")
    net = v_req(a, "network")
    if not DOMAIN_RE.match(net):
        raise ValidationError("invalid network name")
    if action == "start":
        argv = ["virsh", "net-start", net]
    elif action == "destroy":
        argv = ["virsh", "net-destroy", net]
    elif action == "autostart":
        argv = ["virsh", "net-autostart", net]
    else:
        argv = ["virsh", "net-autostart", "--disable", net]
    return Prepared("virsh_net_action", a, f"Libvirt network {action} {net}",
                    [Cmd(argv)], irreversible=(action == "destroy"))


@register("virsh_pool_action")
def op_virsh_pool_action(a):
    action = v_choice(v_req(a, "action"), ("start", "destroy", "autostart", "no-autostart"),
                      "pool action")
    pool = v_req(a, "pool")
    if not DOMAIN_RE.match(pool):
        raise ValidationError("invalid pool name")
    if action == "start":
        argv = ["virsh", "pool-start", pool]
    elif action == "destroy":
        argv = ["virsh", "pool-destroy", pool]
    elif action == "autostart":
        argv = ["virsh", "pool-autostart", pool]
    else:
        argv = ["virsh", "pool-autostart", "--disable", pool]
    return Prepared("virsh_pool_action", a, f"Libvirt pool {action} {pool}", [Cmd(argv)])


# ---------------- containers ----------------

def _runtime(a) -> str:
    return v_choice(v_opt(a, "runtime", "docker"), ("docker", "podman"), "container runtime")


def _container(a) -> str:
    name = v_req(a, "container")
    if not CONTAINER_RE.match(name):
        raise ValidationError(f"invalid container name: {name!r}")
    return name


@register("container_action")
def op_container_action(a):
    rt = _runtime(a)
    name = _container(a)
    action = v_choice(v_req(a, "action"),
                      ("start", "stop", "restart", "pause", "unpause", "rm", "kill"),
                      "container action")
    if action == "rm":
        argv = [rt, "rm"] + (["-f"] if a.get("force") else []) + [name]
        return Prepared("container_action", a, f"Remove container {name}",
                        [Cmd(argv)], irreversible=True)
    return Prepared("container_action", a, f"{rt} {action} {name}",
                    [Cmd([rt, action, name])])


@register("container_run")
def op_container_run(a):
    rt = _runtime(a)
    image = v_req(a, "image", 256)
    if not IMAGE_RE.match(image):
        raise ValidationError(f"invalid container image reference: {image!r}")
    argv = [rt, "run"]
    if a.get("detach", True):
        argv.append("-d")
    if a.get("rm"):
        argv.append("--rm")
    name = v_opt(a, "name")
    if name:
        if not CONTAINER_RE.match(name):
            raise ValidationError(f"invalid container name: {name!r}")
        argv += ["--name", name]
    for p in a.get("ports") or []:
        p = str(p)
        if not PORT_RE.match(p):
            raise ValidationError(f"invalid port mapping: {p!r}")
        argv += ["-p", p]
    for v in a.get("volumes") or []:
        v = str(v)
        if not re.match(r"^/[A-Za-z0-9_./@+-]*:[A-Za-z0-9_./@+-]+(?::(ro|rw))?$", v) or ".." in v.split("/"):
            raise ValidationError(f"invalid volume mapping: {v!r}")
        argv += ["-v", v]
    for e in a.get("env") or []:
        e = str(e)
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=[^\n\r\x00]*$", e):
            raise ValidationError(f"invalid environment entry: {e!r}")
        argv += ["-e", e]
    if a.get("restart"):
        policy = v_choice(str(a["restart"]), ("no", "on-failure", "always", "unless-stopped"),
                          "restart policy")
        argv += ["--restart", policy]
    if a.get("network"):
        net = str(a["network"])
        if not re.match(r"^[A-Za-z0-9_.-]+$", net):
            raise ValidationError("invalid network name")
        argv += ["--network", net]
    argv.append(image)
    if a.get("command"):
        cmd = str(a["command"])
        try:
            toks = shlex.split(cmd)
        except ValueError as e:
            raise ValidationError(f"invalid command: {e}")
        argv += toks
    return Prepared("container_run", a, f"Run container from {image}",
                    [Cmd(argv)], rollback_hint=f"{rt} rm -f {name}" if name else "")


@register("container_image_action")
def op_container_image_action(a):
    rt = _runtime(a)
    action = v_choice(v_req(a, "action"), ("pull", "remove", "prune"), "image action")
    if action == "prune":
        return Prepared("container_image_action", a, f"{rt} image prune",
                        [Cmd([rt, "image", "prune", "-f"])], irreversible=True)
    image = v_req(a, "image", 256)
    if not IMAGE_RE.match(image):
        raise ValidationError(f"invalid image reference: {image!r}")
    if action == "remove":
        return Prepared("container_image_action", a, f"Remove image {image}",
                        [Cmd([rt, "image", "rm"] + (["-f"] if a.get("force") else []) + [image])],
                        irreversible=True)
    return Prepared("container_image_action", a, f"Pull image {image}",
                    [Cmd([rt, "image", "pull", image])])


@register("container_volume_action")
def op_container_volume_action(a):
    rt = _runtime(a)
    action = v_choice(v_req(a, "action"), ("create", "remove"), "volume action")
    name = v_req(a, "name")
    if not CONTAINER_RE.match(name):
        raise ValidationError(f"invalid volume name: {name!r}")
    if action == "create":
        return Prepared("container_volume_action", a, f"Create volume {name}",
                        [Cmd([rt, "volume", "create", name])])
    return Prepared("container_volume_action", a, f"Remove volume {name}",
                    [Cmd([rt, "volume", "rm"] + (["-f"] if a.get("force") else []) + [name])],
                    irreversible=True)


@register("container_network_action")
def op_container_network_action(a):
    rt = _runtime(a)
    action = v_choice(v_req(a, "action"), ("create", "remove"), "network action")
    name = v_req(a, "name")
    if not CONTAINER_RE.match(name):
        raise ValidationError(f"invalid network name: {name!r}")
    if action == "create":
        return Prepared("container_network_action", a, f"Create container network {name}",
                        [Cmd([rt, "network", "create", name])])
    return Prepared("container_network_action", a, f"Remove container network {name}",
                    [Cmd([rt, "network", "rm", name])], irreversible=True)


@register("container_system_prune", irreversible=True)
def op_container_prune(a):
    rt = _runtime(a)
    what = v_choice(v_req(a, "what"), ("images", "containers", "volumes", "networks", "system"),
                    "prune target")
    if what == "system":
        argv = [rt, "system", "prune", "-af"]
    elif what == "volumes":
        argv = [rt, "volume", "prune", "-f"]
    else:
        argv = [rt, what, "prune", "-f"]
    return Prepared("container_system_prune", a, f"Prune {what} ({rt})",
                    [Cmd(argv)], irreversible=True)


@register("compose_action")
def op_compose_action(a):
    rt = _runtime(a)
    path = v_abs_path(v_req(a, "path"), "compose file")
    if not path.lower().endswith((".yml", ".yaml")):
        raise ValidationError("compose file must be .yml or .yaml")
    if not os.path.isfile(path):
        raise ValidationError(f"compose file not found: {path}")
    action = v_choice(v_req(a, "action"), ("up", "down", "pull", "restart", "stop", "start"),
                      "compose action")
    if rt == "docker":
        base = ["docker", "compose", "-f", path]
    elif shutil.which("podman-compose"):
        base = ["podman-compose", "-f", path]
    else:
        base = ["podman", "compose", "-f", path]
    argv = base + [action]
    if action == "up" and a.get("detach", True):
        argv.append("-d")
    if action == "down" and a.get("remove_orphans"):
        argv.append("--remove-orphans")
    return Prepared("compose_action", a, f"Compose project {action}: {path}",
                    [Cmd(argv)],
                    irreversible=(action == "down" and a.get("remove_orphans", False)))


# ---------------- backups & replication ----------------

@register("rsync_backup")
def op_rsync_backup(a):
    src = v_abs_path(v_req(a, "source"), "source path")
    dest = v_abs_path(v_req(a, "destination"), "destination path")
    if not os.path.exists(src):
        raise ValidationError(f"source path not found: {src}")
    argv = ["rsync", "-a", "--info=stats2"]
    if a.get("delete"):
        argv.append("--delete")
    if a.get("dry_run"):
        argv.append("--dry-run")
    for ex in a.get("exclude") or []:
        ex = str(ex)
        if "\n" in ex or "\x00" in ex or ex.startswith("-"):
            raise ValidationError("invalid exclude pattern")
        argv.append(f"--exclude={ex}")
    argv += [src, dest]
    prep = Prepared("rsync_backup", a, f"Rsync {src} -> {dest}",
                    [Cmd(argv)], rollback_hint="Restore changed files from destination backup copy.")
    if not os.path.isdir(dest):
        prep.mkdirs.append(dest)
    return prep


@register("restic_backup", secret_keys=("password",))
def op_restic_backup(a):
    repo = v_abs_path(v_req(a, "repository"), "repository path")
    paths = a.get("paths")
    if isinstance(paths, str):
        paths = shlex.split(paths)
    if not isinstance(paths, list) or not paths:
        raise ValidationError("at least one backup path required")
    paths = [v_abs_path(str(p), "backup path") for p in paths]
    for p in paths:
        if not os.path.exists(p):
            raise ValidationError(f"backup path not found: {p}")
    env = {"RESTIC_REPOSITORY": repo}
    if a.get("password_file"):
        pwf = v_abs_path(str(a["password_file"]), "password file")
        if not os.path.isfile(pwf):
            raise ValidationError(f"password file not found: {pwf}")
        env["RESTIC_PASSWORD_FILE"] = pwf
    elif a.get("password"):
        env["RESTIC_PASSWORD"] = str(a["password"])
    else:
        raise ValidationError("password_file or password required")
    argv = ["restic", "backup"] + paths
    # create repo if it doesn't look initialized
    cmds = []
    if not os.path.exists(os.path.join(repo, "config")) and not os.path.exists(os.path.join(repo, "keys")):
        cmds.append(Cmd(["restic", "init"], env=env))
    cmds.append(Cmd(argv, env=env))
    return Prepared("restic_backup", a, f"Restic backup {', '.join(paths)} -> {repo}", cmds)


@register("borg_backup", secret_keys=("passphrase",))
def op_borg_backup(a):
    repo = v_abs_path(v_req(a, "repository"), "repository path")
    archive = v_req(a, "archive", 128)
    if not re.match(r"^[A-Za-z0-9_.:@+-]+$", archive):
        raise ValidationError("invalid archive name")
    paths = a.get("paths")
    if isinstance(paths, str):
        paths = shlex.split(paths)
    if not isinstance(paths, list) or not paths:
        raise ValidationError("at least one backup path required")
    paths = [v_abs_path(str(p), "backup path") for p in paths]
    for p in paths:
        if not os.path.exists(p):
            raise ValidationError(f"backup path not found: {p}")
    env = {"BORG_REPO": repo}
    if a.get("passphrase"):
        env["BORG_PASSPHRASE"] = str(a["passphrase"])
    elif a.get("passphrase_file"):
        pwf = v_abs_path(str(a["passphrase_file"]), "passphrase file")
        if not os.path.isfile(pwf):
            raise ValidationError(f"passphrase file not found: {pwf}")
        env["BORG_PASSCOMMAND"] = f"cat {shlex.quote(pwf)}"
    else:
        raise ValidationError("passphrase or passphrase_file required")
    return Prepared("borg_backup", a, f"Borg backup {', '.join(paths)} -> {repo}::{archive}",
                    [Cmd(["borg", "create", f"{repo}::{archive}"] + paths, env=env)])


@register("zfs_replicate_local")
def op_zfs_replicate_local(a):
    snap = v_req(a, "snapshot")
    target = v_req(a, "target")
    if "@" not in snap or not re.match(r"^[A-Za-z0-9_][A-Za-z0-9_.:/@-]*$", snap):
        raise ValidationError("snapshot must be dataset@snapshot")
    if not re.match(r"^[A-Za-z0-9_][A-Za-z0-9_.:/@-]*$", target):
        raise ValidationError("invalid target dataset")
    send = ["zfs", "send"]
    if a.get("recursive"):
        send.append("-R")
    if a.get("raw"):
        send.append("-w")
    send.append(snap)
    recv = ["zfs", "receive"]
    if a.get("force"):
        recv.append("-F")
    recv.append(target)
    return Prepared("zfs_replicate_local", a, f"Replicate {snap} -> {target}",
                    [Pipeline([Cmd(send), Cmd(recv)])],
                    irreversible=bool(a.get("force")),
                    rollback_hint="Target dataset can be rolled back to its previous snapshot.")


@register("btrfs_send_receive_local")
def op_btrfs_send_receive_local(a):
    sub = v_abs_path(v_req(a, "subvolume"), "subvolume path")
    dest = v_abs_path(v_req(a, "destination"), "destination directory")
    if not os.path.isdir(dest):
        raise ValidationError(f"destination directory not found: {dest}")
    send = ["btrfs", "send"]
    if a.get("parent"):
        send += ["-p", v_abs_path(str(a["parent"]), "parent path")]
    send.append(sub)
    recv = ["btrfs", "receive", dest]
    return Prepared("btrfs_send_receive_local", a, f"Replicate Btrfs {sub} -> {dest}",
                    [Pipeline([Cmd(send), Cmd(recv)])])


@register("os_reboot_request")
def op_reboot_request(a):
    action = v_choice(v_req(a, "action"), ("reboot", "poweroff"), "power action")
    delay = v_int(v_opt(a, "delay", "5"), "delay seconds", 0, 3600)
    return Prepared("os_reboot_request", a, f"Schedule {action} in {delay}s",
                    [Cmd(["shutdown", "-r" if action == "reboot" else "-P", f"+{max(1, delay // 60)}" if delay >= 60 else "+0"])],
                    irreversible=True,
                    warnings=["Host will reboot/shutdown when executed."])
