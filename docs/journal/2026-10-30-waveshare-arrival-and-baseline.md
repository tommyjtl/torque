# Waveshare 2.8-inch arrival and connected-board baseline

**Date:** 2026-10-30, America/Los_Angeles

**Current status, 2026-10-31:** The corrected ribbon connection produces a
visible login screen. At the user's explicit request, the display and VNC are
installed for startup; an ordinary reboot and the user's physical observation
confirm automatic image return. Touch and repeated cold-start acceptance remain
open. Earlier stages below are retained as the chronological investigation.

This follows the [bring-up plan](../design-spec/2026-10-26-compact-dsi-bring-up.md).
The initial board inspection was read-only, including package simulations. The
later authorized compile, one-shot trials and persistent display/VNC installation
are recorded below. Build sources and evidence remain under the display project.
No MCU firmware upload or Arduino boot-default change occurred.

## Delivered hardware and physical evidence

The user's photographs show:

- A Waveshare board labelled `2.8inch DSI LCD`, `Capacitive Touch Screen`,
  `480×640 Pixels`.
- An orange `MIPI-DSI-Cable-12cm`, with `15PIN 1.0mm` at the screen and
  `22PIN 0.5mm` at the carrier end.
- The cable inserted in the Media Carrier port labelled `DISPLAY`; its visible
  backing orientation agrees with Arduino's carrier orientation illustration.
- The screen beside the carrier, with a loose ribbon curve and metal standoffs.

These identify the expected DSI model, cable and socket. Photos do not establish
continuity, hidden contact engagement, complete seating or power margin. No
different cable or adapter purchase is indicated by this evidence. The
instructions were to check both latches with power disconnected, then boot
normally. The user subsequently confirmed startup, a dark screen and working
SSH.

## Read-only running-board baseline

| Check | Observation |
|---|---|
| Linux architecture/kernel | ARM64, `7.0.0-g122c2c22d838` |
| Kernel compiler | GCC 14.2.0, binutils 2.44 |
| Active Torque release | `/opt/torque/releases/0.2.0-9ed93a142a1d` |
| Torque service | Enabled, active/running, user `arduino`, `NoNewPrivileges=yes` |
| Daemon epoch | `d3c59a6356f049049e0e356f6b16b6f4` |
| Agent/device admission | No active model turn; controller ready; no device owner |
| Matrix intent | Normal status display, standby; cached idle animation playing |
| MCU boot ID | `1728290906` |
| Controller health sample | Queue depth 0, dropped events 0, last result 0 |
| Hardware configuration | Media Carrier disabled for both current and next boot; camera0/camera1/display all `none` |
| DRM | Only `card0-DP-1`, disconnected/disabled; no DSI connector |
| Backlight class | No devices |
| Carrier CCI | Device-tree `soc@0/cci@5c1b000` status `disabled` |
| Relevant installed modules | `panel-simple`, `gpio-waveshare-dsi`, `goodix_ts` |
| Missing module/preset | `panel-waveshare-dsi` and a 2.8-inch display preset |
| Header build link | No usable `/lib/modules/7.0.0-g122c2c22d838/build` |
| Root filesystem available | Approximately 1.48 GiB at `/opt/torque` |
| Home filesystem available | Approximately 13.94 GiB at `/home/arduino` |

No I2C transactions or scans were issued. Reading the declared I2C devices and
device tree cannot demonstrate that the physical panel answers. A dark screen
is consistent with the currently disabled CCI path and absent panel driver;
this is not a cable-fault or panel-failure diagnosis.

The installed configuration program is **Arduino Linux Config 0.3.0**. Its
actual syntax is `arduino-linux-config hw ...`, unlike the `carrier ...` form
in some online examples. `hw enable --help` documents `--dry-run`; no enable,
reload or disable command was executed. `hw show --format json` reported the
disabled configuration above.

## Build prerequisites checked without installation

The exact header package remains available in the board's configured Arduino
package index:

- Package: `linux-headers-7.0.0-g122c2c22d838`
- Version: `7.0.0-g122c2c22d838-1`, ARM64
- Download size: 9,113,684 bytes
- SHA-256: `4d1fb6b7f3b7633ac8d42b5c1d4638bccfc81a09e6a62c845f0609be264a82d6`

The downloaded package matched that hash. Archive inspection found the
kernel's `Module.symvers`, generated release/compiler headers and prebuilt
`scripts/basic/fixdep` and `scripts/mod/modpost`. The expected DRM panel API is
present. This is header/package verification, not a successful driver build.

The board has `dtc`/`fdtoverlay` and kmod's `/usr/sbin/modinfo`, but no `gcc`,
`make` or linker on the normal command path. The former private speech-tool
directory is absent, consistent with its [completed retirement](2026-10-30-ncnn-streaming-speech-benchmark.md).
Its source recipe is not an installed compiler. No speech experiment was
restaged or rerun.

An initial simulation of `build-essential` would upgrade `dpkg` and glibc-related
packages. It was not executed. A narrower simulation succeeded with **0
upgrades, 22 new packages and 0 removals**:

```bash
apt-get --simulate --no-install-recommends --no-upgrade install \
  gcc make binutils \
  linux-headers-7.0.0-g122c2c22d838=7.0.0-g122c2c22d838-1
```

The 22 packages include the named tools/header package and their GCC 14,
binutils and runtime-library dependencies. System-package installation needs
the separate explicit authorization required by the repository's `AGENTS.md`.
The proposed install is this exact command with `--simulate` removed and
administrator privileges; kernel/module activation and boot changes are outside
that prerequisite-only operation.

## Driver and overlay preparation inputs

Raspberry Pi's `rpi-6.12.y` driver and overlay were downloaded for source review:

| Reference | SHA-256 of inspected bytes |
|---|---|
| `drivers/gpu/drm/panel/panel-waveshare-dsi.c` | `9d6503a2bb10abb5d85b82bf575e9a0d87af5e39dfbcce6ff2c290eb5904140f` |
| `arch/arm/boot/dts/overlays/vc4-kms-dsi-waveshare-panel-overlay.dts` | `ad80a09e93a6efe7f9442708fdcbe85a27cb560cc992bce471449ca27373715c` |

The 2.8-inch definition supplies two lanes, RGB888, a 50 MHz pixel clock and
480×640 active pixels. The Raspberry Pi overlay describes the controller at
`0x45` and Goodix at `0x14`; its Broadcom nodes cannot be used unchanged on UNO Q.

Source review also found error paths that need attention in a port: I2C write
errors are logged but not returned, the mode-allocation failure continues, and
a failed DSI attachment is logged before returning success. The compile-stage
port below addresses those paths; runtime activation is still pending.

Installed Arduino overlays were decompiled read-only. Their fixups identify
`cci_i2c0`, `cci`, `mdss_dsi0`, `mdss_dsi0_out` and `pm4125_l5` as concrete UNO Q
integration inputs. The stock 5-inch overlay has different panel/backlight and
touch configuration and must not be selected unchanged for this screen.

## Boot/recovery boundary

`bootctl status` identifies systemd-boot 257.8 and advertises one-shot entry
selection and Type #1 `devicetree` support. Current/default boot is the 7.0.0
entry; a 6.16.7 entry also exists. Neither the older kernel nor a separate test
DTB has been exercised as recovery for this work.

Read-only reference hashes:

| File | SHA-256 |
|---|---|
| `/boot/efi/loader/loader.conf` | `8c91943843df2c44f225fad846286c88fe43c1727e55f6766a5de0db8c31567b` |
| Current 7.0.0 loader entry | `9375654032f1d42d680be1af5c4a55811ff80b49b081ab8cdf0f7481d2c7cefc` |
| Older 6.16.7 loader entry | `39c329c82dd203c086e6b46e21cd81821dde04125cb8b3052a8e8c093190e8c0` |
| `qrb2210-arduino-imola-base.dtb` | `a72833de0be6166f9ef96485f62c950891269ad7ba844a6d48fda9d42fcccf9b` |
| `qrb2210-arduino-imola.dtb` | `e6c798b76d0be6993ad01b9c383449416e5b9946a0763e893b492db5689fd5c5` |

A reversible activation still needs a compiled matching module, an offline
validated UNO Q overlay/test tree, a restore manifest and a verified recovery
method before the first modified boot. The unattended Torque updater's grant
does not cover these administrator changes. USB-C DisplayPort and carrier DSI
share the display controller, which also needs to be accounted for in the test
configuration.

## Next acceptance

1. Compile/inspect the panel module with an isolated build toolchain: **passed**,
   as recorded below. System-wide prerequisite installation was refused by sudo.
2. Compile/merge a panel-specific UNO Q device tree offline; validate its graph,
   two-lane configuration and expected I2C nodes.
3. Establish the recovery path and review a bounded activation/restore procedure
   before requesting authorization for installation and a test boot.
4. Follow the original visible-image, brightness, touch and startup gates. A
   successful build or DRM connector alone is not physical display acceptance.

## Authorized compile stage

The user explicitly authorized the reviewed prerequisites and driver compilation.
The exact system-wide command was attempted with `sudo -n`; it returned
`sudo: a password is required`. No attempt was made to broaden sudo policy,
reuse another grant or change authentication.

The compile was completed through the nonprivileged fallback in
[`projects/waveshare-2-8-dsi`](../../projects/waveshare-2-8-dsi/README.md).
The same **22 packages**, totaling **44,049,280 compressed bytes**, were downloaded
from the configured public repositories, checked against their package hashes
and extracted into the project's `.tools/`. No package maintainer script or
package installation ran. The old speech compiler/project was not restored.

The first compile exposed GCC's relocated search for `cc1`: the 22-package apt
plan assumes the already installed `cpp-14-aarch64-linux-gnu` backend. Its
installed version, `14.2.0-19`, matches the extracted compiler. A symlink under
the private tool directory now references that existing root-owned backend;
its executable hash is included in the build receipt. No system path changed.

The port preserves upstream panel timing and register sequences, returns the
reviewed error conditions, waits for a host before controller initialization,
and leaves unknown panel physical dimensions unspecified. The new
`prepare.py` uses one compiler job and has no loading/installation operation.

Successful artifact:

| Field | Verified result |
|---|---|
| Module | `build/panel-waveshare-dsi.ko` |
| ELF | ELF64, little-endian, relocatable, AArch64 |
| Module size | 96,112 bytes |
| Kernel identity | `7.0.0-g122c2c22d838 SMP preempt mod_unload aarch64` |
| SHA-256 | `06ea129efa2f1d7ff4ae0772a389434cb0ca24e1680621ad61f2f71835a7c2c6` |
| Load/installation | Neither performed |

The [build receipt](../../projects/waveshare-2-8-dsi/evidence/compile-2026-10-30.json)
and [compiler log](../../projects/waveshare-2-8-dsi/evidence/compile-2026-10-30.log)
are retained alongside the package lock and both original/ported sources.
Before/after checks passed for the same Torque release, daemon epoch, MCU boot,
readiness/ownership/display intent, service state, hardware configuration and
the hashes of the package database, user settings and UNO Q boot files. The
panel module remains absent from `/sys/module`.

The repository Python suite passed **350 tests, 2 skipped** after the setup-code
change. This software evidence does not validate the panel electrically, bind a
DRM connector, exercise the backlight or touch, or establish a visible image.
The next work is the UNO Q device tree and a verified recovery/activation path.

## Offline device tree and recovery preparation

The user requested continuation into the device-tree and recovery work. The
new `prepare_tree.py` compiled and merged the panel overlay against the pinned
installed UNO Q base. Both source overlays compile with **zero warnings**;
**14 offline checks** pass, including a 100 kHz CCI bus 0, panel at `0x45`,
reciprocal panel/DSI graph endpoints, two DSI lanes and a disabled USB-C DP
bridge. Goodix at `0x14` remains disabled for the first image gate. A separate
marker-only control DTB differs from the configured original tree by exactly
one inert property; it is not used for the first recovery rehearsal.

The [tree plan](../../projects/waveshare-2-8-dsi/evidence/tree-plan-2026-10-30.json)
records hashes, all property differences, graph checks, kernel/initrd hashes
and intact protected-file baselines. Trial ID is `fb529266fba1a25a`.

The original default pattern excludes the new trial entry names. This permits
separate test entries without overwriting an Arduino preset or the configured
DTB. The first control entry keeps the existing kernel, initrd and
firmware-provided tree and changes only the title. Raw runtime FDT access was
refused for the ordinary account; no raw FDT or boot entropy was copied. Actual
firmware fixups and Type #1 custom-tree behavior have not been accepted.

The [recovery procedure](../../projects/waveshare-2-8-dsi/RECOVERY.md) and a
self-contained guarded `boot_trial.py` are staged in the user project on the
board. Its privileged operations are limited to the explicitly invoked control
rehearsal. It freezes its helper/plan and original data backups, publishes only
the control entry, verifies its one-shot selection and requests a reboot. A
second explicit invocation requires consumption of that selection in a new
control boot, then requests a normal reboot. A third read-only inspection must
observe the original entry in a further distinct boot before reporting recovery
accepted. The helper implements no panel activation or module-loading command.

The helper refuses mismatched artifacts, original-file or default changes,
preexisting one-shot selections, active turns, approvals, maintenance and owned
or unready devices. Repeated rehearsal requests cannot silently reboot again.
It checks the Arduino boot default through the installed `properties get
default` command rather than trusting the `app ps` default flag. The current
app/default remain the Base Controller at
`/var/lib/torque/device/uno-q/controller`.

Read-only `boot_trial.py inspect` reports **READY_FOR_CONTROL_REHEARSAL** with
no one-shot or persistent-default override. No privileged rehearsal command has
been executed; sudo requires an interactive password, and the delegated Torque
restart grant does not authorize these boot operations. Existing service,
package database, boot files/defaults, runtime release and MCU boot remain
unchanged during this preparation.

The user confirmed power from the previously recorded **Anker Nano A1653**.
[Anker's specifications](https://www.anker.com/products/a1653-usb-c-portable-charger-5000mah)
give 5 V / 3 A USB-C output, meeting the plan's rated supply requirement; actual
loaded-display stability is still untested. No UNO Q USB data or serial surface
is currently visible on the Mac. A physical power cycle to the untouched
default is the intended offline fallback after the one-shot mechanism is
observed to work. Recovery and image acceptance remain open.

The final Python suite passes **362 tests, 2 skipped**, including the new
privileged-rehearsal failure/ordering tests. The root helper was not executed;
its read-only preflight and offline artifacts are the current acceptance limit.

## First administrator attempt: read-only EFI variable storage

The user ran the reviewed administrator rehearsal command. It staged the new
control entry, frozen helper/plan and original loader/DTB backups, then stopped
at `bootctl set-oneshot` with `Read-only file system`. No reboot occurred.
The [stopped receipt](../../projects/waveshare-2-8-dsi/evidence/rehearsal-stopped-2026-10-30.json)
records `CONTROL_STAGED`, the same Linux boot and MCU boot `1728290906`.
Original protected files/defaults remain intact, the carrier is still disabled,
and no runtime or stored one-shot selection is present. No display module was
loaded. The initial procedure should have checked EFI writability before
staging an entry; that preflight is now enforced and regression-tested.

`findmnt` confirms efivarfs is mounted `ro`, while the EFI system partition is
mounted `rw`. No remount, firmware update, sudo-policy change or service change
was attempted. Boot-loader feature advertisement alone does not establish
runtime variable-writing support.

Read-only inspection found `/boot/efi/ubootefi.var`, owned by root, containing
three records in the published U-Boot v1 format. Header magic, length,
alignment and CRC validated. The original is 304 bytes, SHA-256
`385599b74f4fd1f889bd00ae76fcca2278ff120384eb4cbce05eb35c23a9ba3d`.
No variable contents were printed or copied into the repository.

The replacement [file-store procedure](../../projects/waveshare-2-8-dsi/RECOVERY-FILE-STORE.md)
resumes only this stopped phase and exact store hash. It constructs a single
NV/boot-service/runtime `LoaderEntryOneShot` record with a terminated UTF-16LE
control-entry name, preserving all preexisting encoded records verbatim. The
proposed 456-byte store has SHA-256
`80417b1d60addc02455664aeec731ec60ba013b7795eb2f571db7e8cd99aaeed`.

The adapter uses the format in U-Boot's `tools/efivar.py`; an independent
synthetic-store test matches the unmodified reference writer byte-for-byte.
U-Boot's `efi_var_from_file` and nonvolatile deletion persistence code are
porting inputs, not proof of this board's one-shot consumption. The updated
finish step requires the selection to disappear from both runtime EFI and the
stored file before requesting the normal-return reboot. Cancellation removes
only this trial's selection while preserving other current records.

The [read-only preflight](../../projects/waveshare-2-8-dsi/evidence/file-store-preflight-2026-10-30.json)
reports `READY_FOR_FILE_STORE_REHEARSAL`, existing records preserved, and
`live_store_written: false`. The new administrator continuation will back up
the original store outside the repository, freeze a new protected helper, and
record the intended transition before an atomic verified store replacement.
It does not alter the read-only EFI mount or persistent boot default. This
continuation has not been executed; recovery and image acceptance remain open.

Final validation passes **373 tests, 2 skipped**, including store corruption,
opaque-record preservation, foreign-selection refusal, backup-before-write
ordering, persistent consumption and official-writer compatibility. One earlier
full run hit an unrelated process-group `PermissionError` in the existing
oversized-shell-output test; its targeted module and the final full rerun pass.
No daemon/runtime code was changed for that failure.

## Recovery accepted and first display boot prepared

The user executed both file-backed rehearsal steps and reconnected normally
after each. The [observed result](../../projects/waveshare-2-8-dsi/evidence/recovery-passed-2026-10-30.json)
is **RECOVERY_REHEARSAL_PASSED**. The control boot ID was
`27a4af6b-7a09-4755-ae0a-f7c772626b80`; the subsequent original-entry boot is
`4f115950-d5c9-4b3d-9304-c417c6d3e69e`. Both runtime and stored one-shot values
are absent, no persistent default override exists, original protected files are
intact, and the store is back to its original 304-byte checksum. The
[completed receipt](../../projects/waveshare-2-8-dsi/evidence/rehearsal-completed-2026-10-30.json)
retains the actual control transition. Torque release remains
`0.2.0-9ed93a142a1d`; the normal-return daemon epoch is
`155b9c51ba634316880f07ebe1817ac7`, controller ready with MCU boot `1387278733`.

The user still observes the screen off. The module remains unloaded, and only
the disconnected DP connector exists. These are the expected pre-activation
conditions, not a visible-image pass.

Inspection found a firmware fixup important to a static DTB trial:
`/memory@40000000/reg` is 48 bytes/three RAM regions in the working tree versus
16 bytes in the published configured tree. All other published non-chosen
properties match; no runtime chosen contents or entropy were copied.
`prepare_display.py` preserves the live geometry in the display candidate and
validates its bounds, nonoverlap, graph, lanes, address, disabled touch and USB-C
DP exclusion. Twelve checks pass. EFI space is approximately 316 MiB available.

The [display plan](../../projects/waveshare-2-8-dsi/evidence/display-plan-2026-10-30.json)
freezes this candidate and the compiled module. DTB SHA-256 is
`ef7f939847f6152214398353528a9756cb77209c03aacbe612a23205d9ebf7ce`.
The [read-only preflight](../../projects/waveshare-2-8-dsi/evidence/display-preflight-2026-10-30.json)
reports **READY_FOR_DISPLAY_BOOT**. The guarded
[trial procedure](../../projects/waveshare-2-8-dsi/DISPLAY-TRIAL.md) selects a
separate display entry for one boot and loads the frozen module only after SSH
returns, matching the selected entry/marker and consumed selection. No
installation into `/lib/modules`, initramfs change or startup service is
introduced. A normal return command and the tested selection mechanism preserve
the original boot path.

The installed LightDM service is active. The user accepts leaving it in place
for the initial hardware test; a console remains a suitable later target. No
display-manager change or raw framebuffer write is included. No early live
boot-log display is claimed for a driver loaded after Linux startup.

Software validation passes **383 tests, 2 skipped**, including repeat/failure
guards for module loading and continuity checks that cannot hide a prior MCU
reset. The first panel boot, driver binding and physical-image acceptance have
not happened yet.

## First display boot: panel initialization NACK

The user booted the display entry and invoked the protected module loader.
Linux boot `87c4ce29-7f22-43b5-8e30-bbc863e21e23` has the expected display entry
and trial marker; both runtime and stored one-shot selections were consumed.
The module registered, but client `0-0045` remained unbound. Its first
initialization write returned `-ENXIO`; no DSI connector, backlight interface or
framebuffer appeared. The helper recorded `BINDING_NOT_READY` with Torque/MCU
continuity intact. The user observes no image.

Read-only bus discovery confirms `/dev/i2c-0` is Qualcomm CCI master 0 at the
intended device-tree path. The other CCI master appears as bus 3; Linux bus
numbers were discovered rather than inferred from the panel's I2C0 label.
CCI master 0 is configured at 100 kHz with its published pinctrl state. The
kernel's CCI driver maps a hardware queue NACK to `-ENXIO`; the error alone does
not identify whether the NACK occurred on the address or data phase.

Bounded diagnostics used the installed `i2ctransfer`, with administrator
authentication through a normal SSH password prompt. Credentials were not put
in shell commands, files, logs or repository artifacts. No access-group,
permission, service or boot-default change was made.

| Diagnostic | Result |
|---|---|
| Carrier GPIO expander `0x26`, input register `0x00`, two-byte read | `0xff 0xff` |
| Goodix `0x14`, product-ID register `0x8140`, four-byte read | `ENXIO` |
| Goodix alternative address `0x5d`, same product-ID read | `ENXIO` |
| One delayed bind attempt for the existing `0-0045` client | `ENXIO` again |

The carrier reference responds, so the host bus is not wholly unresponsive.
The failed display initialization persists after startup. Touch may also be
held in reset until controller initialization, so its failed reads are not
independent proof of a defective panel. These results prioritize checking the
screen's ribbon/power path before further driver changes. No bus-wide scan,
forced-address access, output-register change on the carrier, or retry loop was
used. The single delayed bind attempt did not create a binding or image.

The user is checking the connection. This model takes 3.3 V through ribbon
pins 14/15; no separate power connection is required. Linux must be shut down
and the Anker disconnected before reseating either cable end. After a power
cycle, the original boot entry will be selected; the one-boot display trial
will need a deliberate new attempt after the physical check. Neither cable
continuity nor panel voltage has been measured, and physical-image acceptance
remains open.

## Retry after the user's ribbon reseat

After the user reconnected the ribbon, SSH returned to the normal entry in
Linux boot `510e4ab6-848e-426b-ab6d-e476aa05c24d`; Torque was idle/ready and the
trial module absent. The specific failed first-attempt receipt was preserved
as `display-trial.attempt-87c4ce29-7f22-43b5-8e30-bbc863e21e23.json` before a
deliberate retry. `retry_after_reseat.py` refuses a different, successful,
already-archived or still-active attempt. The suite passed **386 tests, 2 skipped**.

The second display boot is `f6937972-c7b6-4214-9967-513165dc6a59`. The expected
entry/marker loaded and both one-shot selections were consumed. Module loading
at about 61 seconds again failed at the first initialization write with
`-ENXIO`. The client remained unbound; there is still no DSI connector,
backlight interface or framebuffer. Torque/MCU continuity passed.

After reseating, another bounded set of transactions returned:

- Carrier `0x26` input register read: `0xff 0xff`.
- Panel-controller `0x45`, a single-byte read: `ENXIO`.
- Goodix product-ID reads at `0x14` and `0x5d`: `ENXIO`.

The single-byte controller read does not establish whether all controller
firmware revisions support that read direction; the observed initialization
write failure remains the primary error. No bus-wide scan or forced access was
used. These results still prioritize an electrical check of the ribbon path.
The user has a multimeter. The documented screen input is 3.3 V at pins 14/15
of the bottom 15-pin socket, with ground at pin 1 (also 4/7/10/13). In the supplied
rear-view image pin 15 is the leftmost signal solder joint and pin 1 the
rightmost. A voltage reading has not yet been supplied.

## 2026-10-31: Visible image and persistent display/VNC

The user corrected the screen-end contact orientation and reported the panel's
indicator LED lit. In the ensuing deliberate trial, `0x45` answered a one-byte
read with `0x00`. The same compiled driver then bound successfully: connected
and enabled 480×640 DSI, backlight and `/dev/fb0` appeared, with Torque/MCU
continuity intact. The user explicitly confirmed seeing the Linux login screen.
This establishes the first physical image. It strongly supports the reversed
screen-end contact face as the earlier connection fault; no voltage measurement
was obtained, and touchscreen acceptance remains pending.

The user then explicitly requested both the screen and VNC on boot. x11vnc and
eight dependencies were installed (zero upgrades/removals, approximately 10.3 MB),
with package-triggered service restarts suppressed; the installer reported none
needed. `torque-display.service` and `torque-vnc.service` were added/enabled,
along with a persistent `torque-display.conf` entry and protected module/DTB.
The original entry and loader configuration backup remain available. VNC is
restricted to IPv4/IPv6 loopback and reached through authenticated SSH.

An ordinary reboot selected `torque-display.conf` automatically in Linux boot
`34ca5bf2-e406-4732-a793-34eebb73e08a`. Both new services succeeded automatically;
Torque remains ready at release `0.2.0-9ed93a142a1d`, with daemon epoch
`22e026af38374ca08499532f81a379ef` and MCU boot `361404503`. The user separately
confirmed the physical login screen came back automatically after this reboot.
The original Torque service and user-settings hashes still match the compile
baseline, and Arduino's boot default remains the resident Base Controller.

The Mac-side SSH tunnel completed an RFB 3.8 handshake with the 480×640 desktop
`tommy-uno-q:0`. Computer-use access to Apple's Screen Sharing application was
not approved; opening that viewer is left to the user. A tested Mac connection
helper and [current operating/recovery instructions](../../projects/waveshare-2-8-dsi/BOOT-AND-VNC.md)
are provided. The [post-reboot verification](../../projects/waveshare-2-8-dsi/evidence/boot-vnc-verified-2026-10-31.json)
records units, boot selection, preserved settings and loopback listeners.

Python tests passed **386 tests, 2 skipped**; shell syntax checks passed for
`setup.sh`, `scripts/doctor.sh` and the Mac connection helper. Repeated cold
starts, calibrated image/backlight tests and touch remain unvalidated. The old
one-shot rollback commands are historical: this authorized persistent default
and package installation supersede their frozen default/package assumptions.

## Sources

### Direct VNC requested

The Mac Screen Sharing attempt failed because its local SSH control socket and
port 5901 listener were no longer present. The board's VNC service remained
active and listening on loopback. The user explicitly requested direct LAN VNC
with a password instead of requiring a tunnel.

The staged `enable_lan_vnc.py`, `vnc_lan.py` and `torque-vnc-lan.service` discover
the private `wlan0` address (currently `192.168.1.141/24`), require a private
root-owned VNC password file, bind IPv4 to that address, and restrict clients to
that subnet. The setup helper prompts through the installed VNC utility in the
user's terminal; no password is supplied in chat, command arguments or source.
It verifies password-only RFB authentication and the expected listener after
activation. No change to the working display startup or its boot default is
required. Direct service activation awaits that private password setup.

- [Waveshare wiring and pinout](https://www.waveshare.com/wiki/2.8inch_DSI_LCD)
- [Arduino carrier orientation illustration](https://raw.githubusercontent.com/arduino/docs-content/main/content/hardware/uno/carriers/uno-media-carrier/tutorials/01.user-manual/assets/mipi-orientation-2.png)
- [Raspberry Pi panel driver](https://github.com/raspberrypi/linux/blob/rpi-6.12.y/drivers/gpu/drm/panel/panel-waveshare-dsi.c)
- [Raspberry Pi overlay](https://github.com/raspberrypi/linux/blob/rpi-6.12.y/arch/arm/boot/dts/overlays/vc4-kms-dsi-waveshare-panel-overlay.dts)
- [UNO Q community integration details](https://github.com/dcuartielles/uno_q_dsi_displays/blob/main/docs/HOW-IT-WORKS.md)

## Tunnel cleanup and pending direct-VNC password

The user requested removal of the tunnel implementation. The obsolete Mac
connection helper and its empty private control directory were removed; no
listener remained on Mac port 5901. The canonical VNC unit and fresh-install
path now use the password-gated LAN launcher; the duplicate LAN unit source
was removed. The old running loopback server was stopped, and the replacement
unit is enabled but inactive pending its required password file. The display
startup unit remains active. Historical receipts and the protected rollback
unit backup were retained.

Checks confirmed the board is reachable at 192.168.1.141 over SSH. Its private
VNC password file and LAN-activation receipt do not yet exist; that is why
direct VNC has not accepted connections. RealVNC Viewer's address bar also
requires a bare hostname/IP, whereas Apple's Connect to Server accepts a
`vnc://` URI. Current operating docs distinguish those forms. The user must
complete the private password prompt through `enable_lan_vnc.py`; no password
value was collected or saved in this workspace.

Validation: 389 Python tests passed, 2 skipped; shell syntax and diff checks
passed. The current service state is enabled/inactive, not a successful direct
VNC connection claim.

## Direct VNC activation completed

The user created the private VNC password file. The first setup attempt then
stopped the server because an extra IPv6 wildcard listener was present. A
bounded restart/inspection confirmed `192.168.1.141:5900` plus `[::]:5900`; the
listener parser was correct. The installed x11vnc `-noipv6` flag did not disable
LibVNCServer's separately initialized IPv6 socket. Its published implementation
opens that socket only when `ipv6port > 0`, so the launcher now also passes
`-rfbportv6 -1`. The strict single-interface guard remains in place.

The saved password was reused without reading or printing its contents. Setup
then completed. VNC is active/running and enabled; the only port-5900 listener
is `192.168.1.141:5900`. A direct connection from the Mac negotiated RFB 3.8 and
verified that VNC password authentication (type 2) is the only offered method.
No SSH tunnel was involved. The display startup service remains active/enabled.
Final viewer authentication is still the user's action.

Validation: 392 tests passed, 2 skipped. Added listener regression checks reject
the observed extra wildcard IPv6 socket, absent listeners and wrong interfaces.

## App Lab desktop autostart disabled

The user confirmed a working VNC desktop and requested that App Lab no longer
open automatically. A per-user override at
`/home/arduino/.config/autostart/ArduinoAppLab.desktop` sets `Hidden=true`,
leaving the vendor entry under `/etc/xdg/autostart` intact. The vendor's invalid
`Version=0.11.0` and deprecated `Encoding` metadata were omitted from the user
override so desktop-file validation passes. The installed XDG autostart
generator produced no App Lab unit in a private verification directory after
the override; the user manager was reloaded. The current GUI was not closed.
Torque, persistent display and direct VNC services all remain active. No
Arduino application start/stop, MCU flash or boot-default change was made.
