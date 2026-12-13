# Touchscreen double-tap launch on the Xfce desktop

**Current result:** The user confirmed that double-tapping the ordinary Torque
desktop icon opens the app after the compatibility change. The working desktop
process was adopted without another restart, and a per-user login entry is now
installed. Actual reboot/login persistence still needs verification.

## Diagnosis and session test

Installed versions are xfdesktop 4.20.1 and GTK 3.24.49. The desktop initially
allowed 5 pixels between clicks and 400 ms. Increasing these to 24 pixels/500 ms
was applied and verified through both xfconf and live GTK settings, but the user
reported that double-tapping still only highlighted the icon. The change alone
was insufficient; the desktop drag threshold was not changed.

Source inspection showed that GTK's native-touch fallback emits ordinary button
press/release signals directly, while xfdesktop's double-click activation path
expects `GDK_2BUTTON_PRESS`. This supports a GTK/Xfce event-path mismatch rather
than a need to invent double-click events in the kernel. No full GTK event trace
was captured; the source review and successful session experiment are the evidence.

GTK's supported `GDK_CORE_DEVICE_EVENTS=1` switch selects its X11 core-pointer
backend. A standalone GTK query verified the default XI2 and requested core
device-manager types. The ordinary user's desktop was cleanly quit via its CLI
and relaunched with that switch. No forced kill, display-server restart, root
command, input-injection daemon or touch-driver change was used. Wallpaper/icons
briefly refreshed; open applications remained running. The user then confirmed
that physical double-tap launch worked.

## Persistence

Installed user-owned files:

- `~/.local/lib/torque-desktop-touch/desktop_compat.py`
- `~/.config/autostart/torque-desktop-touch.desktop`

The XFCE-only login entry runs the helper once. It cleanly restarts xfdesktop
with core events when required. A runtime marker uses both PID and process start
time, so repeated starts do not restart the already-confirmed session and PID
reuse is not accepted. If the compatibility launch exits, the helper attempts
the normal desktop instead. It never force-kills an unresponsive desktop.
It leaves kernel/module/systemd/MCU configuration alone.

The 24-pixel/500-ms click preferences remain in the user's Xfce settings. The
saved original values are 5 pixels/400 ms. `evidence/double-tap-preferences.json`
records the before/after values. `evidence/desktop-core-trial.json` records the
session experiment, and `evidence/persistence.json` pins the installed helper
and autostart hashes plus the user-confirmed result. Idempotent startup was
tested on the confirmed process without restarting it.

Read-only helper status:

```bash
python3 -B -I ~/.local/lib/torque-desktop-touch/desktop_compat.py
```

The mode is scoped to xfdesktop's launch, not exported in `.profile` or applied
to the kernel. Existing applications were not restarted. GTK3 child applications
spawned by xfdesktop can inherit the compatibility environment variable; SDL/
pygame input is independent of that GTK variable. If a future GTK app needs
native multi-touch gestures, clear the variable in that app's launch environment.
Native gestures within the desktop icon process itself are replaced by its
mouse-compatible event path. Broader multi-touch/app acceptance remains separate.

## Undo

Without sudo:

```bash
python3 -B -I ~/.local/lib/torque-desktop-touch/desktop_compat.py --rollback
```

This removes the matching login entry and returns a still-owned compatibility
desktop to the default backend. A modified autostart entry is left for review.
It preserves click-tolerance preferences and the always-on touch driver. To
restore the original click preferences too:

```bash
xfconf-query -c xsettings -p /Net/DoubleClickDistance -s 5
xfconf-query -c xsettings -p /Net/DoubleClickTime -s 400
```

The repository suite passed **568 tests, 15 skipped**, including PID-reuse,
non-forced shutdown, default-environment cleanup and failed-launch fallback
checks. These software checks do not establish reboot persistence. No reboot
was performed during this fix.

Primary sources:

- [GTK 3.24.49 touch fallback](https://github.com/GNOME/gtk/blob/3.24.49/gtk/gtkwidget.c)
- [GTK 3.24.49 X11 backend selection](https://github.com/GNOME/gtk/blob/3.24.49/gdk/x11/gdkdevicemanager-x11.c)
- [xfdesktop 4.20.1 icon activation](https://sources.debian.org/src/xfdesktop4/4.20.1-1/src/xfdesktop-icon-view.c/)
