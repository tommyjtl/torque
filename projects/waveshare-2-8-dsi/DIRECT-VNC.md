# Direct VNC on the local Wi-Fi network

The user requested direct LAN access instead of an SSH tunnel and completed
private password setup. Direct VNC is now active and enabled on boot at
`192.168.1.141:5900`. A Mac-side direct RFB handshake verified password-only
authentication, and the board has exactly that IPv4 listener. The obsolete
tunnel helper/configuration has been removed.

Run on the UNO Q:

```bash
sudo python3 -I ~/torque/projects/waveshare-2-8-dsi/enable_lan_vnc.py
```

Choose a separate **8-character VNC password** at the terminal prompts. The
helper invokes the installed `x11vnc -storepasswd` interactively, with only the
destination filename as an argument. It never captures or prints the password.
The resulting credential is stored outside the repository at
`/var/lib/torque-display/vnc.passwd`, root-owned with mode 0600.

The helper backs up the existing loopback service, installs the reviewed LAN
launcher/unit, restarts only VNC, and checks that the listener offers password
authentication without an unauthenticated mode. It also checks that port 5900
is bound only to the selected Wi-Fi IPv4 address. An unexpected authentication
mode or listener stops the service. Display startup, its boot default, Torque
and user settings are preserved.

After setup succeeds, use Apple Screen Sharing or Finder Connect to Server with:

```text
vnc://192.168.1.141
```

In **RealVNC Viewer's address bar**, enter only `192.168.1.141`, without the
`vnc://` prefix. Port 5900 is the default.

Enter the VNC password when Screen Sharing asks. The Linux login screen then
uses the normal Arduino account. No SSH tunnel is required. Classic VNC screen
traffic is not encrypted; this mode is restricted to the trusted local subnet.

At startup, the launcher discovers the private IPv4 address of `wlan0`, excludes
container/other interfaces and public addresses, and constructs an exact
x11vnc allow-prefix list for the configured subnet. It requires the private
password file and disables IPv6 listening in both x11vnc and LibVNCServer
(`-noipv6 -rfbportv6 -1`). VNC remains enabled on boot. If the
Wi-Fi address changes while already running, restart `torque-vnc.service` to
bind the new address; the launcher automatically selects the current address
on a normal boot.

The installed CLI's help confirmed the interactive single-filename password
syntax, `-rfbauth`, `-noipv6`, IPv4 binding and numeric allow-prefix behavior.
The first activation was correctly stopped by the listener guard because
LibVNCServer still opened `[::]:5900` with `-noipv6` alone. Explicitly disabling
its separate IPv6 port resolved this without weakening the guard. The saved
password was preserved. The full suite passes 392 tests with 2 skips, including
the observed unexpected-listener case. Final credential authentication in the
viewer remains the user's action; the network and required auth method are
verified.

## Active login/desktop following

The original installed launcher pins display `:0`. Light-locker can move the
physical seat to LightDM's separate greeter on `:1`, leaving that VNC connection
black even while the board and monitor are awake. Mouse input sent to the
inactive display does not make VNC share the active greeter.

The revised `vnc_lan.py` follows logind's active local X11 session on `seat0`,
including both greeter and desktop sessions. It checks the matching root-owned
LightDM authentication file by metadata, stops the previous x11vnc child before
starting another on the same port, and waits without a listener when no supported
active display/authentication file exists. It also follows private Wi-Fi address
changes. Each new connection still requires the existing VNC password and exact
LAN restrictions; IPv6 remains disabled. It never authenticates a Linux login,
disables screen locking, reads credential contents into Python or changes a
desktop/boot setting. A display transition disconnects the current viewer;
reconnect at the same address, then authenticate normally at the Linux login.

On 2026-11-01 the reviewed launcher and `update_vnc_follow.py` were staged at:

```text
/home/arduino/torque/projects/vnc-follow-update-2026-11-01/
```

Read-only preflight on the board passed and selected the active `:1` greeter.
The user activated the reviewed update on 2026-11-01 with the command below.
The service is now active and follows the current seat0 X11 display. To install
the same reviewed change on its matching baseline, the administrator runs this
in their own UNO Q SSH terminal:

```bash
sudo python3 -I ~/torque/projects/vnc-follow-update-2026-11-01/update_vnc_follow.py --install
```

This does not reboot the board. It validates the pinned new launcher and known
installed baseline, backs up the old launcher, restarts only `torque-vnc.service`,
checks password-only RFB negotiation and the exact IPv4 listener, and preserves
the VNC password by checking metadata without reading its contents. The VNC unit,
Torque service/settings, LightDM configuration and boot loader settings are
checked unchanged. On failure, the previous launcher is restored and VNC
restarted. Repeating an already-completed installation does not restart VNC.

Without `--install`, the helper performs a read-only preflight. The existing
password-free Torque application-update grant does not authorize this separate
root-owned VNC launcher change. No administrator password should be sent to an
agent or placed in command arguments. After activation, reconnect the viewer and
verify both login and post-login desktop. After activation, read-only inspection
confirmed the supervisor active and its x11vnc child sharing the active desktop
`:0` (seat0 session `5`), with only `192.168.1.141:5900` listening. The user also
showed a restored usable desktop through VNC. No deliberate lock/unlock test was
performed while the user was working; repeated transition acceptance remains a
separate check.
