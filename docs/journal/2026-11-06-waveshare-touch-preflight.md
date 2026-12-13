# Start isolated Waveshare touch experiments

**Date:** 2026-11-06, America/Los_Angeles; board timestamps are November 7 UTC.

**Status:** Controller identity/config-header probe passed after the user ran it
with sudo. Transport compatibility review follows; touch was not enabled.

The user requested beginning experiments while another agent works on a separate
live-voice/UI application. The task was kept in a new
`projects/waveshare-touch-2026-11-06/` folder plus a dedicated test file. Existing
display/runtime sources and the other agent's working changes were preserved.

At inspection, Torque was idle/ready on `0.2.0-fb7e73a14acb`, with no device owner,
approval or maintenance operation. No competing I2C/module/display diagnostic
process was observed. This initial metadata phase opens no audio/input endpoint
and changes no kernel driver, service, boot selection, permissions or MCU program.

## Findings

- Running kernel remains `7.0.0-g122c2c22d838`.
- Adapter 0 maps to `/soc@0/cci@5c1b000/i2c-bus@0`; it was discovered by tree
  identity, not assumed from a connector label.
- The display controller remains bound as `ws_touchscreen` at `0-0045`.
- The GT911-compatible touch node remains disabled; no I2C clients exist at
  the reviewed touch addresses `0x14` and `0x5d`.
- The installed `goodix_ts.ko` binary contains the polling callback and generic
  input-poller API references. Upstream Linux 7.0 selects polling when no IRQ is
  provided. This is promising evidence that a new polling implementation may
  be unnecessary; actual vendor behavior remains untested.
- Upstream CCI's 12-byte read limit and Goodix's larger config/multicontact
  reads require review before enabling a device. The first probe stays below
  that limit; working polling symbols alone do not establish a working driver.
- The normal SSH account lacks access to `/dev/i2c-0`. Existing unattended
  runtime privileges do not grant direct I2C access; no groups or sudo policy
  were changed to work around this.

## Prepared experiment

The standalone probe defaults to metadata-only preflight. Its explicit
`--identify` operation permits at most two four-byte product-ID reads and one
eight-byte configuration-header read, with fixed register-pointer messages,
timeouts, no force flag and no scanning/retry loop. It refuses changed/busy
state, an instantiated touch client, or a changed working panel binding. It
checks protected files and daemon/MCU identities afterward and flags concurrent
changes rather than attempting rollback or cancelling work.

The staged local/board probe hashes match:
`4f775dbb1c54bf325b4aa36d4f2669790bd18b14ec2fbd577bddd5b877ce6061`.
The current Goodix module hash is
`4ea464546479a779ef7af57a9fc7e3643812e62c34b06d81f24470ac8b41f1e0`.
The actual preflight reports `bus_opened: false`, no device owner, disabled touch,
and all three polling symbols. MCU boot ID was `553905399`, daemon epoch
`b16a344d6912435b8e0a5ba0d7c62835`. Protected-file hashes were captured.

All 11 focused tests passed. The required full suite passed **498 tests with
15 skips**. No physical ID, touch coordinate, contact release or multitouch
acceptance is claimed from these software tests.

The next step is the user's bounded administrator probe in their own SSH terminal,
documented in the [experiment README](../../projects/waveshare-touch-2026-11-06/README.md).
No reboot, display reset or driver activation is part of that command. Any
subsequent input registration/system-level trial needs its own coordinated scope.

## User-run identity probe passed

The user supplied the JSON output of `probe.py --identify` run with sudo. It
reported a successful four-byte ID read at `0x14`: `39 31 31 00`, product **911**.
The eight-byte config header was `5d e0 01 80 02 05 3d 20`, giving configuration
version **93**, size **480×640** and **five contacts**. The alternative address
was not used. Elapsed transfer time was about **11.9 ms**.

The probe reported `baseline_preserved: true`. Touch remained disabled with no
touch client instantiated, the working panel remained bound, and protected
hashes were identical. Release `0.2.0-fb7e73a14acb`, epoch
`2aab23816bc3484fac2d6b90661de0e5` and MCU boot ID `239017785` matched before and
after this probe. They differ from the earlier preflight because the user rebooted
between stages; the comparison is within each individual experiment.

This establishes actual GT911 communication and its reported configuration. It
does not establish usable input, five simultaneous physical contacts, coordinate
alignment or correct release handling. The user's pasted stdout is the source;
a selected-field summary is retained as
`projects/waveshare-touch-2026-11-06/evidence/identity-user-report.json`.

## Installed-driver transport review

Read-only review used the existing private binutils tools and installed kernel
headers. The Goodix module's `goodix_i2c_read` disassembly passes the caller's
length directly to one two-message `i2c_transfer`, with no chunking loop. CCI's
`cci_v2_data` rodata encodes max-write 11/max-read 12, interpreted using the
installed adapter-quirks layout and upstream CCI structure.

Upstream Goodix uses larger configuration/multicontact reads, so the polling
support does not by itself resolve transport compatibility. The next candidate
should split necessary reads into CCI-supported lengths before a temporary
registration trial. No oversized read failure or driver-binding failure was
provoked on the live bus during this review, and no driver, system or boot
configuration was changed.

## Separate CCI-compatible polling driver compiled

Following the user's “go”, prepared a dedicated GPL-2.0-only GT911 diagnostic
derived from the Linux 7.0 Goodix protocol and MT reporting. A small dedicated
driver keeps firmware, GPIO/reset, regulator and power-management operations
out of this experiment. It splits reads into at most 12 bytes, with incrementing
register addresses. Only ready-report acknowledgement (zero at `0x814e`) is
permitted as a value write. The unique manual I2C ID has no OF/ACPI aliases.

Compiled as `arduino` in the touch project using existing private build tools
and the exact running kernel's headers. No OS packages were installed and no
existing panel sources/tools were modified. `torque_goodix_trial.ko` is 79,904
bytes, ARM64, with matching vermagic and no external module dependencies.
Actual build log/receipt and metadata-only preflight are retained in the
[experiment evidence](../../projects/waveshare-touch-2026-11-06/evidence/).

Post-build preflight still reports the working `ws_touchscreen` panel, disabled
touch, no touch clients and neither Goodix module loaded. Release, epoch and MCU
boot ID remain `0.2.0-fb7e73a14acb`, `2aab23816bc3484fac2d6b90661de0e5` and
`239017785`. Protected hashes were captured again for the live trial's
within-run before/after comparison.
The kernel already reports taint value 4096; any additional taint from an external
trial module will be reported separately and can persist after unloading.

The separate root helper verifies reviewed file hashes, registers just its
temporary client, validates/grabs only its own input fd, and prompts six finite
single-finger phases. Cleanup deletes the owned client before releasing the
evdev grab and unloads only the module it loaded. Existing/replaced clients are
left alone. It stops its own capture when other Torque work begins. Driver bus
activity also stops after 90 seconds or five failed report/transport attempts.
This does not replace normal cleanup after an uncatchable process kill.

All **512 repository tests passed, 15 skipped**. The actual C protocol header
was exercised with a fake transport for chunk boundaries, advancing pointers,
early transfer errors and malformed packets. Python tests cover the event
decoder, resource ownership/removal order, integrity checks and non-mutating
default. Build and software checks do not establish successful live binding,
physical touch or calibration.

No driver has been loaded and no live touch has been captured at this stage.
`sudo -n /usr/bin/true` confirmed that this SSH connection needs administrator
authentication; the normal unattended runtime grant does not cover kernel-driver
trials. The reviewed, staged 30-second command is in the
[README](../../projects/waveshare-touch-2026-11-06/README.md#prepared-next-step-30-second-physical-input-trial)
for the user's private SSH terminal. No reboot is required. Boot persistence
and desktop calibration are not part of this bounded diagnostic.

## User-run physical input trial passed

The user ran the staged 30-second trial with sudo and supplied its successful
`RESULT:` line. Retrieved the complete original report from the board as
[`evidence/live-trial.json`](../../projects/waveshare-touch-2026-11-06/evidence/live-trial.json).
This is the full report, unlike the earlier selected-field ID-probe summary.
The corresponding derived analysis includes its SHA-256 for provenance.

The capture lasted **30.808 seconds**, with **42 evdev frames, eight downs and
eight releases**. Maximum simultaneous contacts was one; no contact remained
active at the end. There were no dropped reports or partial event bytes. The
drag phase supplied 27 position samples. Driver counters were **1,240 polls,
147 reports, zero errors and zero acknowledgement errors**, with no halt.
Unchanged reports can produce no evdev state-change frame; these counters are
not a measured display frame rate or end-to-end touch latency.

No trial or cleanup errors occurred. The helper removed its input client and
module. Protected-file hashes, panel binding, disabled touch node, release,
daemon epoch and MCU boot ID were unchanged within the run. Kernel taint stayed
4096. The running display/MCU application was not replaced, rebooted or reset.
This validates temporary registration and basic single-contact reporting/release
in this trial, not persistence, multitouch, long-term behavior or app integration.

Read-only XRandR inspection after the trial confirmed **DSI-1, 640×480, left
rotation**, using the native 480×640 mode. Timed physical targets produced native
median coordinates: top-left `(474,552)`, top-right `(11,595)`, bottom-right
`(14,22.5)`, bottom-left `(471,27.5)`, center `(233,337)`.

Assuming the user followed those target prompts, both raw axes run opposite to
the displayed axes. Comparing all eight normalized swap/inversion combinations
favors **invert X and Y, no swap**: `u=1-x/479`, `v=1-y/639`. The corner mean
squared normalized distance is 0.00703 for that candidate versus 0.86541 for the
next combination. These scores compare orientation hypotheses; they do not
prove pixel alignment. The top-edge taps were inset and no visual target was
rendered, so no scale/offset calibration is accepted or installed.

The next step is a temporary visual target/drag check of this mapping, followed
by separate desktop/app acceptance. Permanent enablement and boot startup remain
pending. The original diagnostic intentionally leaves touch disabled after cleanup.

## Fullscreen alignment diagnostic prepared

Prepared `visual.py` (pure mapping/gesture model plus unprivileged pygame
renderer) and `visual_bridge.py` (finite standard-I/O bridge). The existing
root trial helper now has an explicit `--visual` mode; default invocation still
performs metadata preflight without opening screen/input or loading a module.
Build receipts cover the new source files. The successful kernel module is
unchanged, with SHA-256
`0ea1c78201a352d989a675cf3dab2a87176cd78f4a7fad608c9d5f1e40829799`.

The next operator trial uses five visible tap targets followed by a marked
single-finger drag/release. The candidate inversion affects only the test's
marker and scoring. It writes no desktop calibration or persistence settings.
Graphics launch is explicitly `runuser -u arduino` using the already present
pygame-ce 2.5.8 project environment. The helper checks the UI's UID, X11 backend
and 640×480 size, then rechecks the board before opening its temporary client.
Only the helper reads/grabs the new touch evdev node. Numeric 0/keypad 0/Escape
close the focused test window; normal SSH Ctrl-C triggers resource cleanup.

Rendered and visually inspected the offscreen preview on the board without
opening the real display or touch input. The actual fullscreen/runuser path has
not yet been run, nor has physical alignment been accepted. The live step needs
the user's sudo authentication and their target/drag interaction. The finite
60-second command is documented in the experiment README; no reboot is required.

All **522 repository tests passed with 15 skips**, including ten new model/pipe
tests. The previous per-SYN_REPORT decoder now optionally delivers each complete
frame to the model, including a release in the same read batch. This avoids
losing gestures by inspecting only the final state of a batch. Source hashes
were checked against the board's updated build receipt, and post-stage metadata
preflight still reports disabled touch, no touch client/module, and the working
panel binding. No persistent/system/MCU change was made during preparation.

## User-run fullscreen alignment and drag passed

The user ran the visual trial and supplied its successful `RESULT:` line.
Retrieved the complete original
[`visual-trial.json`](../../projects/waveshare-touch-2026-11-06/evidence/visual-trial.json)
and recorded a source-hashed analysis beside it. The test finished early after
success, in **12.822 seconds**, rather than waiting for its 60-second limit.

All five targets passed. Accepted tap distances from their rendered target
centers were **11.90, 21.34, 3.41, 14.72 and 15.08 pixels** at the 28-pixel
threshold. These distances include physical finger placement and do not isolate
sensor calibration error. One initial bottom-right attempt at 35.28 pixels was
correctly rejected; its retry passed. The final drag supplied **42 position
samples across all nine path bins**, with start/end distances **12.47/15.62
pixels**, maximum step **50.72 pixels**, and a release. No contact remained down.

The capture had **56 evdev frames, seven downs, seven releases**, no dropped
reports and no partial event bytes. Maximum simultaneous contacts was one.
Driver counters were **520 polls, 148 reports, zero errors and zero acknowledgement
errors**, not halted. The UI handshake confirmed **UID 1000, X11, 640×480**;
the actual unprivileged fullscreen/runuser path now has successful live evidence.

No trial/cleanup errors occurred. The helper removed its temporary client/module;
protected hashes, release/daemon/MCU identities and display binding were preserved.
Kernel taint remained 4096. A fresh metadata-only preflight after report retrieval
matched that cleanup state and the protected baseline. No display configuration,
desktop calibration, service, boot or MCU change was made by this diagnostic.

Both normalized axis inversions, without a swap, are now accepted for practical
alignment **inside the raw-evdev diagnostic** at this landscape orientation.
The helper grabs evdev and feeds mapped coordinates to the renderer; normal
desktop/SDL touch delivery and libinput/X11 calibration have not been tested.
Next, prepare a temporary fullscreen check using that ordinary input path and
inspect its actual properties before choosing where the single transform belongs.
Persistent startup, recovery and multitouch remain separate later work. Touch
is currently disabled after the intended diagnostic cleanup.

## Ordinary desktop-input trial prepared

Following the user's “next”, added an explicit `--desktop` trial using normal
X11/libinput/SDL finger delivery. It retains the successful temporary driver;
the raw evdev fd is an observer during the active UI phase and never feeds
coordinates into this test's renderer. The existing direct-evdev visual mode
remains a separate diagnostic. Source/resource hashes are frozen in the updated
build receipt, and the kernel module hash is unchanged.

The board had no installed `xinput`. Extracted Debian trixie ARM64 package
`1.6.4-1+b2` under the project without installing an OS package. Its 51,776-byte
archive matched cached repository SHA-256
`0e3191d88c407888c85f5ce51dbb7102dc77564041f48da27d1e635c7874f6ac`;
the executable hash is
`4b5a38570075530c3b79f3b55c766af70761c22fc7b3e5da31802a6de8899be7`.
The ordinary user successfully ran its help and read-only device list. No touch
was present in that inventory. No OS package installation, apt index update,
permission, service, boot or MCU change was made.

The user-mode renderer binds only the uniquely named new touch device whose
XInput Device Node matches the helper-owned event node. It captures both X11
and libinput matrices, disables that device, sets libinput calibration to identity
and the X11 matrix to the previously validated two-axis inversion, and verifies
readback. It refuses missing/mismatched properties and initially disabled or
replaced devices. This modifies only the new ephemeral instance, not any existing
keyboard, mouse or saved desktop settings.

After the helper checks for lifted fingers and releases its exclusive grab, the
focused fullscreen UI enables the device and scores only SDL FINGER events.
There is no second application transform or mouse/VNC scoring. Five targets
and drag/release must pass, and SDL down/up counts must match the raw observer
with no held contact or driver error. Other Torque work ends only this trial;
status reads are asynchronous to keep cleanup responsive.

On completion, exit or focus loss the UI disables its own touch device and stays
open. Cleanup regrabs evdev, restores the saved matrices while the new device
remains disabled, removes the client/module and then closes the window. Failures
are reported; no forced module removal or persistent input configuration occurs.
The kernel's independent 90-second limit remains a bus-activity bound.

All **533 repository tests passed, 15 skipped**. Two on-device headless SDL/IPC
checks also passed for synthetic targets/drag and numeric-0 exit. They use a
fake XInput object, dummy video and posted events, so are explicitly not
physical/real-desktop evidence. The resulting pass-frame image was saved for QA.
The actual physical desktop trial remains pending private sudo authentication
and user interaction, with a finite 60-second command in the
[experiment README](../../projects/waveshare-touch-2026-11-06/README.md#prepared-desktop-input-check-next-operator-step).
No reboot is required. Startup persistence and reboot/recovery validation remain
later work after the ordinary desktop input result.

## Desktop setup failed before activation; ordering corrected

The first user-run desktop attempt failed before READY. `XInput.configure`
wrote `libinput Calibration Matrix` after disabling the device; the X server
returned `BadMatch`. The complete original report is preserved as
`evidence/desktop-trial-badmatch.json`. It reports no cleanup errors, successful
temporary client/module removal and a preserved protected baseline. A fresh
metadata check confirmed disabled touch, no touch client/module and the working
panel. No physical SDL input was captured in this attempt.

Installed versions are xf86-input-libinput **1.5.0-1**, libinput **1.28.1-1** and
libXi **1.8.2-1**. In the matching Debian primary source,
`xf86libinput_check_device` rejects driver property changes on a disabled device,
and `LibinputSetPropertyCalibration` returns `BadMatch` for that refusal.
xinput 1.6.4's `set_prop` already selects 32-bit format for `--type=float`, ruling
out the format option as the identified cause. Source URLs/hashes and the
diagnosis are saved in `evidence/desktop-badmatch-analysis.json`.

The corrected trial removes the unnecessary libinput write. It requires an
already-identity libinput matrix, leaves it untouched, and applies/restores only
the X11 CTM. A non-identity baseline is refused with its property snapshot for
review. Cleanup restores only the saved X11 matrix and verifies the libinput
value is unchanged, without re-enabling the device for a driver property write.
The kernel module is unchanged.

Setup errors now send the exact operation/reason and before-properties to the
root report while leaving the UI available for cleanup. Previously, its generic
“renderer disconnected” error obscured the useful context. Regression tests
model disabled-property rejection, non-identity refusal and structured errors.
All **536 repository tests passed, 15 skipped**. Three on-board headless SDL/IPC
cases passed for synthetic targets/drag, numeric-0 exit and setup-error cleanup;
they do not establish physical desktop delivery.

The corrected source receipt and preflight are
`evidence/desktop-v2-build-receipt.json` and `evidence/desktop-v2-preflight.json`;
the headless report is `evidence/desktop-v2-headless-check.json`. The user retry
writes `desktop-trial-v2.json` to preserve the failed attempt. No OS package,
service, boot or MCU change was made, and no reboot is required. Desktop/SDL
acceptance and startup persistence remain pending.

Primary sources:

- [xf86-input-libinput 1.5.0](https://sources.debian.org/src/xserver-xorg-input-libinput/1.5.0-1/src/xf86libinput.c/)
- [xinput 1.6.4 property handling](https://sources.debian.org/src/xinput/1.6.4-1/src/property.c/)

## v2 delivered desktop gestures but missed one initial contact

Retrieved the full original `evidence/desktop-trial-v2.json`. Normal desktop SDL
delivery succeeded for all five targets and the final drag/release. Accepted tap
distances were 12.44, 24.23, 14.25, 10.78 and 5.49 pixels; the drag had 59 model
samples across nine bins with start/end distances 13.21/23.88 pixels. SDL saw
**six downs, six ups and 57 motions**, with no active finger at the end.

The raw observer recorded **seven downs and seven releases**, no dropped events
and no held contact. Its first-target samples contain tracking IDs 0 and 1;
later targets/drag contain IDs 2–6. Driver counters were 618 polls, 176 reports,
zero transport/acknowledgement errors and no halt. XInput restoration verified
identity CTM/calibration with the ephemeral device disabled. Module/client removal
and protected baseline preservation passed; fresh metadata matched that state.

The count gate correctly retained **`desktop_input_passed: false`**. This is
positive evidence for ordinary desktop mapping/gestures, with first-contact
delivery unresolved; it is not full acceptance. The original report is unchanged.
The source-hashed summary is `evidence/desktop-v2-count-analysis.json`.

Reviewed matching SDL **2.32.10** X11 and touch sources. `X11_InitXinput2Multitouch`
populates the touch registry at video initialization. The hierarchy handler does
not register added touch devices. For an unknown ID, `SDL_GetTouch` invokes
ResetTouch but still returns NULL to that caller; `SDL_SendTouch` then returns
without delivering the contact. This launcher starts SDL before creating touch.
Its old ungrab-before-enable sequence also exposed an early input window. These
code paths explain how an initial raw contact can be absent from SDL, consistent
with the first-target discrepancy. v2 had no contact timestamps to distinguish
the exact enable timing, so that timing is not asserted from its report.

The new sequence holds evdev grabbed through XInput enable and explicit SDL
readiness. pygame's public `get_num_fingers` query refreshes an unknown matched
XI2 ID without a physical/synthetic contact. The binding can raise on that first
query, as verified in a dummy-backend check. The code clears the SDL error and
accepts the refresh only if the exact ID appears in enumeration and a second
known-ID query confirms zero active fingers. Missing registration or a held finger
refuses READY. Only after acknowledgement and a raw idle check is evdev released.
The waiting UI hides tap targets. The count gate and target tolerance are unchanged.

Added bounded raw/SDL contact receipts for future ordering diagnostics and an
exact-ID filter on SDL input. Raw kernel timestamps and monotonic receipt times
are labeled separately; this is not a touch-latency measurement. Only the helper's
new touch node is read. No keys, global input stream or microphone are captured.

All **544 repository tests passed, 15 skipped**, including registry refresh/error,
missing/held-device refusal, activation ordering, device-ID and ledger bounds.
Three on-board headless SDL/IPC cases passed. The actual v3 first-touch result is
pending. Its receipt/preflight/headless artifacts use `desktop-v3-*`, and the retry
output is `desktop-trial-v3.json`. The kernel module is unchanged; no service,
boot, OS-package or MCU change was made, and no reboot is required.

Primary SDL sources:

- [SDL 2.32.10 X11 input](https://github.com/libsdl-org/SDL/blob/release-2.32.10/src/video/x11/SDL_x11xinput2.c)
- [SDL 2.32.10 touch registry](https://github.com/libsdl-org/SDL/blob/release-2.32.10/src/events/SDL_touch.c)

## 2026-11-07: v3 idle check failed; pygame zero-count handling corrected

The user-run v3 trial stopped before READY with `Desktop arm failed:` and an
empty message. The complete `evidence/desktop-trial-v3.json` shows successful
temporary XInput configuration followed by an arm-stage exception. The original
X11 matrix and unchanged libinput calibration restored to identity; temporary
client/module removal and protected baseline preservation passed. A fresh
metadata-only check confirmed disabled touch and the working panel binding.

Reviewed the exact pygame-ce **2.5.8** C binding at `src_c/_sdl2/touch.c`.
`pg_touch_num_fingers` raises `pygame.error` whenever SDL's finger count is zero,
including a valid idle device. With an empty SDL error string, that exception
has no message. The v3 readiness check cleared SDL errors, then called this
function on the registered zero-finger device, explaining the empty arm failure.
The source URL/hash and failed-report hash are in
`evidence/desktop-v3-idle-analysis.json`.

The revised check verifies the exact registered XI2 ID, then uses
`get_finger(known_id,0) is None` for idle. The binding returns None from that
lookup without turning the valid empty finger list into an exception. A count
query remains only for unknown-ID registry refresh. The helper never interprets
an arbitrary empty exception as zero: missing IDs, nonempty finger lists and
idle-probe exceptions all refuse readiness. The raw lifted-state check and the
strict raw/SDL contact-count comparison remain intact. No pygame/SDL binary was
patched or upgraded.

Added method/type context to empty errors. Setup error packets also include
the exception type and current SDL error field. Tests reproduce the zero-count
binding behavior and reject an empty exception from the finger lookup itself.
All **546 repository tests passed, 15 skipped**. Three on-board headless SDL/IPC
cases passed using a fake API that raises on zero count. An additional real-
pygame dummy-video check confirms that an unregistered ID is still refused even
though its finger lookup returns None. These checks do not establish a real v4
touch result.

Corrected receipts/preflight/headless evidence use `desktop-v4-*`. The original
v3 output is preserved, and the physical retry writes `desktop-trial-v4.json`.
The kernel module is unchanged and remains unloaded after preparation. No OS
package, service, boot selection or MCU program changed; no reboot is required.

Source: [pygame-ce 2.5.8 touch binding](https://github.com/pygame-community/pygame-ce/blob/2.5.8/src_c/_sdl2/touch.c).

## 2026-11-07: v4 real desktop input passed all gates

Retrieved the complete original `evidence/desktop-trial-v4.json` after the user
reported success. The strict live verdicts are **mapping_passed**,
**desktop_input_passed** and **raw_sdl_contact_counts_match**, all true. The
source-hashed analysis is `evidence/desktop-v4-live-analysis.json`.

The **13.180-second** run recorded **90 raw frames**, **six raw downs and six
releases**, and **six SDL downs, six SDL ups and 78 SDL motions**. Both layers
ended with zero active contacts. There were no dropped events, partial event
bytes or driver errors. Counters were **577 polls, 168 reports, zero errors,
zero acknowledgement errors and no halt**. The renderer received ordinary
X11/libinput/SDL FINGER events; no raw-coordinate injection or mouse scoring
was used. All six physical gestures, including the first target, matched.

All five rendered target distances passed at **9.46, 11.50, 7.50, 6.60 and
11.58 pixels**. The final drag had **80 model samples across nine path bins**,
maximum step **22.67 pixels**, start/end distances **5.42/12.37 pixels**, and
a release. These include finger placement and do not measure sensor-only
accuracy or end-to-end latency.

The SDL readiness record began with no touch IDs and ended with the matched
XInput ID **9** registered. It used the public unknown-ID refresh, then the
known-ID finger lookup to confirm idle, with no synthetic contact. This is live
evidence for the corrected startup sequence, and the strict count gate was
retained rather than waived for the previous missing initial contact.

XInput restoration verified identity CTM and unchanged identity libinput matrix
while the ephemeral device was disabled. The helper removed its client/module;
there were no trial or cleanup errors. Protected state was preserved and taint
remained 4096. A fresh read-only preflight matched the reported cleanup/protected
state and confirmed the working panel driver with touch disabled afterward.

**Single-finger proof of concept is now accepted** in the observed landscape
configuration: controller identity, chunked transport/polling, raw reporting,
mapping, real desktop application delivery, first-touch readiness and cleanup.
No always-on installation has been made. The trial module still has its
90-second bus-activity deadline and is not an everyday-use release.

Remaining work is a reviewed production driver lifecycle, persistent calibration
in one place, startup ordering/rollback, reboot/cold-start and longer-use/power
recovery validation. Multitouch and additional application/framework behavior
remain separate acceptance work. No service, boot selection, OS package or MCU
program was changed by this trial.
