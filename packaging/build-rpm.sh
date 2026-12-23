#!/bin/bash
# Build a local Fedora RPM (noarch) + SRPM for yaist.
#
# Clean source tree: `git archive HEAD src/` — tracked files only, so the
# tarball never contains .venv, __pycache__, QA artifacts, screenshots,
# legacy/ or the packaged binaries (deb/rpm/AppImage) the repo carries.
# The build runs inside registry.fedoraproject.org/fedora:45 via rootless
# podman; nothing is installed on the host (same isolation as build-deb).
#
# Egress note (yaistDebian/fedora VM): direct outbound is blocked, so the
# image pull and the in-container dnf both go through the SOCKS5 proxy on
# the libvirt host bridge. Override/disable with YAIST_RPM_PROXY, e.g.:
#   YAIST_RPM_PROXY= bash packaging/build-rpm.sh 0.4.4
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="${1:-0.4.4}"
PROXY="${YAIST_RPM_PROXY-socks5h://192.168.122.1:8891}"
IMAGE=registry.fedoraproject.org/fedora:45
OUT=build/rpm

# 1. stage: clean tree + spec at tarball top level (rpmbuild -tb expects it)
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/yaist-$VERSION"
git archive HEAD src/ | tar -x -C "$STAGE/yaist-$VERSION"
cp packaging/rpm/yaist.spec "$STAGE/yaist-$VERSION/"
TARBALL="$STAGE/yaist-$VERSION.tar.gz"
tar czf "$TARBALL" -C "$STAGE" "yaist-$VERSION"
mkdir -p "$OUT"
cp "$TARBALL" "$OUT/"   # provenance: exact source tarball of this build

# sanity: the staged tree must not carry anything outside src/ + spec
if [ -n "$(git -C . status --porcelain)" ]; then
  echo "note: worktree differs from HEAD; building from committed HEAD (reproducible)" >&2
fi

# 2. build inside the container (pull + dnf + rpmbuild), artifacts -> build/rpm
mkdir -p "$OUT"
rm -f "$OUT"/yaist-*.rpm
RUN_ENV=()
DNF_OPTS=()
if [ -n "$PROXY" ]; then
  RUN_ENV=(-e "HTTPS_PROXY=$PROXY" -e "HTTP_PROXY=$PROXY")
  DNF_OPTS=(--setopt "proxy=$PROXY")
fi
podman run --rm "${RUN_ENV[@]}" \
  -v "$TARBALL:/tmp/$(basename "$TARBALL"):Z" -v "$PWD/$OUT:/out:Z" "$IMAGE" \
  bash -c "dnf -y ${DNF_OPTS[*]} install rpm-build tar && \
    rpmbuild -ta /tmp/$(basename "$TARBALL") --define '_topdir /tmp/rb' && \
    cp /tmp/rb/RPMS/noarch/*.rpm /tmp/rb/SRPMS/*.rpm /out/"

echo "built: $OUT/yaist-$VERSION-1*.rpm (+ .src.rpm)"