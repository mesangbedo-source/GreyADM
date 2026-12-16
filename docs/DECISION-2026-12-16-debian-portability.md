# Architecture decision: Debian portability of the YaST storage stack (2026-12-16)

Prompt: PROMPT-2026-12-16-yast-debian-portability (Phases 1–4).
Scope: no destructive storage operations; containers unprivileged (rootless
podman); no upstream submissions.

## Phase 1–2 evidence (validated 2026-12-16)

Environment: rootless podman, `debian:trixie` (glibc 2.41), GCC 14.2.0,
CMake 3.31.6, GNU autotools. Workspace: `/home/research/tmp/yast-port`.

### Packaging availability

- Debian trixie has **no** packages for `libstorage-ng`, `libyui`,
  `libyui-ncurses` or any `yast2-*` component (`apt-cache search` empty).
  Portability therefore requires building from upstream source.

### libstorage-ng (openSUSE/libstorage-ng @ 4b4fcd51, 2026-12-15)

- Builds from source on Debian trixie with stock deps: autotools,
  libblkid/libmount/libdevmapper/libudev-dev, libxml2, json-c, boost
  (headers + test), doxygen, graphviz, gettext. No SUSE-only libraries.
- Testsuite: **66/67 pass** (`make check`, 44 + 23 tests).
- Findings:
  1. `testsuite/*/Makefile.am` LDADD misses `$(XML_LIBS)`; modern
     `ld --as-needed` rejects the link (`DSO missing from command line`).
     Local workaround applied in the container build only.
  2. `Utils/systemcmd.test:segfault_no_throw` expects retcode `-127`
     (WIFSIGNALED path). This only holds when `/bin/sh` execs the command
     directly — true for bash-as-sh (openSUSE CI), false for Debian's dash
     (forks; shell exits 139). Verified: with `/bin/sh -> bash` the test
     passes; stock Debian fails. Environment-dependent, not a core defect.
  3. ruby/swig bindings fail on trixie (ruby header layout); C++ core
     unaffected. Bindings are optional for our purposes.
  4. Test env requirements: locales `en_GB/de_DE/de_CH/fr_FR/en_US.UTF-8`,
     `strace`, and `LIBSTORAGE_LOCALEDIR` pointing at installed `.mo` files.
- `utils/probe` (read-only devicegraph probe) completes on Debian with
  `--ignore-probe-errors`; optional tools (multipath, dmraid) and
  permission-restricted dm ioctls in a rootless container degrade
  gracefully.

### libyui + libyui-ncurses (libyui monorepo @ master, 2026-12-16)

- Both build cleanly with CMake on Debian trixie (ncursesw5, boost).
- ctest passes for both components.
- Functional validation: a libyui-ncurses dialog rendering real
  `/proc/partitions` data ran under a pty (`script`) and painted title,
  data rows and OK button (`/home/research/tmp/yast-port/verify-ui.cc`).
- Packaging note: engine library installs into the plugin dir
  `$(libdir)/yui/`; consumers need that path on the linker/runtime search
  path (pkg-config carries `-L${plugindir}`).

## Phase 3 decision

**Primary path stays native stadmin (Python probes + Python curses TUI).**

Rationale:

1. The YaST stack has no Debian packaging; adopting it means we would own
   and maintain Debian packaging for libstorage-ng, libyui, libyui-ncurses
   (and eventually the rest of yast2) — heavy, permanent maintenance for a
   read-only inventory use case that stadmin already covers on the host.
2. stadmin's probe layer already works natively on this host (8 probes,
   13 tests green) and its snapshot contract keeps the UI independent.
3. The validated libstorage-ng/libyui path is retained as a **reference
   design**: its `Actiongraph`/`CompoundAction` model and `SystemCmd`
   conventions are the blueprint for the future privileged executor module
   (M8/M9), should deep storage mutation ever be in scope.

## Phase 4 deliverable

`stadmin.ui.ncurses` (M10): read-only ncurses viewer over the snapshot;
`python3 -m stadmin tui`. Pure layout logic unit-tested; pty smoke test
included. 13/13 tests pass on the host.

## Known limitations

- Validation was on Debian trixie only; other releases (bookworm,
  unstable) not tested.
- Container tests ran unprivileged; libstorage-ng probing of real host
  devices from a container was intentionally not attempted (constraint:
  no privileged containers on host disks).
