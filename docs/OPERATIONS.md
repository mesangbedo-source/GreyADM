# GreyADM Operation Reference

**Generated:** 2026-12-16  
**Total operations:** 234  
**Execution:** All operations run through the validated helper with sudo-only access, explicit confirmation, and audit logging.

---

## Storage Operations (64)

### Partitions and Filesystems

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `partprobe` | device? | Re-read partition tables | reversible |
| `parted_mklabel` | device, label (gpt/msdos/loop) | Create partition table | **irreversible** |
| `parted_mkpart` | device, table, start, end, fstype | Create partition | reversible |
| `parted_rm` | device, partition | Delete partition | **irreversible** |
| `parted_resizepart` | device, partition, end | Resize partition | reversible |
| `parted_set_flag` | device, partition, flag, state | Set partition flag | reversible |
| `parted_name` | device, partition, name | Name GPT partition | reversible |
| `wipefs` | device | Erase filesystem signatures | **irreversible** |
| `mkfs` | device, fstype, label? | Create filesystem | **irreversible** |
| `fs_resize` | device, fstype, mountpoint? | Grow filesystem | reversible |
| `mount` | source, target, fstype?, options? | Mount filesystem | reversible |
| `umount` | target/source, lazy? | Unmount filesystem | reversible |
| `swapon` | device | Enable swap | reversible |
| `swapoff` | device | Disable swap | reversible |

### Mount Configuration

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `fstab_add` | device, mountpoint, fstype, options?, dump?, pass? | Add /etc/fstab entry | reversible |
| `fstab_remove` | mountpoint/device | Remove /etc/fstab entry | reversible |
| `crypttab_add` | name, device, keyfile?, options? | Add /etc/crypttab entry | reversible |
| `crypttab_remove` | name | Remove /etc/crypttab entry | reversible |

### LVM (6)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `pvcreate` | device | Initialize PV | **irreversible** |
| `vgcreate` | vg, devices | Create VG | reversible |
| `lvcreate` | vg, name, size, type?, origin?, pool?, mirrors? | Create LV | reversible |
| `lvremove` | lv | Delete LV | **irreversible** |
| `lvextend` | lv, size, resizefs? | Extend LV | reversible |
| `lvreduce` | lv, size, resizefs? | Shrink LV | **irreversible** |
| `lv_rename` | vg, name, new_name | Rename LV | reversible |
| `lvchange` | lv, action (activate/deactivate/refresh/merge) | LVM action | reversible |
| `vgextend` | vg, devices | Extend VG | reversible |
| `vgremove` | vg | Remove VG | **irreversible** |
| `pvremove` | device | Remove PV label | **irreversible** |

### MD RAID (8)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `mdadm_create` | device, level, raid_devices, devices, spare_devices?, metadata? | Create RAID array | **irreversible** |
| `mdadm_stop` | device | Stop array | reversible |
| `mdadm_assemble` | device?, scan? | Assemble array | reversible |
| `mdadm_add` | device, member | Add member | reversible |
| `mdadm_fail` | device, member | Mark member failed | reversible |
| `mdadm_remove` | device, member | Remove member | reversible |
| `mdadm_replace` | device, old, new | Replace member (fail → remove → add; `old` must be ACTIVE; same-disk partitions supported) | reversible |
| `mdadm_grow` | device, raid_devices, devices? | Grow array | reversible |
| `mdadm_zero_superblock` | device | Erase superblock | **irreversible** |

The internal `--remove` step of `mdadm_replace` retries a bounded number
of times (~1 s apart) on transient "Device or resource busy" only — the
kernel's fail→remove transition is racy (intermittent, quantified by
QA); every other error fails immediately and is never masked.

### LUKS (7)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `luks_format` | device, luks_version?, cipher?, passphrase | Format LUKS | **irreversible** |
| `luks_open` | device, name, passphrase?/keyfile? | Unlock LUKS | reversible |
| `luks_close` | name | Lock mapper | reversible |
| `luks_addkey` | device, passphrase, new_passphrase, keyslot? | Add key | reversible |
| `luks_removekey` | device, keyslot, passphrase | Remove key | **irreversible** |
| `luks_changekey` | device, passphrase, new_passphrase, keyslot? | Change key | reversible |
| `luks_header_backup` | device, destination | Backup header | reversible |
| `luks_header_restore` | device, source | Restore header | **irreversible** |

### ZFS (18)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `zpool_create` | pool, vdevs, properties? | Create pool | **irreversible** |
| `zpool_destroy` | pool, confirm_name | Destroy pool | **irreversible** |
| `zpool_scrub` | pool, action (start/stop/pause/status) | Scrub pool | reversible |
| `zpool_import` | pool?, no_mount? | Import pool | reversible |
| `zpool_export` | pool, force? | Export pool | reversible |
| `zpool_replace` | pool, old?, new, force? | Replace device | reversible |
| `zpool_add` | pool, vdevs, force? | Add vdev(s) | reversible |
| `zpool_attach` | pool, old, new, force? | Attach device | reversible |
| `zpool_detach` | pool, device | Detach device | reversible |
| `zpool_remove` | pool, device | Remove device | reversible |
| `zpool_set` | pool, property, value | Set pool property | reversible |
| `zpool_clear` | pool, device? | Clear errors | reversible |
| `zpool_online` | pool, device | Online device | reversible |
| `zpool_offline` | pool, device | Offline device | reversible |
| `zpool_labelclear` | device | Clear ZFS label | **irreversible** |
| `zfs_create` | dataset, kind?, volsize?, sparse?, properties? | Create dataset | reversible |
| `zfs_destroy` | dataset, recursive?, force?, confirm_name? | Destroy dataset | **irreversible** |
| `zfs_snapshot` | snapshot, recursive? | Create snapshot | reversible |
| `zfs_rollback` | snapshot, destroy_newer? | Rollback snapshot | **irreversible** |
| `zfs_clone` | snapshot, target, properties? | Clone dataset | reversible |
| `zfs_set` | dataset, property, value | Set property | reversible |
| `zfs_inherit` | dataset, property | Inherit property | reversible |
| `zfs_rename` | old, new, recursive?, force? | Rename dataset | reversible |
| `zfs_mount` | dataset, force? | Mount dataset | reversible |
| `zfs_unmount` | dataset, force? | Unmount dataset | reversible |
| `zfs_load_key` | dataset | Load encryption key | reversible |
| `zfs_unload_key` | dataset | Unload encryption key | reversible |
| `zfs_send` | snapshot, destination, recursive?, raw?, compressed?, incremental_from? | Send stream | reversible |
| `zfs_receive` | dataset, source, force? | Receive stream | irreversible? |

### Btrfs (20)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `btrfs_subvolume_create` | path | Create subvolume | reversible |
| `btrfs_subvolume_delete` | path | Delete subvolume | **irreversible** |
| `btrfs_subvolume_snapshot` | source, destination, readonly? | Create snapshot | reversible |
| `btrfs_subvolume_set_default` | subvolume_id, path | Set default subvolume | reversible |
| `btrfs_subvolume_list` | path | List subvolumes (read-only) | read-only |
| `btrfs_filesystem_resize` | path, size? | Resize filesystem | reversible |
| `btrfs_mkfs` | devices, data_profile?, metadata_profile?, mixed?, force?, label?, nodesize?, sectorsize? | Create filesystem (profiles incl. raid1c3/c4, raid5/6) | **irreversible** |
| `btrfs_balance` | path, action (start/stop/cancel/status), filters? | Balance | reversible |
| `btrfs_scrub` | path, action (start/cancel/status), readonly? | Scrub | reversible |
| `btrfs_device_stats` | path | Per-device error counters (read-only) | read-only |
| `btrfs_property_set` | path, property, value, force? | Set property | reversible |
| `btrfs_quota` | path, action (enable/disable/rescan), status? | Quota | reversible |
| `btrfs_device_add` | path, device, force? | Add device | reversible |
| `btrfs_device_remove` | path, device | Remove device | reversible |
| `btrfs_device_replace` | path, old_device, new_device, force? | Replace device in a mounted fs | reversible (cancelable) |
| `btrfs_device_scan` | device | Scan device | reversible |
| `btrfs_send` | subvolume, destination, parent?, compressed? | Send stream (incremental via parent) | reversible |
| `btrfs_receive` | destination, source | Receive stream | irreversible? |
| `btrfs_defragment` | path, recursive?, compress? | Defragment | reversible |
| `btrfs_restore` | device, destination, all_dev? | Recover files from a damaged fs (reads device only) | read-only on source |

Resumable replication: `btrfs_send`/`btrfs_receive` have no mid-stream
resume — btrfs-progs streams are atomic. The supported pattern for large or
interruptible replications is **incremental** send (`parent` argument): each
run ships only the delta since the parent snapshot, so an interrupted
replication continues with the next delta, never by resuming a stream.
(`zfs_send` follows the same model via `incremental_from`.)

---

## Software Operations (20)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `sources_write` | kind (deb822/list), name, content | Write repository | reversible |
| `sources_remove` | name, kind? | Remove repository | **irreversible** |
| `ppa_add` | ppa | Add PPA | reversible |
| `ppa_remove` | ppa | Remove PPA | **irreversible** |
| `apt_key_add` | name, url | Add repository key | reversible |
| `apt_key_remove` | name | Remove repository key | **irreversible** |
| `apt_update` | — | Refresh package lists | reversible |
| `apt_install` | packages, no_recommends?, allow_downgrade? | Install packages | reversible |
| `apt_remove` | packages | Remove packages | reversible |
| `apt_purge` | packages | Purge packages | **irreversible** |
| `apt_upgrade` | packages?, with_new? | Upgrade packages | reversible |
| `apt_autoremove` | — | Remove unused packages | reversible |
| `apt_clean` | action (clean/autoclean) | Clean cache | reversible |
| `apt_hold` | packages | Hold packages | reversible |
| `apt_unhold` | packages | Release holds | reversible |
| `apt_mark_auto` | packages | Mark automatic | reversible |
| `apt_mark_manual` | packages | Mark manual | reversible |
| `dpkg_install_local` | path | Install local DEB | reversible |
| `dpkg_configure` | — | Configure pending packages | reversible |
| `apt_repair` | — | Repair broken dependencies | reversible |
| `flatpak_install` | app, remote? | Install Flatpak | reversible |
| `flatpak_uninstall` | app | Uninstall Flatpak | reversible |
| `flatpak_update` | app? | Update Flatpak | reversible |
| `flatpak_remote_add` | name, url | Add remote | reversible |
| `flatpak_remote_remove` | name | Remove remote | **irreversible** |
| `flatpak_repair` | — | Repair installation | reversible |

---

## User/Security Operations (24)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `user_add` | username, shell?, home?, full_name?, groups?, create_home?, password? | Create user | reversible |
| `user_modify` | username, shell?, full_name?, groups?, append_groups?, home?, move_home?, lock?, password? | Modify user | reversible |
| `user_delete` | username, remove_home? | Delete user | **irreversible** |
| `user_lock` | username | Lock account | reversible |
| `user_unlock` | username | Unlock account | reversible |
| `user_set_password` | username, password | Set password | reversible |
| `user_expire` | username, days? | Set expiry | reversible |
| `password_policy` | minlen?, maxdays?, mindays?, warn?, minclass?, maxrepeat?, apply_user? | Update policy | reversible |
| `group_add` | group, gid? | Create group | reversible |
| `group_delete` | group | Delete group | **irreversible** |
| `group_modify` | group, new_name?, gid? | Modify group | reversible |
| `group_member_add` | group, username | Add member | reversible |
| `group_member_remove` | group, username | Remove member | reversible |
| `sudoers_write` | name, content | Write sudoers rule | reversible |
| `sudoers_remove` | name | Remove sudoers rule | **irreversible** |
| `chmod` | path, mode, recursive? | Change mode | reversible |
| `chown` | path, owner?, group?, recursive? | Change owner | reversible |
| `setfacl` | path, spec, action?, recursive? | Set ACL | reversible |
| `ufw_enable` | — | Enable firewall | reversible |
| `ufw_disable` | — | Disable firewall | reversible |
| `ufw_rule` | action (allow/deny/limit/reject), rule?, delete? | Manage rule | reversible |
| `ufw_default` | policy, direction | Set default policy | reversible |
| `apparmor_set` | profile, mode (enforce/complain/disable) | Set profile | reversible |
| `mok_enroll` | key, password | Enroll MOK | reversible |
| `mok_delete` | key | Delete MOK | reversible |
| `ca_cert_install` | name, pem | Install CA cert | reversible |
| `ca_cert_remove` | name | Remove CA cert | **irreversible** |

---

## System Operations (28)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `systemctl` | action (start/stop/restart/reload/try-restart/reload-or-restart/enable/disable/mask/unmask/reset-failed/status), unit, now? | Systemd action | reversible |
| `systemd_daemon_reload` | — | Reload systemd | reversible |
| `systemd_set_default` | target | Set default target | reversible |
| `systemd_unit_write` | name, content | Write unit file | reversible |
| `systemd_unit_remove` | name | Remove unit file | **irreversible** |
| `grub_default_set` | key, value | Set GRUB key | reversible |
| `grub_cmdline` | action (add/remove/set), param | Modify kernel cmdline | reversible |
| `grub_default_entry` | entry | Set default entry | reversible |
| `grub_reboot_once` | entry | Boot once | reversible |
| `efi_boot_create` | label, loader, disk, partition, extra_args? | Create EFI entry | reversible |
| `efi_boot_delete` | bootnum | Delete EFI entry | **irreversible** |
| `efi_boot_order` | order | Set boot order | reversible |
| `efi_boot_next` | bootnum | Set next boot | reversible |
| `efi_boot_active` | bootnum, active? | Enable/disable entry | reversible |
| `kernel_module_load` | module, options? | Load module | reversible |
| `kernel_module_unload` | module | Unload module | reversible |
| `modprobe_blacklist` | module, action (add/remove) | Blacklist module | reversible |
| `modprobe_option` | module, options? | Set module options | reversible |
| `initramfs_update` | kernel? | Update initramfs | reversible |
| `hostname_set` | hostname | Set hostname | reversible |
| `timezone_set` | timezone | Set timezone | reversible |
| `ntp_set` | enabled | Enable/disable NTP | reversible |
| `time_set` | datetime | Set clock | reversible |
| `rtc_local` | local? | Set RTC mode | reversible |
| `locale_set` | locale | Set locale | reversible |
| `locale_gen` | locale | Generate locale | reversible |
| `keymap_set` | keymap | Set console keymap | reversible |
| `x11_keymap` | layout, model?, variant?, options? | Set X11 keymap | reversible |
| `sysctl_set` | key, value? | Set sysctl | reversible |
| `sysctl_remove` | key | Remove sysctl | reversible |
| `environment_set` | key, value? | Set environment var | reversible |
| `cron_job_write` | name, schedule, user, command | Write cron job | reversible |
| `cron_job_remove` | name | Remove cron job | reversible |
| `logrotate_run` | config? | Force log rotation | reversible |
| `journal_vacuum` | mode (time/size), value | Vacuum journal | reversible |
| `rtc_wake_set` | epoch | Set RTC wake | reversible |
| `cpu_governor_set` | governor | Set CPU governor | reversible |
| `firmware_refresh` | — | Refresh firmware | reversible |
| `firmware_update` | device? | Install firmware | reversible |
| `fstrim` | — | Trim filesystems | reversible |
| `smart_test` | device, test? | SMART self-test | reversible |
| `nvme_self_test` | device | NVMe self-test | reversible |

---

## Network Operations (24)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `nmcli_connection` | action (up/down/modify/add/delete/reload/show), name?, type?, ifname?, properties? | NetworkManager connection | reversible |
| `nmcli_device` | action (connect/disconnect/reapply), iface | NetworkManager device | reversible |
| `nmcli_radio` | radio (wifi/wwan/all), state (on/off) | Toggle radio | reversible |
| `ip_link_add` | name, kind (bridge/vlan/bond/dummy), parent?, vlan_id?, bond_mode?, bond_options?, members? | Create interface | reversible |
| `ip_link_del` | name | Delete interface | **irreversible** |
| `ip_link_set` | name, state?, mtu?, master?, nomaster? | Configure interface | reversible |
| `ip_addr` | action (add/del/flush), iface, cidr? | Manage address | reversible |
| `ip_route` | action (add/del/replace), destination, via?, dev?, metric? | Manage route | reversible |
| `hosts_entry` | action (add/remove), ip, hostname | Manage /etc/hosts | reversible |
| `proxy_set` | http_proxy?, https_proxy?, no_proxy? | Set system proxy | reversible |
| `apt_proxy_set` | url | Set APT proxy | reversible |
| `apt_proxy_remove` | — | Remove APT proxy | reversible |
| `wireguard_write` | name, content | Write WireGuard config | reversible |
| `wireguard_up` | name | Bring up WG | reversible |
| `wireguard_down` | name | Bring down WG | reversible |
| `tailscale_action` | action (up/down/reconnect/logout), advertise_routes?, accept_routes?, exit_node?, ssh? | Tailscale action | reversible |
| `zerotier_join` | network_id | Join ZeroTier network | reversible |
| `zerotier_leave` | network_id | Leave ZeroTier network | reversible |
| `netbird_action` | action (up/down/status) | NetBird action | reversible |
| `sshd_set` | key, value | Set sshd directive | reversible |
| `nfs_export_add` | path, client | Add NFS export | reversible |
| `nfs_export_remove` | path | Remove NFS export | reversible |
| `samba_share_write` | name, path, comment?, writable?, browseable?, guest? | Write Samba share | reversible |
| `samba_share_remove` | name | Remove Samba share | reversible |
| `samba_user_add` | username, password | Add Samba user | reversible |
| `samba_user_remove` | username | Remove Samba user | reversible |
| `wol_enable` | iface, mode? | Enable WoL | reversible |
| `wol_wake` | mac, iface? | Send magic packet | reversible |

---

## Virtualisation Operations (18)

| Operation | Arguments | Description | Risk |
|---|---|---|---|
| `virt_domain_action` | action (start/shutdown/reboot/destroy/suspend/resume/autostart/no-autostart/undefine/managedsave/snapshot-create/snapshot-revert/snapshot-delete), domain, snapshot? | Libvirt domain action | varies |
| `virt_define` | path | Define domain from XML | reversible |
| `virt_create` | name, memory, vcpus?, disk?, disk_size?, cdrom?, network?, os_variant?, import_disk?, no_graphics? | Create VM | reversible |
| `qemu_img_create` | path, format?, size | Create disk image | reversible |
| `qemu_img_resize` | path, size, shrink? | Resize disk image | reversible |
| `virsh_vol_create` | pool, name, capacity, format? | Create volume | reversible |
| `virsh_net_action` | action (start/destroy/autostart/no-autostart), network | Network action | varies |
| `virsh_pool_action` | action (start/destroy/autostart/no-autostart), pool | Pool action | varies |
| `container_action` | runtime (docker/podman), action (start/stop/restart/pause/unpause/rm/kill), container, force? | Container action | varies |
| `container_run` | runtime?, image, detach?, rm?, name?, ports?, volumes?, env?, restart?, network?, command? | Run container | reversible |
| `container_image_action` | runtime?, action (pull/remove/prune), image?, force? | Image action | varies |
| `container_volume_action` | runtime?, action (create/remove), name, force? | Volume action | varies |
| `container_network_action` | runtime?, action (create/remove), name | Network action | varies |
| `container_system_prune` | runtime?, what (images/containers/volumes/networks/system) | Prune | **irreversible** |
| `compose_action` | runtime?, path, action (up/down/pull/restart/stop/start), detach?, remove_orphans? | Compose action | varies |
| `rsync_backup` | source, destination, delete?, dry_run?, exclude? | Rsync backup | reversible |
| `restic_backup` | repository, paths, password_file?/password? | Restic backup | reversible |
| `borg_backup` | repository, archive, paths, passphrase_file?/passphrase? | Borg backup | reversible |
| `zfs_replicate_local` | snapshot, target, recursive?, raw?, force? | ZFS replication | varies |
| `btrfs_send_receive_local` | subvolume, destination, parent? | Btrfs replication | varies |
| `os_reboot_request` | action (reboot/poweroff), delay? | Reboot/shutdown | **irreversible** |

---

## Execution Flow

1. **Prepare:** Operation arguments are validated and a preview is generated (no execution).
2. **Preview:** Human-readable preview shows commands, file edits, warnings, and rollback hints.
3. **Confirm:** User confirms with explicit "YES" (irreversible operations require double confirmation).
4. **Execute:** Helper runs commands via sudo, applies file edits atomically with backups, creates ephemeral secret files (0600), and logs to `/var/log/greyadm.log`.
5. **Verify:** Optional post-execution verification commands run.
6. **Result:** Success/failure reported with any verification errors.

All operations are allow-listed; arbitrary shell commands are never executed. Secrets are passed via stdin or temporary files and are redacted in logs and previews.
