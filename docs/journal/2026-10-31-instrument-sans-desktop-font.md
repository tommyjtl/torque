# Instrument Sans desktop font

**Date:** 2026-10-31, America/Los_Angeles; installation timestamps are November 1 UTC.

The user requested Instrument Sans as the UNO Q's system-wide interface font.
The regular and italic variable fonts were downloaded from the official
`google/fonts` repository, pinned to commit
`0b58fb370093f9a9f4ff785d94405710b79de67c`. The SIL Open Font License was retained
with the installed files.

## Installation and settings

- System font directory:
  `/usr/local/share/fonts/truetype/instrument-sans/`.
- Default sans aliases: `/etc/fonts/conf.d/99-instrument-sans.conf` prefers
  Instrument Sans for `sans-serif`, `Sans` and `system-ui`.
- Live/persisted Xfce GTK font: `Instrument Sans 10`.
- Live/persisted window-title font: `Instrument Sans Bold 9`.

The existing font sizes and DPI 96 were preserved. `Monospace 10` remains the
desktop monospace setting, resolving to DejaVu Sans Mono; terminal/code layout
was not changed. Existing fonts remain available for explicit selection and
glyph fallback. No desktop/display service restart was required.

Original effective settings are backed up at
`~/.local/state/torque/font-backups/20261101T052609Z/desktop-fonts.json`.
The source manifest and bounded installation helper are under
`~/.cache/torque/instrument-sans-fonts/`. The global font/config paths did not
exist before this installation; vendor files were not overwritten. Privileged
installation used the user's previously supplied sudo authorization, without
writing credentials or changing sudo policy.

## Verification

Font hashes were checked before and after transfer/installation:

| File | SHA-256 |
| --- | --- |
| `InstrumentSans[wdth,wght].ttf` | `b24f1812584816958afcf22e22d08e44318c5e51651e25d2438efdde389b33b1` |
| `InstrumentSans-Italic[wdth,wght].ttf` | `a74203cc5066a3b2f8de1a7b0887ef897773c2319dc86c911f8e85350cde0d07` |

`fc-scan` recognized regular, medium, semibold and bold instances, plus their
italic counterparts. A temporary Fontconfig preflight verified the desired
generic-family selection while retaining monospace matching. After global
installation and cache refresh, `fc-match` selected Instrument Sans for all
three configured sans families, with bold and italic matching correctly.

Desktop properties were changed through the existing session's `xfconf-query`
interface, then verified in the saved XML. A fresh GTK probe attached to the
active display reported `Instrument Sans 10`. Torque, the DSI display service
and LAN VNC remained active.

Sources: [official font files](https://github.com/google/fonts/tree/0b58fb370093f9a9f4ff785d94405710b79de67c/ofl/instrumentsans),
[Fontconfig configuration reference](https://www.freedesktop.org/software/fontconfig/fontconfig-user.html).
