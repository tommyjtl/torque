# Display startup and direct LAN VNC

The physical login screen returns automatically on reboot. The user requested
direct password-protected LAN VNC. The obsolete SSH tunnel helper and active
tunnel configuration have been removed; historical evidence and rollback
backups are retained.

## Choose the desktop startup orientation

On the UNO Q desktop, double-tap **Screen Orientation** to see the angle on
screen and the angle saved for startup. Select an angle and tap **Apply & Save**
to rotate the screen and touchscreen now and keep that angle at the next XFCE
login. Closing the window discards an unsaved selection.

At the shell, run `screen-orientation` to see the saved angle or pass an angle
to choose how the desktop appears at the next XFCE login, including after reboot.
The early boot image and LightDM sign-in screen use their own settings.

| Command | Desktop orientation |
| --- | --- |
| `screen-orientation 0` | Native portrait, 480 × 640 |
| `screen-orientation 90` | Landscape left, 640 × 480 (original setting) |
| `screen-orientation 180` | Upside-down portrait, 480 × 640 |
| `screen-orientation 270` | Landscape right, 640 × 480 |

From the Mac, for example, use
`ssh arduino@tommy-uno-q.local '~/.local/bin/screen-orientation 270'`.
Angles count counterclockwise from native portrait. Saving writes the angle to
`~/.config/torque-screen-orientation` (under `$XDG_CONFIG_HOME` if set) and
flushes it to disk before reporting success. On desktop login the helper waits
for XFCE, restores the saved angle to its Default profile and the DSI-1 output,
then aligns the touchscreen. Before the first save it uses the existing XFCE
profile. In a desktop terminal, `screen-orientation --apply-startup` runs the
same restore immediately.

To install the command from this directory on the board as `arduino`:

```sh
install -Dm755 screen_orientation.py ~/.local/bin/screen-orientation
install -Dm644 torque-screen-orientation.desktop ~/.config/autostart/torque-screen-orientation.desktop
install -Dm755 Screen-Orientation.desktop "$(xdg-user-dir DESKTOP)/Screen-Orientation.desktop"
```

If XFCE prompts on the first desktop launch, choose **Mark Executable** or
**Trust this launcher** to allow the shortcut. The window also opens with
`screen-orientation --gui` in a desktop terminal.

## Finish the private password setup

In the UNO Q SSH terminal:

```bash
sudo python3 -I ~/torque/projects/waveshare-2-8-dsi/enable_lan_vnc.py
```

Choose a separate 8-character VNC password at its terminal prompts. It is stored
outside the repository in a root-owned 0600 file. The helper starts VNC and
verifies password-only authentication and the Wi-Fi listener. See
[DIRECT-VNC.md](DIRECT-VNC.md) for the precise configuration.

Once it reports ready:

- **RealVNC Viewer address bar:** `192.168.1.141` (no `vnc://` prefix).
- **Apple Screen Sharing / Finder Connect to Server:** `vnc://192.168.1.141`.

The port is 5900. No Mac-side tunnel is required. The launcher discovers the
private Wi-Fi address on each boot; the address above was last observed on
this board. Classic VNC screen traffic is unencrypted, with clients restricted
to the Wi-Fi subnet. Until the password file exists, LAN VNC stays inactive.

## Startup and recovery

`torque-display.conf` selects the reviewed kernel and device tree.
`torque-display.service` loads and verifies the panel before LightDM.
`torque-vnc.service` shares that X session and starts on boot once its password
file exists. Touch remains unvalidated. An ordinary reboot and the physical
login image were verified; repeated cold starts are not yet accepted.

The module and boot entry are pinned to `7.0.0-g122c2c22d838` and must be
reviewed together after a kernel upgrade. The original boot entry and loader
backup remain available. To explicitly restore the original default:

```bash
sudo cp /var/lib/torque-display/original-loader.conf /boot/efi/loader/loader.conf
sudo reboot
```

Both new services are conditional on the panel-tree marker and are skipped in
that original configuration. A plain power cycle currently uses the persistent
display default. The earlier one-shot trial rollback helpers are historical;
their frozen package/default guards no longer describe this installation.
