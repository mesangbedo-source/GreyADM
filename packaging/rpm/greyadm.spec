# RPM spec for greyadm (Grey Administration Manager — YaST-inspired NCurses
# administration suite; renamed from YaIST in 0.4.5).
# Build: use packaging/build-rpm.sh (repo root) — it stages a clean source
# tree via `git archive HEAD src/ LICENSE NOTICE LICENSING.md` (tracked files only: no venv,
# __pycache__, QA artifacts, screenshots, legacy/ or packaged binaries),
# adds this spec at the tarball top level, and runs rpmbuild -ta inside
# registry.fedoraproject.org/fedora:45 via rootless podman:
#   bash packaging/build-rpm.sh 0.4.5        # -> build/rpm/*.rpm
#
# License: Apache-2.0 — see the repository-root LICENSE, NOTICE and
# LICENSING.md files (included in this package via %license/%doc below).

Name:           greyadm
Version:        1.0.2
Release:        1%{?dist}
Summary:        GreyADM - Grey Administration Manager
License:        Apache-2.0
Packager:       Moses Olabhele Esangbedo <moses@esangbedo.com>
BuildArch:      noarch
Source0:        %{name}-%{version}.tar.gz
Requires:       python3
# Rename transition: replaces the pre-rename yaist package (< 0.4.5).
Obsoletes:      yaist < %{version}
Provides:       yaist = %{version}

%description
GreyADM (formerly YaIST) — NCurses control centre and system
administration modules for Linux. Pure-Python (standard library)
application with AI-assisted operations (multi-provider LLM), SSH
remote administration, libvirt over SSH, interactive monitors
(nvtop/htop/iotop) and MX-inspired utilities. Administration with
less CLI.

%prep
%setup -q

%install
rm -rf %{buildroot}
install -d %{buildroot}/usr/lib/greyadm
cp -a %{_builddir}/%{name}-%{version}/src/greyadm %{buildroot}/usr/lib/greyadm/
find %{buildroot} -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find %{buildroot} -name '*.pyc' -delete 2>/dev/null || true
# shebang-bearing modules: upstream ships them 644 (invoked via
# "python3 <file>"), but the shebang declares them directly executable —
# align the mode (rpmlint non-executable-script).
chmod 755 %{buildroot}/usr/lib/greyadm/greyadm/core/helper.py \
          %{buildroot}/usr/lib/greyadm/greyadm/ui/control_centre.py
install -d %{buildroot}/usr/bin
cat > %{buildroot}/usr/bin/greyadm <<'LAUNCH'
#!/bin/bash
export PYTHONPATH=/usr/lib/greyadm:$PYTHONPATH
exec /usr/bin/python3 -m greyadm "$@"
LAUNCH
chmod 755 %{buildroot}/usr/bin/greyadm
install -d %{buildroot}/usr/share/applications
cat > %{buildroot}/usr/share/applications/greyadm.desktop <<'DESKTOP'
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
# official GreyADM icons into the hicolor icon theme (symbol, no wordmark)
for s in 16 24 32 48 64 128 256 512; do
  install -Dm 644 assets/icons/${s}x${s}/greyadm.png \
    %{buildroot}/usr/share/icons/hicolor/${s}x${s}/apps/greyadm.png
done
install -Dm 644 assets/icons/scalable/greyadm.svg \
  %{buildroot}/usr/share/icons/hicolor/scalable/apps/greyadm.svg

%post
# Stale-bytecode cleanup on (re)install (carried over from the yaist
# spec): runtime-created, root-owned __pycache__ under /usr/lib/greyadm
# from a previous install can shadow refreshed sources on same-NVR
# reinstalls (RPM mtime normalisation defeats pyc invalidation) — the
# root cause of the stale-title incident. Remove it.
find /usr/lib/greyadm -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true

# Config migration for the naming eras stadmin -> yaist -> greyadm.
# Rules: newest era wins; never overwrite an existing greyadm config;
# when both eras are present greyadm wins and the older data is left
# intact (not deleted); mv preserves ownership/modes; repeatable.
migrate_user_dir() {
  sub="$1"; home="$2"
  [ -d "$home/$sub" ] || return 0
  owner=$(stat -c '%U:%G' "$home")
  if [ -d "$home/$sub/greyadm" ]; then
    return 0
  elif [ -d "$home/$sub/yaist" ]; then
    mv "$home/$sub/yaist" "$home/$sub/greyadm"
  elif [ -d "$home/$sub/stadmin" ]; then
    mv "$home/$sub/stadmin" "$home/$sub/greyadm"
  else
    return 0
  fi
  chown -R "$owner" "$home/$sub/greyadm" || true
}
for home in /root /home/*; do
  [ -d "$home" ] || continue
  migrate_user_dir ".config" "$home"
  migrate_user_dir ".local/state" "$home"
done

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
migrate_sys /etc/security/pwquality.conf.d/99-yaist.conf /etc/security/pwquality.conf.d/99-greyadm.conf
for f in /etc/cron.d/yaist-*; do
  [ -e "$f" ] || continue
  migrate_sys "$f" "/etc/cron.d/greyadm-$(basename "$f" | sed 's/^yaist-//')"
done
# --- conservative legacy sudoers handling -----------------------------
# GreyADM never auto-grants privileges (the RPM never wrote a grant, and
# this scriptlet creates none).  Previous packaging DID rename old era
# drop-ins and DEB eras wrote auto-grants, so legacy files are handled
# conservatively: packaging_generated() matches files whose non-comment
# lines are all one/both of the narrow helper/iotop NOPASSWD rules of
# the greyadm-era OR yaist-era packaging templates (any user in the
# first field), with at least one rule line.  Matched greyadm-era
# drop-ins (99-greyadm and greyadm-*): remove + migration notice.
# Anything else: PRESERVE (admin may have customized it) + notice.
# 99-yaist/99-stadmin/yaist-* have uncertain provenance: DO NOT touch —
# notice only (list paths).
packaging_generated() {
  awk '
    /^[[:space:]]*#/ || /^[[:space:]]*$/ { next }
    {
      n++
      if ($0 ~ /^[^[:space:]]+ ALL=\(root\) NOPASSWD: \/usr\/bin\/python3 \/usr\/lib\/greyadm\/greyadm\/core\/helper\.py \*$/) m++
      else if ($0 ~ /^[^[:space:]]+ ALL=\(root\) NOPASSWD: \/usr\/bin\/python3 \/usr\/lib\/yaist\/yaist\/core\/helper\.py \*$/) m++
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

%files
%license LICENSE
%doc NOTICE LICENSING.md
/usr/lib/greyadm
/usr/bin/greyadm
/usr/share/applications/greyadm.desktop
/usr/share/icons/hicolor/16x16/apps/greyadm.png
/usr/share/icons/hicolor/24x24/apps/greyadm.png
/usr/share/icons/hicolor/32x32/apps/greyadm.png
/usr/share/icons/hicolor/48x48/apps/greyadm.png
/usr/share/icons/hicolor/64x64/apps/greyadm.png
/usr/share/icons/hicolor/128x128/apps/greyadm.png
/usr/share/icons/hicolor/256x256/apps/greyadm.png
/usr/share/icons/hicolor/512x512/apps/greyadm.png
/usr/share/icons/hicolor/scalable/apps/greyadm.svg

%changelog
* Fri Jan 01 2027 Moses Olabhele Esangbedo <moses@esangbedo.com> - 1.0.2-1
- Rendering corrections: ellipsised truncated control-centre labels and
  descriptions, input cursor placed inside fields with stray cursors hidden,
  framed-dialog title truncation, display-width aware truncation for wide
  Unicode characters.
- Compatibility: lazy guarded getlogin() fallback for tty-less sudo rules.

* Wed Dec 30 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 1.0.1-1
- Maintenance release: licence inclusion enforcement across all
  distribution formats, permanent automated licence verification,
  packaging consistency and documentation updates.

* Sun Dec 27 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 1.0-1
- Official release: promotion from the accepted v0.7 security-corrected
  line (eff0ec6). Unified cross-distribution source; six integrated
  product corrections (TW-001/002/003/007/008, UB-004); security model:
  no automatic privilege grants, admin-controlled authorization.
* Sun Dec 27 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.7-1
- Security milestone: no automatic privilege grants in any packaging
  path (DEB postinst/OBS/RPM %post create no sudoers rules; legacy
  auto-grants retired only on exact template match, admin content
  preserved, uncertain-era files untouched with a notice; removal
  never removes admin-managed sudoers files); informative elevation
  errors in execute.py; docs aligned to the admin-controlled
  privilege model.
* Sat Dec 26 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.6-1
- Integrated development candidate: Tumbleweed fixes TW-001 (mdstat
  parsing), TW-002/TW-003 (GRUB command resolution), TW-007 (parted
  extended/logical, sector-exact), TW-008 (exfat label flag) and
  Ubuntu fixes UB-001..UB-004 (module-order canonicalization +
  harness) integrated from worker campaigns; test harness reconciled.
* Sat Dec 26 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.5-1
- Pre-integration development baseline: uncorrected 1.0-bump tree
  re-versioned to 0.5; Ubuntu/Tumbleweed campaign fixes pending
  integration (provenance audit AUD-001/002).
* Sat Dec 26 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 1.0-1
- Version milestone 0.4.5 -> 1.0. No functional changes since 0.4.5;
  packaging metadata and docs updated for the 1.0 release tree.
* Thu Dec 24 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.4.5-1
- Rebrand: YaIST -> GreyADM (Grey Administration Manager); package,
  executable, Python namespace, config/runtime paths and desktop
  entry renamed (yaist -> greyadm). Obsoletes/Provides cover the
  package rename; %post migrates stadmin/yaist-era config to
  greyadm (greyadm wins, older data left intact). No functional
  changes beyond naming and paths.
* Thu Dec 24 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.4.4-1 (rebuild #4)
- Maintainer metadata correction: official Packager tag added
  (Moses Olabhele Esangbedo <moses@esangbedo.com>); matching DEB
  Maintainer correction in packaging/build-deb.sh (removes the
  placeholder local maintainer identity). No functional changes;
  src/ untouched.
* Wed Dec 23 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.4.4-1 (rebuild #3)
- Rebuild including: YaIST branding capitalisation + operational-UI
  inspiration-reference removal; distribution-aware install guidance
  (apt/dnf/zypper); and a %post stale-bytecode cleanup (removes
  root-owned __pycache__ under /usr/lib/yaist on install so same-NVR
  reinstalls cannot serve stale bytecode — root cause of the stale-
  title incident). This ADDS the spec's first scriptlet (%post);
  previously there were none.
- Supersedes rebuild #2 (same NVR, never externally published; present
  in git history); artifacts replaced, checksums updated.
- Fedora work developed and tested on kernel 7.3.10-300.fc45.x86_64.
* Wed Dec 23 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.4.4-1 (rebuild)
- Rebuild of the 0.4.4-1 tree including the TUI rendering/visual-
  regression fixes F45-R01..R06: system-information row normalization
  (R01), keyhints/status_line frame clearance (R02, R06), line-aware
  truncation (R03), adaptive list_view columns (R04), search-input
  activation + search_menu sparse-filter fix (R05).
- Supersedes the earlier same-NVR local build (never externally
  published; present in git history); artifacts replaced, checksums
  updated.
- Fedora work developed and tested on kernel 7.3.10-300.fc45.x86_64.
* Wed Dec 23 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.4.4-1
- Version bump 0.4.3 -> 0.4.4: the spec was stale against the established
  0.4.4 release tree (deb built at d4613e1); this is the first Fedora RPM
  of the 0.4.4 line.
- Fedora 45 compatibility work (F45-D01..D10): dnf/rpm backends for the
  software, timers, services, bootloader and AI dependency/kernel/update
  flows; Fedora grub path detection and backend-aware initramfs/rollback
  handling; rpm-host repo GPG inventory; per-tool mkfs flag mapping for
  vfat/exfat/f2fs; MD-member parent-disk protection scoped to members.
- Source tarball is now produced with git archive (tracked files only):
  excludes .venv, __pycache__, QA artifacts, screenshots and the legacy/
  packaged binaries (deb/rpm/AppImage) the repo carries.
- Fedora work developed and tested on kernel 7.3.10-300.fc45.x86_64.
* Sun Dec 20 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.4.3-1
- Module-level end-to-end PTY test suite (tui_harness, test_modules).
- software: read section from pkg.candidate; guard None candidate.
- Unified YaiST branding across docs and packaging.
* Fri Dec 18 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.4.0-1
- Project naming unification: package yaist, command yaist, config
  ~/.config/yaist (supersedes stadmin; Conflicts/Replaces handled by
  the DEB package; RPM systems: remove the old stadmin package first).
* Fri Dec 18 2026 Moses Olabhele Esangbedo <moses@esangbedo.com> - 0.3.1-1
- Initial RPM packaging (noarch, pure Python).
