# GreyADM on the openSUSE Build Service (OBS)

GreyADM is published on the openSUSE Build Service so you can install and
update it with your distribution's native package manager.

- OBS project: <https://build.opensuse.org/project/show/home:woximoxi>
- OBS package: <https://build.opensuse.org/package/show/home:woximoxi/greyadm>
- Download picker: <https://software.opensuse.org/download.html?project=home%3Awoximoxi&package=greyadm>
- Maintainer: Moses Olabhele Esangbedo <moses@esangbedo.com> (OBS account: `woximoxi`)
- Upstream: <https://github.com/mesangbedo-source/GreyADM>

## GitHub release artifacts vs OBS packages

Two distribution channels exist and they serve different purposes:

- **GitHub release assets** (tag `v0.4.5`): one-off artifacts for every
  format — `.deb`, Fedora `.rpm`, openSUSE `.rpm`, AppImage — plus
  `SHA256SUMS`. These are static release snapshots.
- **OBS-built packages** (`home:woximoxi`): distribution repositories that
  your package manager tracks. New approved GreyADM releases are rebuilt
  and published here, so `zypper`/`dnf`/`apt` deliver updates automatically.

The OBS packages are built from the same approved source (tag `v0.4.5`,
commit `98f14b9e401981f73bb4f8028137ab2227bd1137`). OBS appends its own
release string to the version (e.g. `0.4.5-lp161.4.1` on Leap 16.1,
`0.4.5-4.1` on Tumbleweed/Fedora 45); the upstream version (`0.4.5`) is
identical in both channels.

## Verification levels (read this before claiming compatibility)

Commissioning distinguishes four levels, and not every target has every
level:

1. **Build verified** — the package builds successfully on OBS.
2. **Published** — the built package is downloadable from the public
   OBS repository.
3. **Install verified** — the native package-manager install/uninstall
   cycle was exercised on a matching test system.
4. **Functional validation** — application-level QA. Full functional QA
   (module/TUI/storage E2E suites) was run on the approved release
   artifacts, not on the OBS channel; the OBS packages were smoke-tested
   (`greyadm modules`) where install verification was performed.

## Supported and validated distributions (OBS channel)

| Distribution | Version | Architecture | Package | Level reached |
|---|---|---|---|---|
| openSUSE Leap | 16.1 | x86_64 | `greyadm-0.4.5-lp161.4.1.noarch.rpm` | build + published + install verified (zypper, 2026-12-25) + smoke |
| openSUSE Tumbleweed | rolling | x86_64 | `greyadm-0.4.5-4.1.noarch.rpm` | build + published + payload/header verified (no test VM at commissioning) |
| Fedora | 45 | x86_64 | `greyadm-0.4.5-4.1.noarch.rpm` | build + published + install verified (dnf5, SELinux enforcing, 2026-12-25) + smoke |
| Debian | 13 | amd64 | `greyadm_0.4.5_all.deb` | build + published + install verified (apt, 2026-12-25) + smoke |
| Ubuntu | 24.04 LTS | amd64 | `greyadm_0.4.5_all.deb` | build + published + payload/control verified (no test VM at commissioning) |

Linux Mint is not a separate OBS publication target; it is served through
the Ubuntu/Debian-based `.deb` package. The absence of a dedicated Mint OBS
repository does not mean Mint is untested — Linux Mint 27 is a validated
GreyADM environment (see the README compatibility matrix).

## Installation

All repositories are signed by the openSUSE Build Service project key
(RSA 4096, key ID `A905BD39B02E379D`, fingerprint
`2046736FBC1B118914D4F5A6A905BD39B02E379D`).

### openSUSE Leap 16.1 (zypper)

```sh
sudo curl -fsSL -o /etc/zypp/repos.d/greyadm-obs.repo \
  https://download.opensuse.org/repositories/home:/woximoxi/16.1/home:woximoxi.repo
sudo zypper --gpg-auto-import-keys refresh home_woximoxi
sudo zypper install greyadm
```

(The repository alias inside the file is `home_woximoxi`.)

### openSUSE Tumbleweed (zypper)

```sh
sudo curl -fsSL -o /etc/zypp/repos.d/greyadm-obs.repo \
  https://download.opensuse.org/repositories/home:/woximoxi/openSUSE_Tumbleweed/home:woximoxi.repo
sudo zypper --gpg-auto-import-keys refresh home_woximoxi
sudo zypper install greyadm
```

### Fedora 45 (dnf)

```sh
sudo curl -fsSL -o /etc/yum.repos.d/greyadm-obs.repo \
  https://download.opensuse.org/repositories/home:/woximoxi/Fedora_45/home:woximoxi.repo
sudo dnf install greyadm
```

### Debian 13 (apt)

The DEB repositories do not publish a separate key file; the project key is
the same one the RPM repositories publish. Install it as:

```sh
curl -fsSL https://download.opensuse.org/repositories/home:/woximoxi/16.1/repodata/repomd.xml.key \
  | sudo gpg --dearmor -o /usr/share/keyrings/greyadm-obs.gpg
echo "deb [signed-by=/usr/share/keyrings/greyadm-obs.gpg] \
https://download.opensuse.org/repositories/home:/woximoxi/Debian_13/ /" \
  | sudo tee /etc/apt/sources.list.d/greyadm-obs.list
sudo apt update
sudo apt install greyadm
```

### Ubuntu 24.04 (apt)

Identical to Debian 13, with the repository path
`https://download.opensuse.org/repositories/home:/woximoxi/xUbuntu_24.04/`
and the same keyring step. (Build-verified; install path not exercised in
commissioning — see Limitations.)

### Launch

```sh
sudo greyadm        # NCurses control centre (administration tasks need root)
greyadm modules     # list modules (read-only smoke check)
```

## Updates

The repositories are ordinary package-manager repos; updates arrive with
your normal refresh flow:

- openSUSE: `sudo zypper refresh && sudo zypper update greyadm`
- Fedora: `sudo dnf upgrade greyadm`
- Debian/Ubuntu: `sudo apt update && sudo apt install --only-upgrade greyadm`

New OBS builds appear automatically once published; no manual repo changes
are needed.

## Uninstallation

- openSUSE: `sudo zypper remove greyadm`
- Fedora: `sudo dnf remove greyadm`
- Debian/Ubuntu: `sudo apt remove greyadm && sudo apt autoremove`

User configuration lives in `~/.config/greyadm/` and is preserved across
upgrades; removal leaves it in place. GreyADM never auto-grants
privileges: no sudoers rule is auto-installed, and removal never removes
admin-managed sudoers rules.

## Limitations

- Tumbleweed and Ubuntu 24.04 targets are build-verified only in this
  commissioning (no test VMs were available for install testing).
- Linux Mint: served through the Ubuntu/Debian-based `.deb` package only; no
  dedicated OBS repository. Linux Mint itself is a tested environment.
- Full functional QA applies to the approved release artifacts; the OBS
  channel received install-verification smoke tests only (same source).
- Release strings differ between channels (OBS release naming vs GitHub
  artifact naming); upstream version is identical.
- Inside GreyADM, the software-module backends are apt/dnf; zypper is
  guidance-only (documented upstream product limitation).
- OpenZFS is not functionally tested upstream (module degrades gracefully).
- The project ships `LICENSE`, `NOTICE` and `LICENSING.md` (Apache-2.0);
  the package license field is `Apache-2.0`.
- The OBS build's `rpmlint.log` is not retrievable through the public API;
  it is visible to project maintainers in the OBS web UI.

## Regenerating the OBS source package

`packaging/obs-package.sh <version>` deterministically regenerates the OBS
sources for a release (run from a checkout at the approved tag):

- `greyadm-<version>.tar.gz` — RPM source tarball (build-rpm.sh staging
  convention: tracked `src/` tree + `packaging/rpm/greyadm.spec`).
- `greyadm_<version>.tar.gz` + `greyadm_<version>.dsc` — DEB native source
  (3.0 native format; the tarball name has **no** `.orig` suffix —
  `dpkg-source` rejects `.orig` names for native packages) built from
  `packaging/debian/`.
- `SHA256SUMS.obs` — provenance checksums.

Bump `packaging/debian/changelog` (and `Version:`-relevant metadata) to the
new version before running the script; it refuses to build on mismatch.

Commit the generated files to `home:woximoxi/greyadm` (osc, as `woximoxi`).

## Publishing a new release through OBS (maintenance procedure)

1. Identify the approved GitHub release tag and its source commit
   (`https://api.github.com/repos/mesangbedo-source/GreyADM/releases/tags/<tag>`).
2. Verify the source commit against the release metadata.
3. Run `bash packaging/obs-package.sh <version>` from the tag checkout.
4. Commit the generated sources to `home:woximoxi/greyadm` (osc, as
   `woximoxi`), recording the tarball checksums in the commit message.
5. Monitor all five build targets: `osc -A https://api.opensuse.org
   results home:woximoxi`; fetch logs for failures
   (`osc buildlog home:woximoxi greyadm <repo>/x86_64`).
6. Independently validate: download published artifacts, verify checksums
   against repo metadata (RPM: `repodata/`; DEB: `Packages.gz`), run
   install/uninstall smoke tests per distribution.
7. Verify publication and update this document if the target matrix or
   instructions change.

Optional future automation (requires explicit owner approval; nothing is
configured today): OBS workflow tokens for scripted API access, an OBS
GitHub source service pinned to release tags, or webhook-driven rebuilds.
Automatic publication of arbitrary commits is deliberately NOT configured.
