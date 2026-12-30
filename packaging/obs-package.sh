#!/bin/bash
# Regenerate the openSUSE Build Service (OBS) source package for a GreyADM
# release. This codifies the commissioning procedure for 0.4.5 so future
# releases reproduce the verified OBS packaging without repeating the
# corrections made during commissioning.
#
# Usage (from a checkout at the approved release tag):
#   bash packaging/obs-package.sh 0.4.6
#
# Outputs under build/obs/:
#   greyadm-<version>.tar.gz   RPM source tarball — build-rpm.sh staging
#                              convention: tracked src/ tree + assets/ +
#                              license files (git archive)
#                              + packaging/rpm/greyadm.spec at top level,
#                              top directory greyadm-<version>/
#   greyadm_<version>.tar.gz   DEB native source tarball (3.0 native):
#                              tracked src/ tree + assets/ + license files
#                              + packaging/debian/
#   greyadm_<version>.dsc      DEB source control file (checksums below)
#   SHA256SUMS.obs             provenance checksums of all of the above
#
# Commissioning lessons encoded here:
# - The DEB tarball name has NO .orig suffix: dpkg-source rejects
#   <pkg>_<ver>.orig.tar.gz for native-format packages.
# - debian/control declares debhelper-compat (= 13) in Build-Depends only;
#   a duplicate Build-Depends-Indep line makes dh fail ("Duplicate
#   debhelper-compat build-dependency").
# - debian/changelog version must match <version> (checked below).
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:?usage: packaging/obs-package.sh <version>}"
OUT=build/obs
rm -rf "$OUT"
mkdir -p "$OUT"

# sanity: version consistency in the DEB definitions
CHLOG_VER=$(head -1 packaging/debian/changelog | sed -E 's/^[^(]*\(([^)]+)\).*/\1/')
if [ "$CHLOG_VER" != "$VERSION" ]; then
  echo "error: packaging/debian/changelog version ($CHLOG_VER) != $VERSION — bump it first" >&2
  exit 1
fi

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

# --- RPM source tarball (build-rpm.sh staging convention) ---
mkdir -p "$STAGE/rpm/greyadm-$VERSION"
git archive HEAD src/ assets/ LICENSE NOTICE LICENSING.md | tar -x -C "$STAGE/rpm/greyadm-$VERSION"
cp packaging/rpm/greyadm.spec "$STAGE/rpm/greyadm-$VERSION/"
tar czf "$OUT/greyadm-$VERSION.tar.gz" -C "$STAGE/rpm" "greyadm-$VERSION"

# --- DEB native source tarball (3.0 native: src/ + debian/) ---
mkdir -p "$STAGE/deb/greyadm-$VERSION"
git archive HEAD src/ assets/ LICENSE NOTICE LICENSING.md | tar -x -C "$STAGE/deb/greyadm-$VERSION"
cp -a packaging/debian "$STAGE/deb/greyadm-$VERSION/debian"
tar czf "$OUT/greyadm_$VERSION.tar.gz" -C "$STAGE/deb" "greyadm-$VERSION"

# --- DEB source control (.dsc) — native format, no .orig suffix ---
T="$OUT/greyadm_$VERSION.tar.gz"
SIZE=$(stat -c %s "$T")
SHA256=$(sha256sum "$T" | cut -d" " -f1)
SHA1=$(sha1sum "$T" | cut -d" " -f1)
MD5=$(md5sum "$T" | cut -d" " -f1)
cat > "$OUT/greyadm_$VERSION.dsc" <<EOF
Format: 3.0 (native)
Source: greyadm
Binary: greyadm
Architecture: all
Version: $VERSION
Maintainer: Moses Olabhele Esangbedo <moses@esangbedo.com>
Standards-Version: 4.7.0
Build-Depends: debhelper-compat (= 13)
Checksums-Sha256:
 $SHA256 $SIZE greyadm_$VERSION.tar.gz
Checksums-Sha1:
 $SHA1 $SIZE greyadm_$VERSION.tar.gz
Files:
 $MD5 $SIZE greyadm_$VERSION.tar.gz
EOF

# --- provenance ---
( cd "$OUT" && sha256sum greyadm-"$VERSION".tar.gz greyadm_"$VERSION".tar.gz greyadm_"$VERSION".dsc > SHA256SUMS.obs )

echo "built OBS sources in $OUT/ — commit them to home:woximoxi/greyadm (osc, as woximoxi), then monitor:"
echo "  osc -A https://api.opensuse.org results home:woximoxi"
