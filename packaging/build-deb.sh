#!/bin/bash
# Build a local Debian package for greyadm.
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:-1.0.2}"
PKG="greyadm_${VERSION}_all.deb"
BUILD="build/deb"

rm -rf "$BUILD"
mkdir -p "$BUILD/DEBIAN" "$BUILD/usr/lib/greyadm" "$BUILD/usr/bin" "$BUILD/usr/share/applications"

# official GreyADM icons into the hicolor icon theme (symbol, no wordmark)
for s in 16 24 32 48 64 128 256 512; do
  install -Dm 644 "assets/icons/${s}x${s}/greyadm.png" \
    "$BUILD/usr/share/icons/hicolor/${s}x${s}/apps/greyadm.png"
done
install -Dm 644 assets/icons/scalable/greyadm.svg \
  "$BUILD/usr/share/icons/hicolor/scalable/apps/greyadm.svg"

# copy source tree
cp -a src/greyadm "$BUILD/usr/lib/greyadm/"
find "$BUILD/usr/lib/greyadm" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$BUILD/usr/lib/greyadm" -name '*.pyc' -delete 2>/dev/null || true

# licensing and attribution documents.
# Installed world-readable (644) so the documents are readable by every
# user, not only root, and independent of the source checkout's modes.
# Debian convention also expects the copyright file beside the docs.
mkdir -p "$BUILD/usr/share/doc/greyadm"
install -m 644 LICENSE NOTICE LICENSING.md "$BUILD/usr/share/doc/greyadm/"
install -m 644 packaging/debian/copyright "$BUILD/usr/share/doc/greyadm/copyright"
cp packaging/debian/copyright "$BUILD/DEBIAN/copyright"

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
Exec=/usr/bin/greyadm
Icon=greyadm
Terminal=true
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
  systems (renamed from YaIST in 0.4.5). Conventional and
  AI-assisted administration, SSH remote management,
  storage/software/hardware modules. All privileged operations go
  through a validated helper with explicit confirmation and audit
  logging. Administration with less CLI.
EOF

# postinst: config migration for the naming eras stadmin -> yaist ->
# greyadm + conservative legacy sudoers handling.  SECURITY: installing
# GreyADM must not auto-grant privileges — this script creates NO
# sudoers rule (old packaging-era auto-grants are retired only when
# provably the old template; see below), and prerm removes no sudoers
# file (removal must not drop admin-managed authorization).  Config
# migration rules unchanged: never overwrite an existing greyadm
# config; greyadm wins when both eras are present (older data is left
# intact, not deleted); mv preserves ownership/modes.
cat > "$BUILD/DEBIAN/postinst" <<'POSTINST'
#!/bin/bash
set -e
# Derive the target user at install time — for the config migration's
# chown only; no privilege is involved.  dpkg runs maintainer scripts
# with a sanitized env, so SUDO_USER alone is not sufficient: prefer it
# only when it names an existing non-root user, else fall back to the
# first human user in /etc/passwd.
USER_NAME=""
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ] \
   && getent passwd "$SUDO_USER" >/dev/null 2>&1; then
  USER_NAME="$SUDO_USER"
fi
if [ -z "$USER_NAME" ]; then
  USER_NAME=$(awk -F: '$3>=1000 && $3<65534 && $7 !~ /(nologin|false)$/ {print $1; exit}' /etc/passwd 2>/dev/null || true)
fi
# migrate one user config dir: newest era wins, older data untouched
migrate_user_dir() {
  sub="$1"    # e.g. .config  (relative to $HOME)
  home="$2"
  [ -n "$home" ] || return 0
  if [ -d "$home/$sub/greyadm" ]; then
    return 0   # greyadm config already present: leave everything alone
  elif [ -d "$home/$sub/yaist" ]; then
    mv "$home/$sub/yaist" "$home/$sub/greyadm"
  elif [ -d "$home/$sub/stadmin" ]; then
    mv "$home/$sub/stadmin" "$home/$sub/greyadm"
  else
    return 0
  fi
  chown -R "$USER_NAME:" "$home/$sub/greyadm" || true
}
# Per-user migration only when a user could be derived
# (empty -> skip gracefully; the install must not fail).
if [ -n "$USER_NAME" ]; then
  USER_HOME=$(getent passwd "$USER_NAME" | cut -d: -f6)
  migrate_user_dir ".config" "$USER_HOME"
  migrate_user_dir ".local/state" "$USER_HOME"
fi

# system-level renames (root-owned; mv preserves ownership/modes;
# never clobber an existing greyadm target)
migrate_sys() {
  src="$1"; dst="$2"
  if [ -e "$src" ] && [ ! -e "$dst" ]; then mv "$src" "$dst"; fi
  return 0
}
migrate_sys /var/log/yaist.log /var/log/greyadm.log
migrate_sys /var/log/yaist /var/log/greyadm
migrate_sys /var/backups/yaist /var/backups/greyadm
migrate_sys /etc/apt/apt.conf.d/99yaist-proxy /etc/apt/apt.conf.d/99greyadm-proxy
migrate_sys /etc/security/pwquality.conf.d/99-yaist.conf /etc/security/pwquality.conf.d/99-greyadm.conf
for f in /etc/cron.d/yaist-*; do
  [ -e "$f" ] || continue
  migrate_sys "$f" "/etc/cron.d/greyadm-$(basename "$f" | sed 's/^yaist-//')"
done
# NOTE: /etc/sudoers.d/yaist-* are intentionally NOT renamed here —
# see the conservative sudoers handling below.

# stale-bytecode cleanup (mirrors the RPM %post): runtime-created,
# root-owned __pycache__ can shadow refreshed sources on same-NVR
# reinstalls (root cause of the historical stale-title incident).
# Covers the current install path and orphaned pre-rename era dirs
# (unowned files dpkg cannot remove on upgrade). Never fail the install.
find /usr/lib/greyadm /usr/lib/yaist -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true

# --- conservative legacy sudoers handling -----------------------------
# GreyADM never auto-grants privileges: this script creates NO sudoers
# file.  Previous packaging eras DID, so their auto-grants are retired
# only when provably the old packaging template: packaging_generated()
# matches files whose non-comment lines are all one/both of the narrow
# helper/iotop NOPASSWD rules (any user in the first field), with at
# least one rule line.  Matched greyadm-era drop-ins (99-greyadm and
# greyadm-*): remove + migration notice.  Anything else: PRESERVE
# (admin may have customized it) + notice.  99-yaist/99-stadmin/yaist-*
# have uncertain provenance: DO NOT touch — notice only (list paths).
packaging_generated() {
  awk '
    /^[[:space:]]*#/ || /^[[:space:]]*$/ { next }
    {
      n++
      if ($0 ~ /^[^[:space:]]+ ALL=\(root\) NOPASSWD: \/usr\/bin\/python3 \/usr\/lib\/greyadm\/greyadm\/core\/helper\.py \*$/) m++
      else if ($0 ~ /^[^[:space:]]+ ALL=\(root\) NOPASSWD: \/usr\/sbin\/iotop$/) m++
    }
    END { exit (n > 0 && m == n) ? 0 : 1 }
  ' "$1"
}
for f in /etc/sudoers.d/99-greyadm /etc/sudoers.d/greyadm-*; do
  [ -e "$f" ] || continue
  if packaging_generated "$f"; then
    rm -f "$f"
    echo "greyadm: retired the packaging-generated sudoers auto-grant ($f)."
    echo "greyadm: GreyADM never grants privileges automatically; an admin may"
    echo "greyadm: re-authorize the helper via"
    echo "greyadm:   python3 /usr/lib/greyadm/greyadm/core/helper.py --install-sudo"
    echo "greyadm: (as admin) or a rule of their choice via visudo."
  else
    echo "greyadm: preserved $f (content differs from the retired auto-grant template; admin-managed)."
  fi
done
legacy_found=""
for f in /etc/sudoers.d/99-yaist /etc/sudoers.d/99-stadmin /etc/sudoers.d/yaist-*; do
  [ -e "$f" ] || continue
  legacy_found="$legacy_found $f"
done
if [ -n "$legacy_found" ]; then
  echo "greyadm: NOTE: pre-greyadm-era sudoers drop-in(s) found:$legacy_found"
  echo "greyadm: greyadm does not modify or remove them (provenance uncertain);"
  echo "greyadm: review/remove them manually if desired."
fi
exit 0
POSTINST
chmod 755 "$BUILD/DEBIAN/postinst"

# prerm: GreyADM removes NO sudoers file — package removal must not drop
# admin-managed authorization (security model: packages never auto-grant,
# and never auto-revoke either; the admin owns /etc/sudoers.d).
cat > "$BUILD/DEBIAN/prerm" <<'PRERM'
#!/bin/bash
exit 0
PRERM
chmod 755 "$BUILD/DEBIAN/prerm"

dpkg-deb --build --root-owner-group "$BUILD" "$PKG"
echo "built $PKG"
