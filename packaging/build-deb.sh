#!/bin/bash
# Build a local Debian package for yaist.
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:-0.4.3}"
PKG="yaist_${VERSION}_all.deb"
BUILD="build/deb"

rm -rf "$BUILD"
mkdir -p "$BUILD/DEBIAN" "$BUILD/usr/lib/yaist" "$BUILD/usr/bin" "$BUILD/usr/share/applications"

# copy source tree
cp -a src/yaist "$BUILD/usr/lib/yaist/"
find "$BUILD/usr/lib/yaist" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$BUILD/usr/lib/yaist" -name '*.pyc' -delete 2>/dev/null || true

# entry points
cat > "$BUILD/usr/bin/yaist" <<'LAUNCH'
#!/bin/bash
export PYTHONPATH=/usr/lib/yaist:$PYTHONPATH
exec /usr/bin/python3 -m yaist "$@"
LAUNCH
chmod 755 "$BUILD/usr/bin/yaist"

# desktop entry: launch NCurses centre in a terminal
cat > "$BUILD/usr/share/applications/yaist.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=YaIST System Administration
Comment=Yet another Intelligent Setup Tool - NCurses system administration centre
Exec=xfce4-terminal --title="YaIST System Administration" -x /usr/bin/python3 -m yaist
Icon=utilities-system-settings
Terminal=false
Categories=System;Settings;
Keywords=yast;system;administration;storage;
DESKTOP

# control file
cat > "$BUILD/DEBIAN/control" <<EOF
Package: yaist
Version: $VERSION
Section: admin
Priority: optional
Architecture: all
Depends: python3 (>= 3.8), python3-apt | python3-aptdaemon, util-linux,
 cryptsetup | cryptsetup-bin, btrfs-progs | btrfs, openssh-client
Recommends: lvm2
Conflicts: stadmin (<< 0.4.0)
Replaces: stadmin (<< 0.4.0)
Maintainer: Moses Olabhele Esangbedo <moses@esangbedo.com>
Description: YaIST - Yet another Intelligent Setup Tool
 YaST-inspired NCurses system administration suite for Debian and
 Ubuntu based systems. Conventional and AI-assisted administration,
 SSH remote management, storage/software/hardware modules. All
 privileged operations go through a validated helper with explicit
 confirmation and audit logging.
EOF

# postinst: sudoers rule + config migration from the stadmin naming era
USER_NAME="${SUDO_USER:-root}"
HELPER_PATH="/usr/lib/yaist/yaist/core/helper.py"
cat > "$BUILD/DEBIAN/postinst" <<POSTINST
#!/bin/bash
set -e
USER_HOME=\$(getent passwd "$USER_NAME" | cut -d: -f6)
if [ -n "\$USER_HOME" ]; then
  if [ -d "\$USER_HOME/.config/stadmin" ] && [ ! -d "\$USER_HOME/.config/yaist" ]; then
    mv "\$USER_HOME/.config/stadmin" "\$USER_HOME/.config/yaist"
    chown -R "$USER_NAME:" "\$USER_HOME/.config/yaist" || true
  fi
  if [ -d "\$USER_HOME/.local/state/stadmin" ] && [ ! -d "\$USER_HOME/.local/state/yaist" ]; then
    mv "\$USER_HOME/.local/state/stadmin" "\$USER_HOME/.local/state/yaist"
    chown -R "$USER_NAME:" "\$USER_HOME/.local/state/yaist" || true
  fi
fi
cat > /etc/sudoers.d/99-yaist <<EOF
# yaist: narrow sudo rules for the helper and the iotop monitor
# NOTE: a sudoers command spec without arguments only matches argument-less
# invocations, so the helper rule must allow arguments explicitly.
$USER_NAME ALL=(root) NOPASSWD: /usr/bin/python3 $HELPER_PATH *
$USER_NAME ALL=(root) NOPASSWD: /usr/sbin/iotop
EOF
chmod 0440 /etc/sudoers.d/99-yaist
visudo -cf /etc/sudoers.d/99-yaist || true
rm -f /etc/sudoers.d/99-stadmin
exit 0
POSTINST
chmod 755 "$BUILD/DEBIAN/postinst"

# prerm: remove sudoers rule
cat > "$BUILD/DEBIAN/prerm" <<'PRERM'
#!/bin/bash
rm -f /etc/sudoers.d/99-yaist
exit 0
PRERM
chmod 755 "$BUILD/DEBIAN/prerm"

dpkg-deb --build --root-owner-group "$BUILD" "$PKG"
echo "built $PKG"
