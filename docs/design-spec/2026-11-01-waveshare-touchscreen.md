# Enable touch on the Waveshare 2.8-inch DSI display

**Date:** 2026-11-01, America/Los_Angeles

**Status:** Temporary single-finger bring-up, landscape alignment and ordinary
X11/libinput/SDL application input have passed user-run trials. The final run
matched six raw contacts with six SDL contacts, with clean release and cleanup.
Permanent installation/startup, sustained use, power recovery and multitouch
remain pending. This document does not authorize permanent driver activation,
boot changes, reboot or physical rewiring.

**Follow-up:** The [November 6 experiment preflight](../journal/2026-11-06-waveshare-touch-preflight.md)
found polling support in the installed Goodix module. The user then ran the
bounded identity probe successfully: product 911 at `0x14`, with a 480×640,
five-contact configuration. A separate CCI-compatible polling driver subsequently
delivered eight downs/eight releases, movement and zero reported transport errors
in a bounded trial. A subsequent fullscreen visual trial passed five targets
and continuous drag/release with both normalized axes inverted, without swapping
them. The helper removed the driver afterward and installed no desktop calibration.
The final v4 trial also passed the normal desktop input path, including first-touch
readiness and matching raw/SDL counts. Touch remains disabled between diagnostics.

## Goal and scope

Make the attached Waveshare `2.8inch DSI LCD` usable as a touchscreen on the UNO Q
while preserving the working image, desktop, VNC, Torque and resident MCU app.
Start with reliable single-finger input; validate multitouch separately.

Waveshare advertises capacitive touch with up to five contacts, using I²C for
touch and DSI for image output. Its documented Raspberry Pi support does not
establish UNO Q compatibility. Both paths belong to the Qualcomm/Linux processor;
touch does not require replacing the MCU sketch or modifying libfx.

This extends the [original display bring-up plan](2026-10-26-compact-dsi-bring-up.md).
Working display output is an existing baseline, not evidence that touch works.

## Verified current state

Initial read-only board/source inspection found (historical; see follow-up above):

| Component | Observation | Meaning |
|---|---|---|
| Panel | Purchased Waveshare 2.8-inch DSI model, SKU 22028; working image | Preserve the current display configuration |
| Image controller | Bound I²C client `0-0045`, name `2.8inch-panel` | Display control path is operational |
| Touch node | `/soc@0/cci@5c1b000/i2c-bus@0/goodix@14` exists in the live device tree | A touch configuration was staged during image bring-up |
| Compatible/address | `goodix,gt911`, address `0x14` | This is the configured identity; the controller's actual product ID was not read in this inspection |
| Touch status | `disabled` | Linux is deliberately not instantiating this touch client |
| Coordinate properties | Size 480×640; source overlay includes inverted-Y and swapped-X/Y | Starting configuration, not accepted calibration |
| Interrupt/reset | No `interrupts`, `interrupt-parent`, `irq-gpios` or `reset-gpios` in the live node | Enabling the node alone is not an established solution |
| Kernel driver | `goodix_ts.ko` installed for `7.0.0-g122c2c22d838`, including a GT911 alias | A driver candidate exists; binding and reporting still need validation |
| Input subsystem | No touchscreen in `/proc/bus/input/devices` | No current touch events are available to the desktop/apps |

The [source overlay](../../projects/waveshare-2-8-dsi/waveshare-2-8-unoq.dts)
explicitly leaves touch disabled for the initial image gate. The original
480×640 portrait panel is currently used with a landscape desktop; the orientation
must be rechecked before testing rather than assumed from a previous session.

Earlier Goodix reads at `0x14` and `0x5d` returned `ENXIO` before the display path
was working. Those historical results do not establish the current controller
address, a defective touch panel or a permanent wiring failure. No new bus scan,
controller reset, module load or I²C transaction was performed for this spec.

## Implementation approach

### 1. Freeze the working baseline and establish controller communication

Record the running kernel/module identities, active DTB/overlays and their hashes,
desktop orientation, input inventory, Torque/controller readiness and boot
selection. Preserve the current working display artifacts and a verified restore
procedure before preparing anything that could affect boot or the shared bus.

After separate authorization, establish whether the touch controller responds
after normal panel initialization. Use narrowly bounded, documented product-ID
reads where appropriate. Discover the Linux adapter by its device-tree identity;
do not equate a physical I²C label with a Linux bus number. Avoid bus-wide scans,
forced access to a bound device or speculative reset/power-register writes.

### 2. Resolve interrupt/reset and reporting requirements

Inspect the exact installed-kernel Goodix implementation and the manufacturer's
reference integration. Establish how this panel's ribbon/controller supplies
interrupt and reset behavior, including any dependency on panel initialization.
The current 15-pin DSI pinout exposes I²C but does not document dedicated IRQ/reset
wires, and the live node supplies neither GPIO.

Prefer the existing kernel Goodix/input stack if its supported configuration is
sufficient. If it requires an unavailable interrupt, evaluate bounded polling
support for this integration. Polling is a candidate, not an already implemented
feature or a reason to claim that changing `status` to `okay` will work.

Any required driver adaptation must target the exact running kernel, preserve
contact/release semantics and use a measured polling rate. Define startup ordering,
timeouts and cleanup, including how polling stops during power transitions.
Avoid competing readers or a permanent userspace input service as an unreviewed
workaround. Preserve licensing/notices for reused kernel code.

### 3. Produce a separate trial configuration

Prepare the smallest touch-only device-tree/driver difference. Preserve image
timings, DSI graph, backlight behavior, current controller firmware and other
peripherals. Review the final tree diff and module compatibility before use.

Use the existing guarded [display recovery procedures](../../projects/waveshare-2-8-dsi/BOOT-AND-VNC.md)
and their referenced recovery artifacts as a starting point; verify they still
apply to the current board state. Prefer a controlled trial boot with rollback
over replacing the persistent configuration immediately. Persistent DT changes
will likely require a reboot, but the activation procedure must establish this
for the actual approach. Do not reboot during active work to make the trial fit.

### 4. Align desktop coordinates and application behavior

Once raw contacts work, map them to the actual display orientation. Establish
the raw axis ranges and transformations first; avoid applying rotation twice in
device tree, desktop calibration and application code. Verify portrait/landscape
changes deliberately rather than assuming the display rotation rotates touch.

Expose a normal Linux touchscreen input device for desktop/application consumers.
Verify desktop tapping/dragging separately from pygame-ce/Raylib event handling;
successful driver input does not establish every framework's touch semantics.
Retain keypad controls and the local **0 exit** convention where relevant.

## Acceptance gates

| Gate | Required evidence |
|---|---|
| Controller identity | Repeatable bounded communication with a documented product identity/address, without disrupting the working image |
| Driver/input registration | Correct driver binding and touchscreen event node; no persistent probe failures or retry flood |
| Single contact | Person taps center and four corners; recorded coordinates match expected positions |
| Drag and release | Continuous movement, correct release, no phantom contacts or stuck pressed state after lift |
| Rotation/calibration | Contacts align across the current landscape display; no mirrored/swapped axes or double rotation |
| Multitouch | Separately test two contacts, then up to the advertised five if supported; IDs remain distinct and release correctly |
| Useful applications | Desktop interactions and a finite app test behave correctly; keypad input still works |
| Power/startup | Controlled warm/cold starts and any supported display sleep/wake recover image and input; no stuck contact after resume |
| Regression/recovery | Working display, SSH/VNC, Torque and MCU app recover; boot defaults/settings are preserved or explicitly restored |

Software registration, event readback and a person's observation are separate
evidence. Do not claim physical acceptance from an input node or driver bind.
Keep diagnostic capture finite and project-scoped; do not store global input
streams or add agent approval/cancellation bindings through touch.

## Activation boundary and open questions

Kernel/module, device-tree, boot and service changes are outside the routine
Torque Linux application updater grant. Administrator activation and any trial
reboot need their own authorization. This proposal changes no installed files,
services, permissions, boot defaults, firmware or physical connections.

The identity probe subsequently confirmed product **911** at **0x14**, reporting
480×640 and five contacts. Installed binary review confirmed CCI's 12-byte read
limit and an unchunked Goodix read helper. A separate chunked-read polling trial
driver compiled against the exact running kernel and subsequently passed a
user-run temporary input/capture trial. Its client and module were removed and
the protected baseline was preserved. See the
[experiment journal](../journal/2026-11-06-waveshare-touch-preflight.md).

The visual target/drag test passed with mapping `u=1-x/479`, `v=1-y/639`. The v4
trial then passed ordinary X11/libinput/SDL FINGER delivery with no raw coordinate
injection. Its five targets and drag/release passed, and raw/SDL downs and ups
matched six each. This accepts the single-finger prototype in the observed
640×480 landscape setup, not every application's event semantics or long-term use.

The next milestone is preparing a reviewed always-on installation: driver
lifecycle/recovery, one persistent calibration location, startup ordering after
panel initialization, rollback and verification. The current diagnostic module's
90-second deadline is unsuitable for everyday use and has not been removed.

The user subsequently authorized that work. A separate always-on candidate is
now built and staged, with kernel-side inversion, bounded recovery, an isolated
touch service, a two-minute activation check and rollback. It is **not yet
activated**; see the [package journal](../journal/2026-11-07-touch-always-on-package.md).
The accepted diagnostic remains unchanged as evidence/recovery tooling.

The existing panel initialization was sufficient for polling. Reset, power and
startup ordering across cold starts remain untested. Stable multitouch and
recovery are also open. Permanent enablement and boot persistence require
subsequent acceptance and their own authorized scope.

## References

- [Waveshare product specifications](https://www.waveshare.com/2.8inch-dsi-lcd.htm)
- [Waveshare wiring and setup wiki](https://www.waveshare.com/wiki/2.8inch_DSI_LCD)
- [Original display plan](2026-10-26-compact-dsi-bring-up.md)
- [Arrival, image bring-up and historical diagnostics](../journal/2026-10-30-waveshare-arrival-and-baseline.md)
- [Display project and source](../../projects/waveshare-2-8-dsi/README.md)
