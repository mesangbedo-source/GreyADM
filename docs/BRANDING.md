# GreyADM Branding Guidelines

## Official identity

The official GreyADM symbol is **Grey Prompt** (`G>`).

The letter G represents the Grey family of software projects and the project's intellectual connection to Grey Systems Theory. The right-facing chevron represents the command prompt and GreyADM's origins in Linux terminal administration.

The symbol combines a dark slate geometric G with symmetrical upper and lower crossbars and a turquoise chevron with equal-length arms.

## Official tagline

**Administration with less CLI.**

## Official colours

| Role | HEX | RGB |
|---|---|---|
| GreyADM slate | `#35464D` | 53, 70, 77 |
| Prompt turquoise | `#00ABA2` | 0, 171, 162 |
| Reverse turquoise | `#33DACE` | 51, 218, 206 |

## Logo variants

| Variant | Intended use |
|---|---|
| Primary | Light backgrounds |
| Reverse | Dark backgrounds |
| Black | Monochrome reproduction |

## Visual consistency

Use the official artwork supplied with the project when representing GreyADM.

Preserve the original proportions, alignment, crossbar symmetry and chevron geometry.

Use the symbol independently for application icons and the complete signature for documentation and other suitable branding surfaces.

The minimal terminal representation is `G>`.

## Application icon usage

- Application icons use the **symbol without the wordmark**.
- Desktop icons follow the Linux hicolor icon-theme convention:
  `/usr/share/icons/hicolor/<size>/apps/greyadm.png` for 16, 24, 32, 48,
  64, 128, 256 and 512 px, and
  `/usr/share/icons/hicolor/scalable/apps/greyadm.svg` for the scalable
  variant. Desktop entries reference the icon by name (`Icon=greyadm`).
- Branding surfaces that carry the name (documentation headers, splash
  material, merchandise) use the **signature**.

GreyADM is a terminal application: it must not gain a graphical interface
or graphical dependencies in order to display a logo.

## Terminal identity

The approved textual identity for terminal use is:

```
G>  GreyADM
```

with the minimal form `G>` available for narrow or monochrome contexts.
GreyADM's control centre already presents the name and the tagline in its
title bar; the terminal identity adds no mandatory splash, animation or
decorative output, and must not interfere with keyboard shortcuts, layout,
small terminals, SSH sessions, the character-only Linux console or
automation.

## Location of the master artwork

The canonical artwork shipped with this repository is:

- `assets/branding/` — the six SVG masters: `GreyADM-Symbol-Primary.svg`,
  `GreyADM-Symbol-Reverse.svg`, `GreyADM-Symbol-Black.svg`,
  `GreyADM-Signature-Primary.svg`, `GreyADM-Signature-Reverse.svg` and
  `GreyADM-Signature-Black.svg`.
- `assets/icons/` — the application icon set in hicolor layout
  (`16x16` … `512x512` PNG plus `scalable/`).

Both are byte-for-byte copies of the approved masters, verified by
SHA-256. The complete Grey family brand archive (including corporate
marks, mascot artwork and manufacturing patterns) is maintained separately
by the author and is deliberately **not** distributed as part of this
software repository.

## Attribution

GreyADM artwork and software: Copyright © 2026 Moses Olabhele Esangbedo.
See [LICENSE](../LICENSE), [NOTICE](../NOTICE) and
[LICENSING.md](../LICENSING.md).
