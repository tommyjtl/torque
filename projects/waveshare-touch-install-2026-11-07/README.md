# UNO Q always-on touch candidate

**Current status:** Package `1169e1ef836b4911293a` is installed, active and enabled
for boot. The user-run 120-second continuous-polling check passed with zero
driver/acknowledgement errors and a preserved protected baseline. Touch is now
left enabled. New-driver physical calibration and actual reboot/recovery
acceptance remain pending. The installation record is `evidence/activation.json`.

Prepared after authorization to proceed from the accepted v4 prototype. The
separate kernel/service installation used the user's private sudo authentication;
the unattended Torque app-update grant was not broadened. Existing display,
VNC, LightDM, Torque, boot selection and MCU paths were preserved.

## Activation command (completed; retained for recovery/reference)

In the user's UNO Q SSH terminal:

```bash
sudo python3 -B -I ~/torque/projects/waveshare-touch-install-2026-11-07/bundle/manage.py --install > ~/torque/projects/waveshare-touch-install-2026-11-07/evidence/activation.json
```

Keep fingers lifted during the **two-minute** automatic validation. Progress
stays visible on stderr; the JSON result goes to the user-owned report file.
It checks that polling continues beyond the old 90-second diagnostic lifetime,
with no driver error, halt/recovery state, stuck contact or protected-baseline
change. Startup is enabled only after that succeeds. On validation failure it
stops/removes only the new touch installation and preserves the package for review.
No reboot is part of this activation.

The package is for the reviewed kernel `7.0.0-g122c2c22d838`, current single
`DSI-1` 640×480 **left-rotated** desktop, identified GT911 at `0x14`, and existing
working display service. Unsupported kernel/layout, busy Torque, missing/inactive
existing services, foreign input/module ownership or changed artifacts are refused.
Nothing is automatically rotated, flashed, restarted or repaired to meet those
prerequisites. The operator's grant authorizes this new touch component only.

## What is installed

- A versioned, root-owned bundle at `/usr/local/lib/torque-touch/<package-id>/`
  and a `current` selector. Files are hash-checked and not writable by the normal
  account. Old artifacts remain for audit; this tool does not prune other caches.
- Only one new system unit: `/etc/systemd/system/torque-touch.service`.
  It is ordered after the existing panel initializer and before the display
  manager, without Wants/Requires that start or change those existing services.
- This unit loads the separate private `torque_gt911.ko` and registers only its
  uniquely named manual I2C client. It does not replace stock Goodix/CCI modules,
  install OS packages, run depmod, change initramfs, edit DT/boot selection or
  update the active Torque release.
- Calibration lives **once in kernel reporting**, with read-only `invert_x=1`
  and `invert_y=1` module parameters. It is mathematically equivalent to the
  normalized X11 inversion accepted in v4. No XInput/Xorg calibration file or
  per-login shell command is installed. Rotation changes need separate review.
- Runtime ownership is recorded under `/run/torque-touch`; installation receipts
  are under `/var/lib/torque-touch`. No user input coordinates or keys are logged
  by the always-on service. Driver sysfs statistics contain counters/state only.

The existing display/MCU paths are independent. Installation reads before/after
protected hashes and Torque/MCU identities; it never commands an actuator or
starts/stops an Arduino app. A change by another actor is reported, not reverted.
The component's own new files can be rolled back.

## Driver lifecycle

The 90-second diagnostic limit is removed. Polling is driven by Linux input
consumers at the previously tested 17-ms interval, with CCI reads split into at
most 12 bytes. The only value write remains zero to the ready-report status
register. There are no reset, firmware/config upload, GPIO/regulator or display
power commands, and no normal Goodix OF/ACPI binding aliases.

On an error, active contacts are released. Five consecutive failures enter
recovery, with identity/header checks backed off from 1 to 30 seconds. Recovery
keeps the same input node and requires a clean release before new presses,
avoiding replay of a held contact. Suspend/remove/last-input-close release
contacts and stop bus operations appropriately; resume revalidates identity.
This is implemented and compiled, **not yet physically fault/suspend validated**.
After a fault/resume, a tap/release may be needed to rearm if no release report
was queued. No interrupt/wake GPIO was added; waking a suspended board by touch
is not established.

Service stop deletes only its owned client before unloading its matching module.
Inode/name/driver, boot/package identity and loaded module version/source version
must match; replacements are left for review. Failed starts have bounded cleanup.
Interrupted installer validation can resume from the same bundle. Repeating a
completed installation performs checks without a restart or implicit re-enable;
an intentionally stopped/disabled service is reported rather than repaired.

## Check the live installation

Read-only status, without sudo:

```bash
python3 -B -I /usr/local/lib/torque-touch/current/manage.py --status
```

After activation, run the ordinary-user fullscreen check:

```bash
python3 -B -I /usr/local/lib/torque-touch/current/verify.py --run
```

It reuses the board's existing reviewed pygame project interpreter, never
installs dependencies and never runs the window as root. Tap five targets, then
drag START to END and lift. `0`/keypad `0`/Escape closes the window. This consumes
normal SDL FINGER events and compares them with the kernel's contact counters.
It does not apply a second inversion, grab/disable the permanent device or unload
the driver. **Touch remains enabled when the check closes.** Its report is saved
under this project's `evidence/installed-ui-result.json`.

Warm/cold reboot, sustained everyday use, suspend/transport-fault recovery and
multitouch acceptance remain follow-up work. The installer reports these pending
gates rather than claiming them from compilation or a simulated test.

## Roll back

```bash
sudo python3 -B -I /usr/local/lib/torque-touch/current/manage.py --rollback
```

This disables/stops only `torque-touch.service`, removes its owned client/module,
unit file and selector, and keeps its versioned source/artifacts. It does not
change the panel service, VNC, LightDM, boot default or MCU. Changed/foreign files
or hardware ownership are refused. If an interrupted install has no `current`
selector, use the same reviewed bundle's `manage.py --rollback` instead.

## Evidence and verification

`evidence/package-receipt.json` pins every selected source, payload file, module
metadata/hash, package ID and single-job compile command. `build.py` uses the
existing private compiler/headers read-only. The generated systemd unit passed
`systemd-analyze verify`. `bundle/manage.py` defaults to a metadata-only check;
it loads no module, opens no window/input and changes no service.

The full repository suite passed **564 tests, 15 skipped**. Dedicated tests run
the actual C protocol/policy headers and verify calibration equivalence, bounded
recovery delay, 12-byte reads, immutable payload checks, ownership-safe removal,
fresh install/idempotence/rollback and failed-soak behavior. A simulated 90-second
polling cutoff is rejected by the actual validation loop. Filesystem/systemctl
fixtures are simulations, not proof of root activation or hardware recovery.
The accepted predecessor's physical evidence is in
`../waveshare-touch-2026-11-06/evidence/desktop-trial-v4.json`.

## Live installation result

The complete original `evidence/activation.json` reports installed/active/enabled,
**120.001 seconds** of continuous validation and protected baseline preservation.
Polling increased from 2 to 4,982, with no errors, acknowledgement errors,
degraded/resync/suspended state or held contact at completion. A fresh status
query confirmed the same loaded module, owned client and enabled unit beyond
the diagnostic lifetime. Original display, LightDM and Torque services remained
active; the screen remained DSI-1 640×480 left rotation.

The adapter is currently **bus 2**, found by its reviewed device-tree identity;
the earlier diagnostic used bus 0. The service does not assume a fixed Linux
bus number. An initial contact pair was already present in the first installer
snapshot; no additional contact pair was recorded during the validation interval.
No conclusion about physical input is drawn from those startup counters alone.

The next check is the ordinary-user `verify.py --run` command above, followed by
controlled reboot/startup verification. Those gates remain open, as do transport-
fault/suspend and multitouch tests. The installed driver is not removed when a
verification window closes.
