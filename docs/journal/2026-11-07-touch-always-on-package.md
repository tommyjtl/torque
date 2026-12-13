# Always-on Waveshare touch package prepared

**Status:** Package `1169e1ef836b4911293a` has now been installed by the user.
The service is active and enabled for boot; the 120-second continuous check
passed. New-driver physical calibration, reboot and fault/power acceptance
remain pending. Preparation and activation evidence are separated below.

The [v4 trial](2026-11-06-waveshare-touch-preflight.md) accepted controller/transport,
landscape mapping and ordinary X11/libinput/SDL input with six matching raw/SDL
contacts, drag/release and clean cleanup. Its diagnostic module had a 90-second
deadline and deliberately removed itself after each trial.

Prepared a separate
[always-on candidate](../../projects/waveshare-touch-install-2026-11-07/README.md):

- `torque_gt911.ko`, with unique manual I2C/input names, removes the diagnostic
  deadline while preserving 12-byte CCI read chunks and status-acknowledgement-
  only value writes. It releases contacts on errors, retries identity with
  bounded 1–30-second backoff, waits for release before rearming uncertain input,
  and supplies suspend/resume/remove/close handling. It adds no firmware upload,
  controller reset, power/GPIO or wake-IRQ operation.
- The validated X/Y inversion moves to kernel-reported coordinates, once, through
  read-only module parameters. No Xorg/XInput calibration or login script is
  installed. The live installer checks the exact current landscape-left layout
  without modifying it. Mathematical equivalence to the accepted normalized
  inversion is tested using the actual C helper.
- A new isolated `torque-touch.service` waits for the existing panel and is
  ordered before the display manager. No dependency starts/restarts or edits
  existing Torque/display/VNC/LightDM services. The DT/boot selector is unchanged.
- A frozen versioned bundle installs under `/usr/local/lib/torque-touch`, with
  trusted ownership/hashes and module version/source identity checks. Runtime
  state allows cleanup only of its own client/module; replaced or unowned
  resources are refused. Rollback removes only this new component and retains
  artifacts for audit.
- First activation requires 120 seconds of continuous desktop polling, with
  driver health and protected baseline checks. It rejects a stalled poller,
  including a simulated old 90-second cutoff. Only then is boot startup enabled.
  A completed identical installation does not restart or silently repair a
  stopped/disabled service. Interrupted activation is recoverable from the same
  package.
- An ordinary-user verification window consumes SDL input and compares contact
  counts with kernel counters. It leaves touch enabled on exit, unlike the
  diagnostic. Its physical run is pending activation.

The candidate compiled as the normal account against the exact running ARM64
kernel `7.0.0-g122c2c22d838`, reusing existing private tools/headers. The systemd
unit passed static verification. The full suite passed **564 tests, 15 skipped**,
including simulated install/rollback, ownership, integrity, validation-failure
and C policy/protocol tests. These do not prove kernel activation, power/fault
recovery or a boot result. Real suspend/fault and multitouch acceptance remain
future checks.

Read-only preflight found the existing display, LightDM and Torque services
active; the panel remained bound and touch disabled. Root storage had about
2.0 GiB free, versus 13 GiB on the separate home pool. No root installation,
package manager operation, service change, boot change or MCU command occurred
during preparation. The selected source/payload hashes and actual build output
are in the candidate project's `evidence/package-receipt.json`.

`sudo -n /usr/bin/true` still required a password from this SSH context. The
existing unattended grant covers Torque runtime restart, not kernel/new-service
installation. A concrete reviewed activation command, status/physical verification
commands and rollback are in the candidate README for the user's private SSH
terminal. Initial activation needs no reboot; reboot/cold-start validation follows
only after live installation and calibration checks.

## User-run activation succeeded

The user ran the reviewed installer with private sudo authentication. Retrieved
the complete original `evidence/activation.json`. It reports **installed: true**,
service **active**, startup **enabled**, and **protected_baseline_preserved: true**.
The automatic check passed for **120.001 seconds**, with polling increasing from
**2 to 4,982**, zero errors/acknowledgement errors, no degraded/resync/suspended
state and no active contact at completion. Driver uptime reached 120,132 ms in
the final validation sample, past the old diagnostic cutoff.

A separate read-only status query confirmed the owned module/client, ready
phase, active/exited service and enabled startup. The existing panel, LightDM
and Torque units remained active, and XRandR still reported DSI-1, 640×480, left
rotation. The result and fresh status are stored with a source-hashed
`activation-analysis.json` in the candidate evidence directory.

The current CCI adapter number is **2**, discovered by its same device-tree
identity rather than a fixed bus-0 assumption. The first installer sample already
contained one down/up pair; the contact counters did not increase over the soak.
Those startup counters do not establish whether a person touched the screen.
Physical correctness will be judged by the separate installed-driver UI test.

Touch now remains enabled outside diagnostic windows. The installer did not
reboot the board, alter boot selection, restart existing services or replace
the MCU app. Its pending flags correctly retain physical calibration and reboot
validation as open gates. The next step is the ordinary-user verification window,
which leaves touch running, followed by a controlled startup test.

## Desktop double-tap launching fixed in the user session

The user reported that double-tapping a desktop shortcut only selected it. This
exposed an application-integration gate beyond the earlier SDL target tests.
The live desktop was xfdesktop 4.20.1 with GTK 3.24.49. Its double-click distance
was 5 pixels and time 400 ms. Applied 24 pixels/500 ms as user preferences, with
saved old values and actual GTK readback. The user confirmed that tolerance
alone was insufficient: the shortcut still only highlighted.

Source review of GTK's `gtk_widget_real_touch_event`, its X11 backend factory,
and xfdesktop's icon button handler supported a touch-to-mouse double-click
compatibility issue. GTK's fallback emits individual button signals directly;
xfdesktop waits for its mouse double-click event. No full GTK event stream was
captured, so the diagnosis is source-supported rather than a measured event trace.

Performed a reversible session experiment: cleanly quit only the user's
xfdesktop through its CLI (which suppresses immediate session-manager restart)
and relaunched with `GDK_CORE_DEVICE_EVENTS=1`. An independent GTK query had
verified that the switch selected the core-pointer backend. The user then
confirmed **double-tapping the ordinary Torque icon opens the application**.
Open applications and kernel/system services were not restarted. No synthetic
mouse input or background gesture-reading daemon was introduced.

Made the working startup choice persistent through a user-owned helper and
XFCE-only autostart entry, documented in
[the desktop compatibility project](../../projects/desktop-touch-click-2026-11-07/README.md).
The runtime marker records PID plus start time; the confirmed process was
adopted, and a repeated startup did not restart it. The helper offers explicit
rollback and default-backend fallback without a forced kill. Installed helper
and autostart hashes are in that project's `evidence/persistence.json`.

The click preferences remain 24 pixels/500 ms. No kernel package, systemd unit,
boot selection or MCU code changed for this desktop fix. GTK3 children launched
by xfdesktop can inherit the compatibility flag; SDL input is independent of
it. This is a targeted legacy-desktop compatibility choice, not multi-touch
acceptance for all applications. Actual reboot/login persistence is still pending.
The full suite passed **568 tests, 15 skipped** after the helper changes.
