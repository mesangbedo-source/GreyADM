# Packaging & build instructions (1.0)

Three distributable formats are produced from this repository. The
application is pure Python (standard library only); the executable name
and module path (`greyadm` / `python3 -m greyadm`) are identical in all
packages.

Artifacts (current release, distro-named release tree):
`greyadm-1.0.tar.xz`, `greyadm-1.0-debian13.deb`,
`greyadm-1.0-ubuntu27.04.deb`, `greyadm-1.0-fedora45.rpm`,
`greyadm-1.0-leap16.1.rpm`,
`greyadm-1.0-tumbleweed-snapshot20261224.rpm`,
`GreyADM-1.0-x86_64.AppImage`, `SHA256SUMS`. The build scripts below
still emit their conventional names (`greyadm_1.0_all.deb`,
`greyadm-1.0-1*.rpm`, ...); artifacts are renamed to the release
names when the release tree is assembled.

## DEB

```sh
SUDO_USER=<user> bash packaging/build-deb.sh 1.0   # -> greyadm_1.0_all.deb
sudo dpkg -i greyadm_1.0_all.deb
```

- `arch: all` (pure Python); depends: python3, util-linux, lvm2
  (Recommends), cryptsetup, btrfs-progs, openssh-client (as declared in
  the control).
- Rename transition: `Conflicts/Replaces/Breaks: yaist (<< 1.0)`
  (the pre-rename package is replaced on upgrade; stadmin-era
  relationships retained). postinst migrates `~/.config/yaist` ->
  `~/.config/greyadm` (greyadm wins when both exist; older data left
  intact). GreyADM never auto-grants privileges: the postinst creates
  no sudoers rule and prerm removes none; old packaging-era auto-grant
  drop-ins are retired only when they provably match the retired
  template (admin-customized content is preserved, with a notice). User
  configuration lives in `~/.config/greyadm/` and survives upgrades
  (dpkg never touches it).
- Isolated verification: `podman run --rm -v $PWD:/src:Z
  mirror.gcr.io/library/debian:trixie bash -c "dpkg -i /src/greyadm_1.0_all.deb && greyadm modules | head -2 && dpkg -r greyadm"`
  (docker.io is unreachable from this network; the GCR mirror is used).
- The package does not ship or overwrite any SUSE YaST component; the
  rename away from `yast`-prefixed names also removes any namespace
  collision concern with openSUSE YaST.

## RPM (Fedora 45 via rootless Podman; openSUSE builds the same spec natively)

```sh
bash packaging/build-rpm.sh 1.0   # -> build/rpm/greyadm-1.0-1*.rpm (+ .src.rpm)
```

- Source tree is staged with `git archive HEAD src/` (tracked files only —
  no venv, `__pycache__`, QA artifacts, screenshots, `legacy/` or packaged
  binaries), with `packaging/rpm/greyadm.spec` added at the tarball top
  level.
- Where direct egress is blocked, the script routes the image pull and
  the in-container `dnf` through a SOCKS5 proxy you supply
  (`GREYADM_RPM_PROXY`; `YAIST_RPM_PROXY` still honoured as a fallback;
  empty disables). Verified working:
  `HTTPS_PROXY=socks5h://... podman pull registry.fedoraproject.org/fedora:45`
  and `dnf --setopt=proxy=socks5h://... install rpm-build tar` inside the
  container (plain `socks5://`/`socks5h://` env vars are honoured by
  podman/containers-image directly — no containers.conf change needed).
- `BuildArch: noarch` — the app is pure Python; no compiled components.
- `License: Apache-2.0` — the repository ships `LICENSE`, `NOTICE` and
  `LICENSING.md` at the root; RPM packages embed the license via
  `%license LICENSE` and ship the attribution documents via `%doc`.
- Rename transition: `Obsoletes: yaist < 1.0` + `Provides:
  yaist = 1.0`; `%post` carries the stale-bytecode cleanup and the
  stadmin -> yaist -> greyadm config migration (per home directory;
  greyadm wins, older data left intact).
- `Release: 1%{?dist}` — on openSUSE the macro is empty, yielding
  `greyadm-1.0-1.noarch.rpm` (no dist suffix); the same spec builds
  natively there. Release-tree names are distro-tagged
  (`greyadm-1.0-leap16.1.rpm`,
  `greyadm-1.0-tumbleweed-snapshot20261224.rpm`).
- Fedora build dependencies are installed only inside the container;
  nothing is installed on the host.

## AppImage

```sh
bash packaging/build-appimage.sh 1.0   # -> build/appimage/GreyADM-1.0-x86_64.AppImage
```

- AppDir layout: `usr/lib/greyadm/greyadm/` — the application (no
  `__pycache__`); `usr/bin/greyadm` launcher and `AppRun` set
  PYTHONPATH and exec `python3 -m greyadm` with the host Python
  (requires python3 + curses on the host); `greyadm.desktop`
  (Name=GreyADM) + `greyadm.png` icon; APPID `org.greyadm.GreyADM`.
- `appimagetool` is fetched automatically if absent (cached under
  `build/appimage/tools/`).
- System administration utilities (lscpu, virsh, docker, podman, sudo,
  monitors) are NOT bundled — the host's native tools are used, per
  requirement.
- Configuration and saved SSH/host/AI profiles live in
  `~/.config/greyadm/` (outside the read-only image).
- Privilege elevation uses the host `sudo` (non-interactive). GreyADM
  never auto-grants privileges: non-root privileged ops need an
  admin-authorized sudoers rule (opt in via the helper's `--install-sudo`)
  or root invocation.
- Works without FUSE via `./GreyADM-1.0-x86_64.AppImage
  --appimage-extract` then running `squashfs-root/AppRun`.

## Verification results (0.3.1 — historical record, pre-rebrand names)

- **RPM (fedora:45, rootless podman):** `dnf install` resolves the
  `python3` dependency, `yast modules` lists modules, `dnf remove` clean.
  Unsigned artifact: local install accepts with a warning (no signing key
  configured).
- **AppImage:** `--appimage-extract` works (no FUSE needed for
  extraction); `AppRun modules` runs with the bundled CPython 3.12
  runtime; interactive tmux launch shows the blue ncurses control centre;
  bundled runtime imports curses + all modules incl. `mok`.
- **DEB (host, Linux Mint):** installed as `yaist_0.3.1_all.deb`;
  `/usr/bin/yast|yast2|yaist` owned only by `yaist` (openSUSE YaST
  ships `/sbin/YaST2` + `/sbin/yast2` — no path collision; the package
  declares no Conflicts/Replaces and touches no SUSE paths).
- **DEB (isolated Debian, quay.io/toolbx-images/debian-toolbox):**
  `dpkg -i yaist_0.3.1_all.deb` → RC=0, state `ii` after declaring
  deps are pre-installed (incl. `python3-apt | python3-aptdaemon`);
  `yast modules` lists 20 modules; `dpkg -r` clean; prerm removes
  `/etc/sudoers.d/99-yaist`. User config preserved: `~/.config/yaist/
  hosts.json` written before a reinstall survived it untouched.
- **Linux Mint:** the development host is Linux Mint 22.3 with 0.3.1
  installed and fully functional (all module e2e tests run natively);
  Ubuntu-24.04 container smoke test optional (docker.io DNS-poisoned;
  mirror.gcr.io slow — not blocking).

## Network/build environment notes (this workspace)

- docker.io registry DNS is poisoned (resolves to unreachable IPs);
  use `mirror.gcr.io/library/...` for Debian/Ubuntu images.
- `registry.fedoraproject.org` works directly (fedora:45 pulled fine).
- GitHub release assets: use mirror.nju.edu.cn (fast) or gh-proxy.com;
  api.github.com and git clones are fast directly.
