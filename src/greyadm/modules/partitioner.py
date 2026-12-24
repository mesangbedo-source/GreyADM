"""Expert Partitioner module: disk/partition/LVM/RAID/LUKS storage views and
storage operations (all destructive operations go through the helper)."""
from __future__ import annotations

import json
import os
import re

from greyadm.core import storage_safety
from greyadm.modules import register_module
from greyadm.modules.base import (
    ModuleContext, confirm, draw_keyhints, fmt_bytes, have, list_view, menu,
    message_box, run, run_operation, search_menu, text_input,
)

FSTYPES = ("ext4", "ext3", "ext2", "xfs", "btrfs", "vfat", "ntfs", "ntfs3",
           "f2fs", "jfs", "reiserfs", "swap", "exfat", "linux-swap")

# Filesystem types the parted_mkpart op actually accepts (parted mkpart
# fstype names); the TUI must not offer types the op will reject.
MKPART_FSTYPES = ("ext4", "ext3", "ext2", "xfs", "btrfs", "fat32", "ntfs",
                  "linux-swap")


def _snapshot(ctx: ModuleContext) -> dict:
    return ctx.snapshot


def _refuse(stdscr, dev: str, op: str) -> bool:
    """TUI-level safety gate: explain why `dev` must not be touched.

    Returns True when the operation must be refused. The ops layer refuses
    too (defense in depth); this avoids collecting input for an operation
    that will be rejected and states the reason up front.
    """
    info = storage_safety.describe_target(dev)
    if info["in_use"]:
        message_box(stdscr, "Operation refused",
                    [f"{dev} is {info['in_use']} — refusing {op}.",
                     "Stop using the device first if this is intentional."],
                    True)
        return True
    if info["protected"]:
        why = ("the operating-system/boot disk" if info["os_disk"]
               else "a protected disk")
        message_box(stdscr, "Operation refused",
                    [f"{dev} is on {why}.",
                     "GreyADM protects the OS disk from destructive storage "
                     "operations."], True)
        return True
    return False


def _disks(ctx):
    d = _snapshot(ctx).get("probes", {}).get("disks", {})
    return d if d.get("available") else None


def _partitions_table(ctx):
    d = _disks(ctx)
    if not d:
        return [], []
    rows = []
    cols = [("disk", 14), ("partition", 14), ("size", 12), ("fstype", 10),
            ("uuid", 20), ("model", 22)]
    for disk in d.get("disks", []):
        rows.append([disk["path"], "(whole disk)", fmt_bytes(disk.get("size")),
                     disk.get("fstype") or "-", disk.get("uuid") or "-",
                     (disk.get("model") or "")[:22]])
        for p in disk.get("partitions", []):
            rows.append([disk["path"], p.get("name") or "", fmt_bytes(p.get("size")),
                         p.get("fstype") or "-", p.get("uuid") or "-",
                         (disk.get("model") or "")[:22]])
    return cols, rows


def _select_disk(ctx) -> str | None:
    d = _disks(ctx)
    if not d:
        message_box(ctx.stdscr, "Disks", ["disks probe unavailable"], True)
        return None
    items = []
    for disk in d.get("disks", []):
        desc = f"{fmt_bytes(disk.get('size'))} {disk.get('model') or ''}".strip()
        # Make protection visible before the user picks a disk.
        if storage_safety.is_protected(disk["path"]):
            desc = (desc + "  [PROTECTED — OS/mounted disk]").strip()
        # Hard rule: manipulate by stable disk ID, never by kernel letter.
        if not disk.get("byid_path"):
            desc = (desc + "  [no stable ID — manipulation disabled]").strip()
        ref = disk.get("byid_path") or disk["path"]
        items.append((ref, desc))
    idx = search_menu(ctx.stdscr, "Select disk", items, True)
    return items[idx][0] if idx >= 0 else None


def _stable_ref(ctx, value: str) -> str | None:
    """Map a user-entered device (kernel letter or stable ID) to its stable
    disk ID; None when the object has no stable ID (hard rule: refuse)."""
    value = (value or "").strip()
    if value.startswith("/dev/disk/by-"):
        return value
    d = _disks(ctx) or {}
    for disk in d.get("disks", []):
        if value in (disk.get("byid_path"), disk["path"],
                     f"/dev/{disk.get('name')}"):
            return disk.get("byid_path")
        for p in disk.get("partitions", []):
            if value in (p.get("byid_path"), p["path"],
                         f"/dev/{p.get('name')}"):
                return p.get("byid_path")
    return None


def _partition_actions(stdscr, ctx: ModuleContext, disk: str, partname: str,
                       pref: str = "") -> None:
    # pref: stable disk ID of the partition (hard-rule target); falls back to
    # the kernel path only for emulated/ID-less devices, which the ops then
    # refuse unless emulated.
    while True:
        items = [
            ("Resize", "Change end position (parted resizepart)"),
            ("Delete", "Remove partition (irreversible)"),
            ("Set flag", "boot/esp/lvm/..."),
            ("Name", "GPT partition name"),
            ("Create filesystem", "mkfs (irreversible — destroys data)"),
            ("Mount", "Mount at a target directory"),
            ("Unmount", "Unmount the partition"),
            ("Persistent mount", "Add /etc/fstab entry (UUID-based)"),
            ("Back", ""),
        ]
        idx = menu(stdscr, f"Partition {partname} on {disk}", items, True)
        if idx in (-1, 8):
            return
        if idx == 0:
            end = text_input(stdscr, f"New end (e.g. 100GiB or 100%):", True)
            if end:
                run_operation(stdscr, ctx, "parted_resizepart",
                              {"device": disk, "partition": int(re.sub(r"\D", "", partname)),
                               "end": end}, True)
        elif idx == 1:
            pdev = pref or f"/dev/{partname}"
            if _refuse(stdscr, pdev, "delete partition"):
                return
            if confirm(stdscr, f"Delete partition {partname} on {disk}? This is irreversible.", True):
                run_operation(stdscr, ctx, "parted_rm",
                              {"device": disk, "partition": int(re.sub(r"\D", "", partname))}, True)
        elif idx == 2:
            flag = menu(stdscr, "Flag", [("boot", ""), ("esp", ""), ("lvm", ""), ("raid", ""),
                                         ("bios_grub", ""), ("Back", "")], True)
            if flag >= 0 and flag < 5:
                state = menu(stdscr, "State", [("on", ""), ("off", "")], True)
                if state >= 0:
                    run_operation(stdscr, ctx, "parted_set_flag",
                                  {"device": disk, "partition": int(re.sub(r"\D", "", partname)),
                                   "flag": ["boot", "esp", "lvm", "raid", "bios_grub"][flag],
                                   "state": ["on", "off"][state]}, True)
        elif idx == 3:
            name = text_input(stdscr, "Partition name:", True)
            if name:
                run_operation(stdscr, ctx, "parted_name",
                              {"device": disk, "partition": int(re.sub(r"\D", "", partname)),
                               "name": name}, True)
        elif idx == 4:
            _mkfs_flow(stdscr, ctx, pref or f"/dev/{partname}")
        elif idx == 5:
            target = text_input(stdscr, "Mount target directory:", True,
                                f"/mnt/{partname}")
            if target:
                run_operation(stdscr, ctx, "mount",
                              {"source": pref or f"/dev/{partname}", "target": target}, True)
        elif idx == 6:
            run_operation(stdscr, ctx, "umount",
                          {"source": pref or f"/dev/{partname}"}, True)
        elif idx == 7:
            _fstab_flow(stdscr, ctx, pref or f"/dev/{partname}", partname)


MKFS_FSTYPES = ("ext4", "xfs", "btrfs", "vfat", "swap")


def _mkfs_flow(stdscr, ctx: ModuleContext, dev: str) -> None:
    if _refuse(stdscr, dev, "mkfs"):
        return
    fst = menu(stdscr, "Filesystem type", [(f, "") for f in MKFS_FSTYPES]
               + [("Back", "")], True)
    if fst < 0 or fst >= len(MKFS_FSTYPES):
        return
    fstype = MKFS_FSTYPES[fst]
    label = text_input(stdscr, "Label (optional):", True)
    args = {"device": dev, "fstype": fstype}
    if label:
        args["label"] = label
    if confirm(stdscr, f"Create {fstype} on {dev}? All existing data is "
                       "destroyed.", True):
        run_operation(stdscr, ctx, "mkfs", args, True)


def _fstab_flow(stdscr, ctx: ModuleContext, dev: str, partname: str) -> None:
    """Persistent mount: prefer UUID= references (survive name changes)."""
    d = _disks(ctx) or {}
    uuid = None
    fstype = None
    for disk in d.get("disks", []):
        for p in disk.get("partitions", []):
            if p.get("name") == partname:
                uuid = p.get("uuid")
                fstype = p.get("fstype")
    source = f"UUID={uuid}" if uuid else dev
    mp = text_input(stdscr, "Mount point:", True, f"/mnt/{partname}")
    if not mp:
        return
    opts = text_input(stdscr, "Options:", True, "defaults")
    run_operation(stdscr, ctx, "fstab_add",
                  {"device": source, "mountpoint": mp,
                   "fstype": fstype or "auto", "options": opts or "defaults"},
                  True)


def _disk_actions(stdscr, ctx: ModuleContext, disk: str) -> None:
    while True:
        d = _disks(ctx)
        diskinfo = next((x for x in (d or {}).get("disks", [])
                         if x["path"] == os.path.realpath(disk)
                         or x.get("byid_path") == disk), {})
        parts = diskinfo.get("partitions", [])
        partitems = [(p.get("name") or "",
                      f"{fmt_bytes(p.get('size'))} {p.get('fstype') or ''}",
                      p.get("byid_path") or p.get("path") or "")
                     for p in parts]
        items = [
            ("Create partition", "mkpart (GPT or MBR)"),
            ("Create partition table", "mklabel gpt/msdos (irreversible)"),
            ("Wipe filesystem signatures", "wipefs (irreversible)"),
            ("Resize filesystem", "grow filesystem after partition resize"),
            ("Create filesystem on disk", "mkfs whole disk (irreversible)"),
        ]
        for p in partitems:
            items.append((f"Partition {p[0]}", p[1]))
        items.append(("Back", ""))
        idx = menu(stdscr, f"Disk {disk}", items, True)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            if _refuse(stdscr, disk, "mkpart"):
                continue
            table = menu(stdscr, "Partition table type",
                         [("gpt", ""), ("msdos", "")], True)
            if table < 0:
                continue
            start = text_input(stdscr, "Start (e.g. 1MiB):", True)
            if not start:
                continue
            end = text_input(stdscr, "End (e.g. 100%):", True)
            if not end:
                continue
            fstype = menu(stdscr, "Filesystem type",
                          [(f, "") for f in MKPART_FSTYPES] + [("Back", "")], True)
            if fstype >= 0 and fstype < len(MKPART_FSTYPES):
                run_operation(stdscr, ctx, "parted_mkpart",
                              {"device": disk, "table": ["gpt", "msdos"][table],
                               "start": start, "end": end,
                               "fstype": MKPART_FSTYPES[fstype]},
                              True)
        elif idx == 1:
            if _refuse(stdscr, disk, "mklabel"):
                continue
            label = menu(stdscr, "Partition table type", [("gpt", ""), ("msdos", "")], True)
            if label >= 0:
                run_operation(stdscr, ctx, "parted_mklabel",
                              {"device": disk, "label": ["gpt", "msdos"][label]}, True)
        elif idx == 2:
            if _refuse(stdscr, disk, "wipefs"):
                continue
            if confirm(stdscr, f"Wipe all filesystem signatures on {disk}?", True):
                run_operation(stdscr, ctx, "wipefs", {"device": disk}, True)
        elif idx == 3:
            fs = menu(stdscr, "Filesystem type to grow", [("ext4", ""), ("xfs", ""), ("btrfs", "")], True)
            if fs >= 0:
                dev = text_input(stdscr, "Device or mountpoint to grow:", True)
                if dev and dev.startswith("/dev/"):
                    ref = _stable_ref(ctx, dev)
                    if not ref:
                        message_box(stdscr, "Operation refused",
                                    [f"{dev} has no stable disk ID — the hard "
                                     f"rule refuses kernel-letter targets."], True)
                        dev = ""
                    else:
                        dev = ref
                if dev:
                    run_operation(stdscr, ctx, "fs_resize",
                                  {"device": dev, "fstype": ["ext4", "xfs", "btrfs"][fs],
                                   "mountpoint": dev if dev.startswith("/") else ""}, True)
        elif idx == 4:
            _mkfs_flow(stdscr, ctx, disk)
        else:
            pi = idx - 5
            if 0 <= pi < len(partitems):
                _partition_actions(stdscr, ctx, disk, partitems[pi][0],
                                   partitems[pi][2])


def _lvm_table(ctx):
    l = _snapshot(ctx).get("probes", {}).get("lvm", {})
    cols = [("name", 20), ("type", 8), ("vg", 16), ("size", 12), ("attrs", 12)]
    rows = []
    if not l.get("available"):
        return cols, rows, l.get("reason", "")
    for pv in l.get("pvs", []):
        rows.append([pv.get("pv_name", ""), "PV", pv.get("vg_name", ""),
                     pv.get("pv_size", ""), ""])
    for vg in l.get("vgs", []):
        rows.append([vg.get("vg_name", ""), "VG", "", vg.get("vg_size", ""),
                     f"free={vg.get('vg_free', '')}"])
    for lv in l.get("lvs", []):
        rows.append([lv.get("lv_name", ""), "LV", lv.get("vg_name", ""),
                     lv.get("lv_size", ""), lv.get("lv_attr", "")])
    return cols, rows, ""


def _lvm_actions(stdscr, ctx: ModuleContext) -> None:
    while True:
        items = [
            ("Show table", "PVs, VGs and LVs"),
            ("Initialize PV", "pvcreate (irreversible)"),
            ("Create VG", "vgcreate"),
            ("Create LV", "lvcreate"),
            ("Delete LV", "lvremove (irreversible)"),
            ("Extend LV", "lvextend"),
            ("Shrink LV", "lvreduce (irreversible)"),
            ("Extend VG", "vgextend"),
            ("Delete VG", "vgremove (irreversible)"),
            ("Delete PV", "pvremove (irreversible)"),
            ("Back", ""),
        ]
        idx = menu(stdscr, "LVM", items, True)
        if idx in (-1, 10):
            return
        if idx == 0:
            cols, rows, reason = _lvm_table(ctx)
            if reason:
                message_box(stdscr, "LVM", [f"unavailable: {reason}"], True)
            else:
                list_view(stdscr, "LVM", cols, rows, True)
        elif idx == 1:
            dev = _select_disk(ctx)
            if dev:
                run_operation(stdscr, ctx, "pvcreate", {"device": dev}, True)
        elif idx == 2:
            vg = text_input(stdscr, "Volume group name:", True)
            if not vg:
                continue
            dev = _select_disk(ctx)
            if dev:
                run_operation(stdscr, ctx, "vgcreate",
                              {"vg": vg, "devices": [dev]}, True)
        elif idx == 3:
            vg = text_input(stdscr, "Volume group:", True)
            name = text_input(stdscr, "LV name:", True)
            size = text_input(stdscr, "Size (e.g. 10G, 100%FREE):", True)
            if vg and name and size:
                run_operation(stdscr, ctx, "lvcreate",
                              {"vg": vg, "name": name, "size": size}, True)
        elif idx == 4:
            lv = text_input(stdscr, "LV path (vg/lv):", True)
            if lv:
                run_operation(stdscr, ctx, "lvremove", {"lv": lv}, True)
        elif idx == 5:
            lv = text_input(stdscr, "LV path (vg/lv):", True)
            size = text_input(stdscr, "Extend by (e.g. +10G):", True)
            if lv and size:
                run_operation(stdscr, ctx, "lvextend",
                              {"lv": lv, "size": size}, True)
        elif idx == 6:
            lv = text_input(stdscr, "LV path (vg/lv):", True)
            size = text_input(stdscr, "New absolute size (e.g. 20G):", True)
            if lv and size:
                run_operation(stdscr, ctx, "lvreduce",
                              {"lv": lv, "size": size}, True)
        elif idx == 7:
            vg = text_input(stdscr, "Volume group:", True)
            dev = _select_disk(ctx)
            if vg and dev:
                run_operation(stdscr, ctx, "vgextend",
                              {"vg": vg, "devices": [dev]}, True)
        elif idx == 8:
            vg = text_input(stdscr, "Volume group to delete:", True)
            if vg:
                run_operation(stdscr, ctx, "vgremove", {"vg": vg}, True)
        elif idx == 9:
            dev = _select_disk(ctx)
            if dev:
                run_operation(stdscr, ctx, "pvremove", {"device": dev}, True)


MD_LEVELS_UI = ("linear", "raid0", "raid1", "raid4", "raid5", "raid6", "raid10")


def _sync_text(sync) -> str:
    """Render a raid-probe sync record for the array table (read-only)."""
    if not sync:
        return ""
    action = sync.get("action") or ""
    pct = sync.get("percent")
    return f"{action} {pct:g}%" if pct is not None else action


def _raid_actions(stdscr, ctx: ModuleContext) -> None:
    while True:
        items = [
            ("Show table", "MD arrays (read-only inventory + sync status)"),
            ("Create array", "mdadm --create (irreversible)"),
            ("Assemble", "mdadm --assemble [--scan]"),
            ("Stop array", "mdadm --stop"),
            ("Add member", "mdadm --add"),
            ("Mark member failed", "mdadm --fail"),
            ("Remove member", "mdadm --remove"),
            ("Replace member", "mdadm --replace (old -> new)"),
            ("Grow array", "mdadm --grow"),
            ("Back", ""),
        ]
        idx = menu(stdscr, "Software RAID (MD)", items, True)
        if idx in (-1, 9):
            return
        if idx == 0:
            r = _snapshot(ctx).get("probes", {}).get("raid", {})
            if not r.get("available"):
                message_box(stdscr, "MD RAID",
                            [f"unavailable: {r.get('reason')}"], True)
            else:
                cols = [("name", 12), ("status", 10), ("level", 8),
                        ("sync", 20), ("devices", 40)]
                rows = [[a["path"], a.get("status", ""), a.get("level") or "",
                         _sync_text(a.get("sync")),
                         ", ".join(d["device"] for d in a.get("devices", []))]
                        for a in r.get("arrays", [])]
                list_view(stdscr, "MD RAID", cols, rows, True)
        elif idx == 1:
            dev = text_input(stdscr, "Array device (e.g. /dev/md0):", True,
                             "/dev/md0")
            if not dev:
                continue
            lvl = menu(stdscr, "RAID level",
                       [(l, "") for l in MD_LEVELS_UI] + [("Back", "")], True)
            if lvl < 0 or lvl >= len(MD_LEVELS_UI):
                continue
            n = text_input(stdscr, "Number of active devices:", True, "2")
            members = text_input(stdscr,
                                 "Member devices (space-separated):", True)
            if n and members:
                refs = []
                ok = True
                for tok in members.split():
                    ref = _stable_ref(ctx, tok)
                    if not ref:
                        message_box(stdscr, "Operation refused",
                                    [f"{tok} has no stable disk ID — the hard "
                                     f"rule refuses kernel-letter RAID members."],
                                    True)
                        ok = False
                        break
                    refs.append(ref)
                if ok:
                    run_operation(stdscr, ctx, "mdadm_create",
                                  {"device": dev, "level": MD_LEVELS_UI[lvl],
                                   "raid_devices": n,
                                   "devices": refs}, True)
        elif idx == 2:
            dev = text_input(stdscr, "Array device (empty = scan all):", True)
            run_operation(stdscr, ctx, "mdadm_assemble",
                          {"device": dev or None, "scan": True}, True)
        elif idx == 3:
            dev = text_input(stdscr, "Array device:", True, "/dev/md0")
            if dev:
                run_operation(stdscr, ctx, "mdadm_stop", {"device": dev}, True)
        elif idx == 4:
            dev = text_input(stdscr, "Array device:", True, "/dev/md0")
            member = _select_disk(ctx)
            if dev and member:
                run_operation(stdscr, ctx, "mdadm_add",
                              {"device": dev, "member": member}, True)
        elif idx == 5:
            dev = text_input(stdscr, "Array device:", True, "/dev/md0")
            member = _select_disk(ctx)
            if dev and member:
                run_operation(stdscr, ctx, "mdadm_fail",
                              {"device": dev, "member": member}, True)
        elif idx == 6:
            dev = text_input(stdscr, "Array device:", True, "/dev/md0")
            member = _select_disk(ctx)
            if dev and member:
                run_operation(stdscr, ctx, "mdadm_remove",
                              {"device": dev, "member": member}, True)
        elif idx == 7:
            dev = text_input(stdscr, "Array device:", True, "/dev/md0")
            if not dev:
                continue
            old = text_input(stdscr, "ACTIVE member to replace (kernel name "
                                     "or stable ID):", True)
            if not old:
                continue
            old_ref = _stable_ref(ctx, old)
            if not old_ref:
                message_box(stdscr, "Operation refused",
                            [f"{old!r} has no stable disk ID — the hard "
                             f"rule refuses kernel-letter RAID members."], True)
                continue
            # New member: whole disk from the picker, or any device with a
            # stable ID (partition-level — single-disk multi-partition RAID
            # members ARE partitions).
            src = menu(stdscr, "New member",
                       [("Pick disk from list", ""),
                        ("Enter device (disk or partition)", "")], True)
            new_ref = None
            if src == 0:
                new_ref = _select_disk(ctx)
            elif src == 1:
                val = text_input(stdscr, "New member (kernel name or stable ID):",
                                 True)
                if val:
                    new_ref = _stable_ref(ctx, val)
                    if not new_ref:
                        message_box(stdscr, "Operation refused",
                                    [f"{val!r} has no stable disk ID — the "
                                     f"hard rule refuses kernel-letter RAID "
                                     f"members."], True)
            if new_ref:
                run_operation(stdscr, ctx, "mdadm_replace",
                              {"device": dev, "old": old_ref, "new": new_ref},
                              True)
        elif idx == 8:
            dev = text_input(stdscr, "Array device:", True, "/dev/md0")
            n = text_input(stdscr, "New number of devices:", True)
            if dev and n:
                run_operation(stdscr, ctx, "mdadm_grow",
                              {"device": dev, "raid_devices": n}, True)


def _luks_actions(stdscr, ctx: ModuleContext) -> None:
    while True:
        items = [
            ("Show table", "LUKS containers (read-only inventory)"),
            ("Format", "luksFormat (irreversible)"),
            ("Open", "Unlock as /dev/mapper/<name>"),
            ("Close", "Lock an open mapper"),
            ("Add key", "Add a second passphrase"),
            ("Header backup", "Save the LUKS header"),
            ("Back", ""),
        ]
        idx = menu(stdscr, "Encryption (LUKS)", items, True)
        if idx in (-1, 6):
            return
        if idx == 0:
            k = _snapshot(ctx).get("probes", {}).get("luks", {})
            if not k.get("available"):
                message_box(stdscr, "LUKS",
                            [f"unavailable: {k.get('reason')}"], True)
            else:
                cols = [("device", 24), ("fstype", 12), ("mapper", 20)]
                rows = [[c["device"], c.get("fstype") or "",
                         c.get("mapper") or "(closed)"]
                        for c in k.get("luks", [])]
                list_view(stdscr, "LUKS", cols, rows, True)
        elif idx == 1:
            dev = _select_disk(ctx)
            if not dev:
                continue
            pw = text_input(stdscr, "Passphrase:", True, "", True)
            if not pw:
                continue
            pw2 = text_input(stdscr, "Repeat passphrase:", True, "", True)
            if pw != pw2:
                message_box(stdscr, "LUKS", ["passphrases do not match"], True)
                continue
            run_operation(stdscr, ctx, "luks_format",
                          {"device": dev, "passphrase": pw}, True,
                          secret_keys=["passphrase"])
        elif idx == 2:
            dev = _select_disk(ctx)
            if not dev:
                continue
            name = text_input(stdscr, "Mapper name:", True,
                              os.path.basename(dev))
            pw = text_input(stdscr, "Passphrase:", True, "", True)
            if name and pw:
                run_operation(stdscr, ctx, "luks_open",
                              {"device": dev, "name": name,
                               "passphrase": pw}, True,
                              secret_keys=["passphrase"])
        elif idx == 3:
            name = text_input(stdscr, "Mapper name to close:", True)
            if name:
                run_operation(stdscr, ctx, "luks_close", {"name": name}, True)
        elif idx == 4:
            dev = _select_disk(ctx)
            if not dev:
                continue
            old = text_input(stdscr, "Current passphrase:", True, "", True)
            new = text_input(stdscr, "New passphrase:", True, "", True)
            if old and new:
                run_operation(stdscr, ctx, "luks_addkey",
                              {"device": dev, "passphrase": old,
                               "new_passphrase": new}, True,
                              secret_keys=["passphrase", "new_passphrase"])
        elif idx == 5:
            dev = _select_disk(ctx)
            if not dev:
                continue
            dest = text_input(stdscr, "Backup file path:", True,
                              f"/root/{os.path.basename(dev)}-luks-header.img")
            if dest:
                run_operation(stdscr, ctx, "luks_header_backup",
                              {"device": dev, "destination": dest}, True)


def run_partitioner(ctx: ModuleContext) -> None:
    import curses
    colors_ok = ctx._colors
    while True:
        items = [
            ("Partitions", "Disks, partitions and filesystems"),
            ("LVM", "Volume groups and logical volumes"),
            ("Software RAID", "MD arrays: create, stop, manage members"),
            ("Encryption (LUKS)", "Format, open, keys, header backup"),
            ("Mounts", "Current mount table"),
            ("Back", ""),
        ]
        idx = menu(ctx.stdscr, "Expert Partitioner", items, colors_ok)
        if idx in (-1, len(items) - 1):
            return
        if idx == 0:
            disk = _select_disk(ctx)
            if disk:
                _disk_actions(ctx.stdscr, ctx, disk)
        elif idx == 1:
            _lvm_actions(ctx.stdscr, ctx)
        elif idx == 2:
            _raid_actions(ctx.stdscr, ctx)
        elif idx == 3:
            _luks_actions(ctx.stdscr, ctx)
        elif idx == 4:
            m = _snapshot(ctx).get("probes", {}).get("mounts", {})
            if not m.get("available"):
                message_box(ctx.stdscr, "Mounts", [f"unavailable: {m.get('reason')}"], colors_ok)
            else:
                cols = [("target", 28), ("source", 24), ("fstype", 8), ("used", 10), ("size", 10)]
                rows = [[x.get("target", ""), x.get("source", ""), x.get("fstype") or "",
                         fmt_bytes(x.get("used")), fmt_bytes(x.get("size"))]
                        for x in m.get("mounts", [])]
                list_view(ctx.stdscr, "Mounts", cols, rows, colors_ok)


register_module("partitioner", "Storage", "Expert Partitioner",
                "Disks, partitions, LVM, RAID, LUKS, mounts", run_partitioner)
