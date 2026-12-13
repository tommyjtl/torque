# Papirus desktop icon theme

**Date:** 2026-10-31, America/Los_Angeles; board timestamps are November 1 UTC.

**Status:** Papirus-Dark installed and active on the validation UNO Q.

The user selected the official
[Papirus icon theme](https://github.com/PapirusDevelopmentTeam/papirus-icon-theme)
to complement the dark wallpaper and custom purple Torque shortcuts. The previous
Xfce icon theme was **Tango**.

## Installation

Downloaded the official repository archive pinned to commit
`bf539287ef5dc18529424a02cccee76175920a6f`. Archive SHA-256:

```text
a259a7264dc039ffc5b6164677c8a6ec7ca0bb9160428ac81f201fa791a0292f
```

Installed **Papirus** and **Papirus-Dark** under
`/home/arduino/.local/share/icons/`, retaining their relative icon links and
upstream AUTHORS/LICENSE files. The archive was treated as data; upstream
installation scripts were not executed. GTK icon caches were built, then Xfce's
`xsettings` channel property `/Net/IconThemeName` was set to `Papirus-Dark` and the
desktop was refreshed.

This was a normal-user theme installation on the `/home/arduino` filesystem.
No sudo, OS packages, service changes, runtime update, MCU action or reboot was
needed. The installation receipt is retained on the board at
`/home/arduino/.local/share/torque/papirus-theme-install.json`; it records the
source revision, archive hash, installed variants, destination and previous theme.

## Verification

- Xfconf readback reports `Papirus-Dark`.
- A live GTK 3 settings query also reports `Papirus-Dark`.
- GTK resolves `folder`, `utilities-terminal` and `system-file-manager` to SVGs
  inside the installed Papirus-Dark theme.
- Both desktop launchers still reference the custom transparent purple icon at
  `/home/arduino/.local/share/icons/torque-ribbon-purple.png`.
- A desktop software capture showed the changed dock/panel icons, dark wallpaper
  and both custom Torque icons. This is software evidence, not optical inspection
  of the physical panel.

The custom icon and wallpaper source assets remain in [assets/branding](../../assets/branding/).
No folder-color customization was applied.

To restore the previous theme, run this in the board's desktop terminal:

```bash
xfconf-query -c xsettings -p /Net/IconThemeName -s Tango
```

The Papirus files can remain installed when switching themes; reverting the
selection does not require deleting user data or changing system configuration.
