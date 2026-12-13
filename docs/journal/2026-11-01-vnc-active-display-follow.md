# Follow the active X11 display for VNC

**Date:** 2026-11-01.

**Status:** User activated the reviewed launcher; supervisor and active-desktop
sharing verified. Repeated controlled lock/login-transition testing remains
pending. The VNC systemd unit was preserved.

The user saw a black VNC window despite mouse activity. Read-only inspection
showed the monitor on, desktop `:0` inactive, and LightDM greeter `:1` active on
seat0/tty8. The installed VNC launcher was fixed to `:0` and its matching LightDM
authentication file. Light-locker reported no active screensaver at inspection;
the failure was sharing the inactive display, not evidence of a sleeping board.

The user authorized a fix and asked whether a reboot is required. It is not:
activation restarts only VNC and disconnects the viewer briefly. Display changes
between greeter and desktop also require reconnection. VNC authentication and
normal Linux login remain separate and required.

## Reviewed implementation

- Select logind's active local X11 user/greeter on seat0. Reject remote, inactive,
  unsupported, missing or malformed session/display metadata; no blind `:0`
  fallback or Xauthority guessing.
- Require the selected LightDM authentication file to be regular, root-owned and
  not writable by other users. Detect file identity changes by metadata without
  reading or logging cookies.
- Stop/reap the old x11vnc child before starting the new one on port 5900. Wait
  with no listener if the active target or LAN becomes unavailable. Clean up the
  owned child on normal supervisor shutdown; do not kill unrelated sessions.
- Preserve the existing private Wi-Fi IPv4 selection, exact subnet allow list,
  password-file requirement, shared/forever behavior and disabled IPv6 port.
- Leave the root-owned systemd unit and its sandbox settings unchanged. No
  screen-lock, LightDM, boot, Torque or MCU changes are prerequisites.

`update_vnc_follow.py` provides a read-only preflight and an explicit root-only
installation. It pins both the reviewed source and original installed launcher/
unit, preserves a backup, restarts only VNC, verifies password-only RFB negotiation
and listener binding, and restores the previous launcher on failure. It checks
the existing VNC password by metadata only, never prints/reads its contents or
prompts for a new password. Other protected configuration is checked by hashes.

## Source identity and checks

```text
Old installed launcher: a6a90841b2595729fc2f14d8cf3b8102e5498cc85820cdcb442ad90a3145bcb2
Unchanged VNC unit:     5196c66655506a4a254fc65b251953b8378facf0b619ab294b3b6672d61c3a6d
Reviewed new launcher: c6ca926ce71b7c5f66471574603ffa857683cd7804d1e7c48755217f192c1f58
Activation helper:     cbeda35607795a629d21111e7fd088fe5cf192cab9bfcbaffe381589ed23a38b
```

All **13 focused VNC tests passed**. The full Python suite ran 459 tests with
two skips and one error in the pre-existing
`test_oversized_shell_output_is_stopped_before_storage`: macOS denied the
daemon test's `os.killpg` with `PermissionError`. This same unrelated process
control issue appeared in earlier work; it was not changed or worked around.
The earlier 457-test run before adding the last two helper checks passed. New checks cover local
desktop/greeter selection and invalid cases, unchanged authentication/network
arguments, cookie metadata restrictions, stop-before-start behavior, unavailable
target cleanup, exited-child replacement, credential-free password metadata
inspection and fragmented password-only RFB negotiation. Both staged files
compile on the board. Read-only preflight selected session `c2`, display `:1`,
at the existing LAN address. No cookie or password contents were inspected.

The frozen pair is staged under
`~/torque/projects/vnc-follow-update-2026-11-01/`. The existing password-free sudo
grant covers `torque.service` restart, not installing/restarting VNC. Administrator
authentication in the user's own SSH terminal is therefore needed for the
[activation command and post-login acceptance](../../projects/waveshare-2-8-dsi/DIRECT-VNC.md#active-logindesktop-following).
No sudo-policy broadening, bootstrap repetition or bypass of locking was used.

## Activation and observed result

The user ran the staged helper with sudo in their own SSH terminal. It reported
`installed: true`, password-only RFB security type `[2]`, the existing address
and port, preserved VNC password metadata and protected configuration, and
`reboot_required: false`. The old launcher was backed up under
`/var/lib/torque-display/vnc-follow-backup-1793517062551142273`.

Read-only verification afterward found `torque-vnc.service` active/running with
supervisor PID 2887 and x11vnc child PID 2960. Logind selected seat0 session `5`,
and the child shared its desktop `:0` with the matching LightDM authentication
path. The sole listener was `192.168.1.141:5900`; launcher/unit hashes matched the
reviewed values above. Torque was ready and idle on its existing release.

The user subsequently supplied a VNC screenshot showing a usable desktop and
Torque terminal. This confirms restored remote desktop access. It does not prove
every lock/unlock transition, and no new lock was forced while the user worked.
