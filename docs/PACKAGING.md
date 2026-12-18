# Packaging & build instructions (0.3.0)

Three distributable formats are produced from this repository. The
application is pure Python (standard library only); the executable name
and module path (`yast` / `python3 -m stadmin`) are identical in all
packages and match the existing project configuration.

Artifacts (repo root): `stadmin-0.3.1-x86_64.AppImage`,
`stadmin_0.3.1_all.deb`, `stadmin-0.3.1-1.fc45.noarch.rpm` (+ `.src.rpm`),
`SHA256SUMS`.

## DEB (existing infrastructure)

```sh
SUDO_USER=<user> bash packaging/build-deb.sh 0.3.1   # -> stadmin_0.3.1_all.deb
sudo dpkg -i stadmin_0.3.1_all.deb
```

- `arch: all` (pure Python); depends: python3, util-linux, lvm2,
  cryptsetup, btrfs-progs, openssh-client (as declared in the control).
- postinst installs the narrow sudoers rule (helper + iotop, with
  arguments allowed); prerm removes it. User configuration lives in
  `~/.config/stadmin/` and survives upgrades (dpkg never touches it).
- Isolated verification: `podman run --rm -v $PWD:/src:Z
  mirror.gcr.io/library/debian:trixie bash -c "dpkg -i /src/stadmin_0.3.1_all.deb && yast modules | head -2 && dpkg -r stadmin"`
  (docker.io is unreachable from this network; the GCR mirror is used).
  Ubuntu 24.04 (Linux Mint 22.x base) verified the same way.
- The package does not ship or overwrite any SUSE YaST component; on
  SUSE-like systems the `yast` name would collide — not a supported
  target (Debian/Mint/Fedora only).

## RPM (Fedora 45 via rootless Podman)

```sh
mkdir -p /tmp/stage/stadmin-0.3.0
cp -a src /tmp/stage/stadmin-0.3.0/
cp packaging/rpm/stadmin.spec /tmp/stage/stadmin-0.3.0/
tar czf /tmp/stadmin-0.3.0.tar.gz -C /tmp/stage stadmin-0.3.0
mkdir -p build/rpm
podman run --rm -v /tmp/stadmin-0.3.0.tar.gz:/tmp/st.tar.gz:Z \
    -v $PWD/build/rpm:/out:Z registry.fedoraproject.org/fedora:45 \
    bash -c "dnf install -y rpm-build tar && \
      rpmbuild -tb /tmp/st.tar.gz --define '_topdir /tmp/rb' && \
      cp /tmp/rb/RPMS/noarch/*.rpm /tmp/rb/SRPMS/*.rpm /out/"
```

- `BuildArch: noarch` — the app is pure Python; no compiled components.
  (The task example showed `x86_64`; the actual architecture of a
  pure-Python RPM is noarch.)
- `License: LicenseRef-Project-License-Undeclared` — the repository has
  no LICENSE file; no license is claimed on the project's behalf.
  Adding a LICENSE is recommended before wider distribution.
- No sudoers rule in the RPM (Fedora users run `sudo yast`).
- Fedora build dependencies are installed only inside the container;
  nothing is installed on the host.

## AppImage

Manual, reproducible toolchain (GitHub release assets are slow from this
network; mirrors used):

1. Runtime: `cpython-3.12.16+20261215-x86_64-unknown-linux-gnu-install_only.tar.gz`
   (python-build-standalone, via mirror.nju.edu.cn; pruned of
   include/share/test/idlelib/tkinter/ensurepip/pip).
2. Tooling: `appimagetool-x86_64.AppImage` (via gh-proxy.com mirror).
3. AppDir:
   - `usr/lib/stadmin/stadmin/` — the application (no __pycache__).
   - `usr/lib/python-rt/` — bundled CPython runtime (relocatable).
   - `AppRun` — sets PYTHONPATH to the bundled modules and execs the
     bundled `python3 -m stadmin`.
   - `stadmin.desktop` + `stadmin.png` icon.
4. `ARCH=x86_64 appimagetool appdir stadmin-0.3.1-x86_64.AppImage`

Notes:
- System administration utilities (lscpu, virsh, docker, podman, sudo,
  monitors) are NOT bundled — the host's native tools are used, per
  requirement.
- Configuration and saved SSH/host/AI profiles live in
  `~/.config/stadmin/` (outside the read-only image).
- Privilege elevation uses the host `sudo` with the narrow sudoers rule
  (installed by the DEB package; on other systems run with sudo).
- Works without FUSE via `./stadmin-0.3.1-x86_64.AppImage
  --appimage-extract` then running `squashfs-root/AppRun`.

## Network/build environment notes (this workspace)

- docker.io registry DNS is poisoned (resolves to unreachable IPs);
  use `mirror.gcr.io/library/...` for Debian/Ubuntu images.
- `registry.fedoraproject.org` works directly (fedora:45 pulled fine).
- GitHub release assets: use mirror.nju.edu.cn (fast) or gh-proxy.com;
  api.github.com and git clones are fast directly.