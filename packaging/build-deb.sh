#!/bin/bash
# Build a local Debian package for greyadm.
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:-0.4.5}"
PKG="greyadm_${VERSION}_all.deb"
BUILD="build/deb"

rm -rf "$BUILD"
mkdir -p "$BUILD/DEBIAN" "$BUILD/usr/lib/greyadm" "$BUILD/usr/bin" "$BUILD/usr/share/applications"

# copy source tree
cp -a src/greyadm "$BUILD/usr/lib/greyadm/"
find "$BUILD/usr/lib/greyadm" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$BUILD/usr/lib/greyadm" -name '*.pyc' -delete 2>/dev/null || true

# entry points
cat > "$BUILD/usr/bin/greyadm" <<'LAUNCH'
#!/bin/bash
export PYTHONPATH=/usr/lib/greyadm:$PYTHONPATH
exec /usr/bin/python3 -m greyadm "$@"
LAUNCH
chmod 755 "$BUILD/usr/bin/greyadm"

# desktop entry: launch NCurses centre in a terminal
cat > "$BUILD/usr/share/applications/greyadm.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=GreyADM
Comment=Administration with less CLI.
Exec=xfce4-terminal --title="GreyADM Control Centre" -x /usr/bin/python3 -m greyadm
Icon=utilities-system-settings
Terminal=false
Categories=System;Settings;
Keywords=greyadm;system;administration;storage;
DESKTOP

# control file
cat > "$BUILD/DEBIAN/control" <<EOF
Package: greyadm
Version: $VERSION
Section: admin
Priority: optional
Architecture: all
Depends: python3 (>= 3.8), python3-apt | python3-aptdaemon, util-linux,
 cryptsetup | cryptsetup-bin, btrfs-progs | btrfs, openssh-client
Recommends: lvm2
Conflicts: stadmin (<< 0.4.0), yaist (<< $VERSION)
Replaces: stadmin (<< 0.4.0), yaist (<< $VERSION)
Breaks: yaist (<< $VERSION)
Maintainer: Moses Olabhele Esangbedo <moses@esangbedo.com>
Description: GreyADM - Grey Administration Manager
  NCurses system administration suite for Debian and Ubuntu based
  systems (renamed from YaIST in $VERSION). Conventional and
  AI-assisted administration, SSH remote management,
  storage/software/hardware modules. All privileged operations go
  through a validated helper with explicit confirmation and audit
  logging. Administration with less CLI.
EOF

# postinst: sudoers rule + config migration for the naming eras
# stadmin -> yaist -> greyadm. Rules: never overwrite an existing
# greyadm config; greyadm wins when both eras are present (older data
# is left intact, not deleted); mv preserves ownership/modes.
USER_NAME="${SUDO_USER:-root}"
HELPER_PATH="/usr/lib/greyadm/greyadm/core/helper.py"
cat > "$BUILD/DEBIAN/postinst" <<POSTINST
#!/bin/bash
set -e
USER_NAME="$USER_NAME"
# migrate one user config dir: newest era wins, older data untouched
migrate_user_dir() {
  sub="\$1"    # e.g. .config  (relative to \$HOME)
  home="\$2"
  [ -n "\$home" ] || return 0
  if [ -d "\$home/\$sub/greyadm" ]; then
    return 0   # greyadm config already present: leave everything alone
  elif [ -d "\$home/\$sub/yaist" ]; then
    mv "\$home/\$sub/yaist" "\$home/\$sub/greyadm"
  elif [ -d "\$home/\$sub/stadmin" ]; then
    mv "\$home/\$sub/stadmin" "\$home/\$sub/greyadm"
  else
    return 0
  fi
  chown -R "\$USER_NAME:" "\$home/\$sub/greyadm" || true
}
USER_HOME=\$(getent passwd "\$USER_NAME" | cut -d: -f6)
migrate_user_dir ".config" "\$USER_HOME"
migrate_user_dir ".local/state" "\$USER_HOME"

# system-level renames (root-owned; mv preserves ownership/modes;
# never clobber an existing greyadm target)
migrate_sys() {
  src="\$1"; dst="\$2"
  if [ -e "\$src" ] && [ ! -e "\$dst" ]; then mv "\$src" "\$dst"; fi
  return 0
}
migrate_sys /var/log/yaist.log /var/log/greyadm.log
migrate_sys /var/log/yaist /var/log/greyadm
migrate_sys /var/backups/yaist /var/backups/greyadm
migrate_sys /etc/apt/apt.conf.d/99yaist-proxy /etc/apt/apt.conf.d/99greyadm-proxy
migrate_sys /etc/security/pwquality.conf.d/99-yaist.conf /etc/security/pwquality.conf.d/99-greyadm.conf
for f in /etc/cron.d/yaist-*; do
  [ -e "\$f" ] || continue
  migrate_sys "\$f" "/etc/cron.d/greyadm-\$(basename "\$f" | sed 's/^yaist-//')"
done
for f in /etc/sudoers.d/yaist-*; do
  [ -e "\$f" ] || continue
  migrate_sys "\$f" "/etc/sudoers.d/greyadm-\$(basename "\$f" | sed 's/^yaist-//')"
done

# stale-bytecode cleanup (mirrors the RPM %post): runtime-created,
# root-owned __pycache__ can shadow refreshed sources on same-NVR
# reinstalls (root cause of the historical stale-title incident).
# Covers the current install path and orphaned pre-rename era dirs
# (unowned files dpkg cannot remove on upgrade). Never fail the install.
find /usr/lib/greyadm /usr/lib/yaist -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true

cat > /etc/sudoers.d/99-greyadm <<EOF
# greyadm: narrow sudo rules for the helper and the iotop monitor
# NOTE: a sudoers command spec without arguments only matches argument-less
# invocations, so the helper rule must allow arguments explicitly.
$USER_NAME ALL=(root) NOPASSWD: /usr/bin/python3 $HELPER_PATH *
$USER_NAME ALL=(root) NOPASSWD: /usr/sbin/iotop
EOF
chmod 0440 /etc/sudoers.d/99-greyadm
visudo -cf /etc/sudoers.d/99-greyadm || true
# retire the previous eras' helper drop-ins (superseded by 99-greyadm)
rm -f /etc/sudoers.d/99-yaist /etc/sudoers.d/99-stadmin
exit 0
POSTINST
chmod 755 "$BUILD/DEBIAN/postinst"

# prerm: remove sudoers rule
cat > "$BUILD/DEBIAN/prerm" <<'PRERM'
#!/bin/bash
rm -f /etc/sudoers.d/99-greyadm
exit 0
PRERM
chmod 755 "$BUILD/DEBIAN/prerm"

dpkg-deb --build --root-owner-group "$BUILD" "$PKG"
echo "built $PKG"
