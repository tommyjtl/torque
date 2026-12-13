# Waveshare touch experiment — identity and temporary polling trial

**Current status:** v4 passed real single-finger desktop input, five landscape
targets, drag/release and matching six raw/SDL contacts, with zero reported driver
errors and clean restoration/removal. The proof of concept is complete. Touch is
currently disabled between trials. An always-on driver/calibration installation,
startup ordering, reboot/recovery, sustained use and multitouch remain pending.
The existing module is diagnostic and still stops bus activity after 90 seconds.

The user authorized starting touch experiments while another agent works on a
separate live-voice/UI project. This project owns only its new probe/evidence
files and dedicated tests. The existing display sources, active release,
services, device tree and boot selection are not changed by this stage.

## Completed observations

The board is running `7.0.0-g122c2c22d838`. Read-only preflight selected I2C bus 0
by the controller's device-tree identity, confirmed the working panel's
`ws_touchscreen` binding, disabled `goodix@14` node, absent clients at the two
touch addresses, and idle/ready Torque with no owner or approval. No competing
hardware diagnostic was seen in the initial process check. That is an observation,
not an assurance another process cannot start later.

The installed Goodix module has SHA-256
`4ea464546479a779ef7af57a9fc7e3643812e62c34b06d81f24470ac8b41f1e0`
and contains `goodix_ts_work_i2c_poll`, `input_setup_polling` and
`input_set_poll_interval`. Upstream Linux 7.0 configures polling when no IRQ
exists. This narrows the earlier uncertainty; it does not prove the vendor
driver will bind, communicate or deliver usable input on this board.

Upstream CCI permits 12-byte reads, while Goodix uses larger transactions for
some configuration/multicontact data. Its compatibility with the actual vendor
driver needs review before activation; do not assume polling alone solves it.

## Initial identity step (completed; retained for reference)

The normal account cannot open `/dev/i2c-0`, and the password-free sudo grant is
for Torque runtime restart, not I2C probes. In the user's own UNO Q SSH terminal:

```bash
sudo python3 -I ~/torque/projects/waveshare-touch-2026-11-06/probe.py --identify
```

The reviewed probe:

- Rechecks kernel/module identity, disabled/unclaimed touch addresses, panel
  binding and idle/ready Torque before opening the bus.
- Reads four product-ID bytes at register `0x8140`, first at `0x14`; permits
  exactly one attempt at `0x5d` only after a NACK at the first address.
- For a recognized GT911-family ID only, reads eight configuration-header bytes
  at `0x8047` and reports the configured resolution/contact count.
- Uses a two-byte register-pointer write followed by a read. It sends no
  configuration values, reset, calibration, power or status-acknowledgement writes.
- Never uses forced-address access, a bus scan or a retry loop. A timeout or
  permission/busy/unsupported error stops further reads.
- Records before/after protected-file hashes and daemon/MCU identities in its
  JSON output. A concurrent change is flagged for review, not undone.
- Prints results without writing root-owned files. It opens no microphone,
  reads no keys, loads no module and changes no permissions, service or boot file.

Each transfer has a three-second subprocess timeout. At most three transfers
are constructed. The script without `--identify` performs metadata preflight
only and does not open an I2C device. The staged script SHA-256 is:

```text
4f775dbb1c54bf325b4aa36d4f2669790bd18b14ec2fbd577bddd5b877ce6061
```

`evidence/preflight.json` is the actual unprivileged preflight. The identity
reads were subsequently run by the user with sudo and passed: product `911` at
`0x14`, config version 93, 480×640 and five contacts. Only the first address was
needed; the ID/header reads took approximately 11.9 ms. The reported before/after
baseline was preserved, with touch still disabled. The selected-field summary
is `evidence/identity-user-report.json`; it is explicitly derived from the user's
pasted stdout, not a saved original full report. The result does not establish
physical coordinates or contact/release behavior.

Binary review after that result found the installed Goodix read function passes
the entire requested length to one `i2c_transfer` call, without chunking. The
installed CCI module's `cci_v2_data` has max-write 11/max-read 12, consistent with
the installed `i2c_adapter_quirks` layout and upstream CCI structure. The matching
disassembly/rodata captures are retained under `evidence/`. This confirms a
transport constraint to handle; it is not an observed live binding failure,
since no driver was activated.

## Validation and next gate

All 11 focused probe tests pass. The full repository suite passed 498 tests,
with 15 skips in the available environment. Tests exercise bus discovery,
strict transaction construction, finite fallback/error behavior, busy/state
guards and the preflight-only default. Their fake IDs are not physical results.

The controller now responds. Next, prepare and review a CCI-compatible chunked
read path and a bounded temporary input-registration trial, before claiming that
the existing driver can handle configuration/multicontact reads. Driver binding, changes to
device-tree/module/boot settings, reboot and live touch acceptance are separate
from this initial ID/header probe and must be coordinated with other board work.

References:

- [Touch design](../../docs/design-spec/2026-11-01-waveshare-touchscreen.md)
- [Linux 7.0 Goodix driver](https://github.com/torvalds/linux/blob/v7.0/drivers/input/touchscreen/goodix.c)
- [Linux 7.0 CCI driver](https://github.com/torvalds/linux/blob/v7.0/drivers/i2c/busses/i2c-qcom-cci.c)

## Prepared next step: 30-second physical input trial

The user authorized preparation of the separate driver and temporary trial.
`driver/torque_goodix_trial.c` is a small GPL-2.0-only GT911 diagnostic derived
from the upstream Goodix wire format and MT reporting, rather than carrying
the generic driver's firmware/power-management paths into this test. Original
upstream sources and license are kept in `upstream/` for comparison.

The module compiled successfully on the UNO Q as the ordinary `arduino` user,
using the existing private tools/headers without altering them. It is 79,904
bytes, matches kernel `7.0.0-g122c2c22d838`, has no external module dependencies
and exposes only the unique `i2c:torque_gt911_trial` alias. At the compile stage
it had **not been loaded**; the later user-run result is recorded below.
Build log, receipt and metadata-only post-build preflight are under
`evidence/trial-*`. This is a software build result, not a successful bind or
physical touch result.

In the user's UNO Q SSH terminal, with the physical screen within reach:

```bash
sudo python3 -B -I ~/torque/projects/waveshare-touch-2026-11-06/trial.py --trial --seconds 30 > ~/torque/projects/waveshare-touch-2026-11-06/evidence/live-trial.json
```

The shell opens the report file as `arduino`; prompts and the final `RESULT:`
summary remain visible on stderr. If sudo is refused or preflight fails, a
`REFUSED:` explanation is also printed. No password should be shared with the
agent. The verified password-free grant does not cover this driver trial;
`sudo -n /usr/bin/true` required a password on this connection.

Wait for **READY** before touching. Use **one finger**, follow the SSH prompts
for top-left, top-right, bottom-right, bottom-left, center, then a slow drag and
lift. Each phase lasts five seconds. These labels refer to the physical screen
as currently viewed in landscape, while recorded coordinates remain native
480×640. No calibration or desktop mapping is installed by this diagnostic.
The full JSON report retains phase-labeled samples for subsequent mapping
review. A maximum of 40 samples per phase keeps later targets represented.

The trial:

- Rechecks build/source hashes, exact kernel/CCI/stock-Goodix identities, disabled
  DT node, unclaimed addresses, working panel and idle/ready Torque.
- Uses `insmod` on this project's separate module, then registers only the
  unique manual client at `0x14` on the discovered CCI bus. It installs no
  module file, invokes no `depmod`, changes no DT, service, boot file or MCU
  program, and does not unload the installed Goodix driver.
- Reads the ID, full 186-byte configuration, and reports through chunks of at
  most **12 bytes**, advancing the two-byte register pointer each time. It
  rejects a changed ID/geometry/contact count, malformed frames, duplicate IDs,
  pen events and coordinates outside the native display.
- Makes exactly one kind of value write: **zero to `0x814e`**, acknowledging a
  ready touch report. This is the necessary difference from the read-only
  identity probe. There are no firmware, configuration, GPIO, regulator, reset,
  calibration or screen-off writes.
- Polls at 17 ms while input is open. It halts bus activity after five failed
  report/transport attempts or 90 seconds from probe, even if capture disappears.
- Grabs only its new evdev node with `EVIOCGRAB`, before the READY message, to
  keep diagnostic touches out of desktop apps. It opens no keypad, microphone
  or other input device. Keep fingers off the screen before READY.
- Ends its own capture if other Torque work becomes active; it never cancels
  that work. A root `/run/torque-gt911-trial.lock` serializes this diagnostic.
- Deletes its owned client **while the input fd is still grabbed**, then closes
  the fd and unloads only its own module. Changed identities or cleanup errors
  are reported rather than forcing removal. Normal Ctrl-C/TERM/HUP run cleanup;
  SIGKILL/power loss cannot run Python cleanup. The driver's 90-second deadline
  is a bus-activity limit, not automatic module removal.
- Compares protected hashes, display binding, release/daemon/MCU identities
  afterward. Loading an external/unsigned module may add kernel taint bits that
  remain until reboot; that value is reported separately from configuration
  preservation. It does not require reboot for normal cleanup.

A clean diagnostic result needs an input bind, real downs/movement/releases,
no dropped events/driver errors, no stuck contact after lift, successful removal
and preserved protected baseline. Coordinate direction still needs comparison
with the person's target taps. Permanent enablement, desktop calibration,
multitouch acceptance and boot persistence remain later stages.

Validation: **512 repository tests passed, 15 skipped**. The new tests execute
the actual C chunking/packet-decoding header with a native fake transport, and
check fragmented evdev frames, slot/release handling, dropped events, bounded
samples, ownership-safe cleanup, changed build receipts, metadata-only default
and stopping when other work starts. Fake input is not physical evidence.

## User-run single-finger trial passed

The complete board report is `evidence/live-trial.json`; its derived analysis
and source hash are `evidence/live-trial-analysis.json`. In 30.808 seconds it
recorded 42 input frames, eight downs, eight releases, no dropped reports,
one maximum simultaneous contact, no partial event bytes and no active contact
at the end. The drag phase contains 27 position samples. Driver counters were
1,240 polls, 147 reports, zero errors, zero acknowledgement errors, not halted.
Reports need not each produce evdev frames when their state is unchanged.

There were no trial/cleanup errors. The client/module were removed, the protected
baseline was preserved and kernel taint remained 4096. Release/daemon/MCU boot
identities were unchanged. Touch remains disabled outside this temporary trial.
This supports basic physical input and release handling in this run; it does
not accept long-term stability, desktop behavior, multitouch or boot startup.

Current XRandR output is `DSI-1`, 640×480, rotation `left`, from the native
480×640 mode. The timed target labels yielded these native-coordinate medians:

| Physical target | Native x | Native y |
|---|---:|---:|
| Top-left | 474 | 552 |
| Top-right | 11 | 595 |
| Bottom-right | 14 | 22.5 |
| Bottom-left | 471 | 27.5 |
| Center | 233 | 337 |

Assuming the taps followed the prompts, the candidate normalized transform is
`screen_x = 1 - raw_x / 479`, `screen_y = 1 - raw_y / 639`. It reverses both axes
without exchanging them. Of the eight swap/inversion combinations, this best
matches the labeled corners. This inference is specific to the observed
landscape setup: do not add the display's left rotation again without measuring
the combined result. The taps used no rendered alignment targets, and top-edge
samples were inset, so these data do not establish an exact calibration.

Next, validate a temporary visual target/drag test before installing desktop
mapping or persistence. No transform has been applied to the desktop by this
experiment.

## Visual alignment check (completed; command retained for reference)

The fullscreen target/drag test was staged and subsequently passed on the
physical screen; the result is recorded below. Its offscreen preview used the board's existing pygame-ce
2.5.8 environment and inspected at `evidence/visual-preview.png`. The updated
source receipt is `evidence/visual-build-receipt.json`; the kernel module itself
is unchanged from the successful first input trial.

Run in the user's UNO Q SSH terminal with the screen within reach:

```bash
sudo python3 -B -I ~/torque/projects/waveshare-touch-2026-11-06/trial.py --trial --visual --seconds 60 > ~/torque/projects/waveshare-touch-2026-11-06/evidence/visual-trial.json
```

Wait for the SSH **READY** message. Tap each of the five visible targets and
lift; the test advances only after a passing tap is released. A cyan marker
shows where the candidate mapping places the finger. Then press START, drag
slowly along the line to END, and lift. A wrong mapping or missed target stays
on the same step. Press **0**, keypad **0**, or Escape in the focused window to
exit; Ctrl-C in SSH also runs cleanup. The overall limit is 60 seconds. A passed
sequence displays a short confirmation before cleanup.

The helper starts the graphics subprocess through `runuser -u arduino` with the
existing reviewed framework interpreter. It verifies UID 1000, the X11 backend,
and the current 640×480 fullscreen surface before registering touch. The window
opens at the current desktop size; it changes no display mode/rotation. pygame
runs without root, with only standard input/output pipes to the privileged
diagnostic. The root helper imports only the pure model/standard-library bridge;
it does not import pygame or run the rendering code as root.

Touch remains grabbed solely by the helper. Pygame mouse/touch events do not
drive the test, so normal desktop calibration cannot double-transform its
coordinates. The inverted-X/Y mapping is applied only to marker/target
calculations. There is no XInput/udev calibration write or permanent input setup.
The visual result does not yet prove ordinary desktop or framework touch events.

Passing requires five taps starting within 28 pixels of their targets, without
turning a miss into a hit by dragging. The final single-contact drag must start
and end inside its markers, traverse at least seven path bins with at least
eight samples, remain near the line and release. Errors and positions are saved;
this is a practical alignment check, not subpixel calibration. Multi-contact
gestures, dropped events, a disconnected/stalled display or other Torque work
make the trial incomplete. Other work is never cancelled.

The helper removes its client/module before closing the display process. Pipe
EOF, normal cancellation, and the existing module deadline bound failures.
No reboot is needed. A final **`mapping_passed: true`** plus clean input and
cleanup/baseline results supports moving on to separately authorized normal
desktop/app testing, then persistent startup/recovery work.

Validation: all **522 repository tests passed, 15 skipped**. Ten additional
tests cover the candidate transform, target/release/drag criteria, rejection of
multitouch and discontinuous gestures, per-frame delivery, finite pipe messages,
and the ordinary-user graphics launch. At preparation time only the offscreen
rendering had run; the subsequent live result now verifies the fullscreen/user path.

## User-run visual mapping trial passed

`evidence/visual-trial.json` is the complete original board report. The derived
`visual-trial-analysis.json` records its source SHA-256. In **12.822 seconds** the
test passed all five targets plus a continuous drag and release. Accepted target
distances were 3.41–21.34 pixels at the 28-pixel threshold; one 35.28-pixel miss
was rejected before a successful retry. These measurements include human aiming
and are not a sensor-only accuracy benchmark. The drag provided 42 samples,
traversed all nine bins, and released correctly.

There were seven downs and seven releases, no dropped reports, no stuck contact,
no driver/acknowledgement errors, and no cleanup errors. The UI ran as UID 1000
using X11 at 640×480. Protected state was preserved, taint stayed 4096, and the
client/module were removed. Fresh read-only preflight confirmed that state.

The inverted-X/Y transform is verified within this raw-evdev visual diagnostic.
It still writes no desktop calibration and does not prove ordinary desktop/SDL
input delivery. The next step is a temporary fullscreen desktop-input check,
inspecting libinput/X11 properties before applying one transform in the appropriate
place. Touch remains disabled between diagnostics; no startup/persistence change
has been installed.

## Desktop-input check (v4 passed; repeat command retained for regression)

This test uses the normal **kernel → libinput/X11 → SDL FINGER** route. The raw
evdev reader is only an observer; it sends no finger coordinates to the window.
The same five targets and drag/release criteria are used, and **mouse/VNC clicks
cannot score them**. Desktop calibration and startup persistence are still not
accepted until their actual trials pass.

Run on the UNO Q in the user's SSH terminal, with the physical screen in reach:

```bash
sudo python3 -B -I ~/torque/projects/waveshare-touch-2026-11-06/trial.py --trial --desktop --seconds 60 > ~/torque/projects/waveshare-touch-2026-11-06/evidence/desktop-trial-v4.json
```

Wait for **READY**. The fullscreen window says **Desktop touch**. Tap each target
and lift, then drag slowly from START to END and lift. Numeric **0**, keypad
**0**, Escape or SSH Ctrl-C stops the test. The touch driver and mapping are
temporary; no reboot is needed. Paste the final **RESULT:** line for assessment.
After the green pass message, keep fingers lifted until the window closes.

The board has no installed `xinput` package. Debian trixie's ARM64 utility was
downloaded with its cached repository SHA-256/size checked and extracted solely
under this project's ignored `tools/` directory. It was not installed into the
OS, and no package index, service or permissions were changed. Its copyright
files remain in the extraction. `evidence/xinput-private-extraction.json` records
the version, official URL, package hash and executable hash. The build receipt
pins that executable as a resource; graphics/XInput operations run as UID 1000.

Before activation the UI locates exactly one `Torque GT911 trial` XInput device
and requires its **Device Node** to match the helper-owned evdev node. It saves
the current matrices and enabled state. It requires an already-identity libinput
calibration and an initially enabled new device, then temporarily disables it
and sets only the X11 coordinate transform to `[-1,0,1, 0,-1,1, 0,0,1]`, with
readback. It never writes the libinput calibration property. Missing/non-identity
properties or changed identities stop the trial with a saved property snapshot.

With the fullscreen window focused and the exclusive evdev grab still held,
the UI enables its device, queries SDL's registry for the matched XI2 touch ID,
and checks that `get_finger(known_id, 0)` returns None. A count query is used
only to refresh a previously unknown ID; this avoids pygame 2.5.8's zero-count
exception. The helper then rechecks
the raw lifted state and releases its grab before READY. No contact is synthesized
for this registration query, and no warm-up tap is excluded from acceptance.
SDL's finger events drive the visible marker and target model directly, without
another application-side inversion. Mouse-to-touch synthesis is disabled.
Success needs five targets plus drag/release, matching raw/SDL down/up counts,
no active fingers, and healthy driver counters. The report includes the actual
before/configured/restored XInput properties and both event counts.

The UI disables its touch device on completion, exit or focus loss, keeping the
window open for cleanup. The helper regrabs evdev, restores the original X11
matrix, verifies unchanged libinput calibration, and leaves the ephemeral device
disabled before deleting its client/module
before closing the window. The device's properties disappear with it; no
calibration file is saved. Cleanup problems are reported for review rather than
forcing removal. The existing 90-second kernel bus-activity limit remains.
Other Torque work ends this trial; it is never cancelled. Status checks run
asynchronously so they do not block window exit or the touch observer.

Validation: **546 repository tests passed, 15 skipped**. Tests cover matching
node identity, refusal of ambiguous/replaced/disabled devices, single-transform
readback/restoration, SDL release coordinates, no second inversion, raw/SDL
correlation, driver-health checks, disabled-property rejection and useful setup
errors, exact-ID SDL registration, refresh exceptions, held-finger refusal and
arming-before-ungrab ordering. Three on-board headless SDL/IPC checks passed for synthetic targets/drag,
`0` exit and setup-error cleanup, using a fake
XInput object and SDL's dummy video driver. Their JSON and rendered pass frame
are saved as `evidence/desktop-v4-headless-check.json` and
`evidence/desktop-headless-passed.png`. **They use synthetic input and do not
validate real X11/libinput delivery.** The physical desktop trial is pending.

The reviewed kernel module is unchanged. Current preparation receipts and
metadata-only preflight are `evidence/desktop-v4-build-receipt.json` and
`evidence/desktop-v4-preflight.json`. No touch client/module was left enabled during
preparation, and no OS package, boot selection, service or MCU program changed.

References: [Debian xinput manual](https://manpages.debian.org/trixie/xinput/xinput.1.en.html),
[pygame-ce events](https://pyga.me/docs/ref/event.html).

## First desktop attempt: setup ordering fixed

The first desktop attempt failed before READY while the helper wrote
`libinput Calibration Matrix` after disabling its device. The matching
xf86-input-libinput 1.5.0 source rejects driver property changes on a disabled
device with `BadMatch`. xinput 1.6.4's `--type=float` already selects format 32;
adding a format option would not fix this ordering error.

The complete original report is `evidence/desktop-trial-badmatch.json`; source
URLs/hashes and the diagnosis are in `evidence/desktop-badmatch-analysis.json`.
Cleanup removed the client/module and preserved the protected baseline. No
physical desktop input result was obtained from this attempt.

The corrected implementation above checks libinput's identity without writing
it and changes only the X server CTM. Setup errors now report their exact
operation, reason and before-properties while keeping the UI available for
cleanup. That retry used the `v2` output filename; its result is recorded below.
No reboot or kernel change was needed.

## v2 desktop targets passed; first-contact delivery still failed the count gate

The full `evidence/desktop-trial-v2.json` reports five successful SDL targets
and drag/release, with six SDL downs/ups and 57 motions. The raw observer saw
seven downs/ups: two tracking IDs at the first target and one for every later
gesture. There were no driver errors, dropped reports or stuck contacts. X11
properties restored, the client/module were removed and protected state matched.
The original **`desktop_input_passed: false`** verdict is preserved. Full acceptance
was not granted by relaxing the count rule.

Matching SDL 2.32.10 source shows that X11 enumerates touch devices at video init.
For a newly added unknown ID, the first `SDL_GetTouch` refreshes the registry but
returns NULL to its caller. The launcher initialized video before creating touch,
and also released evdev before UI enable/acknowledgement. Either startup path
can omit an initial contact; v2 lacked timestamps to time the enable interval.
The first-target discrepancy is consistent with this startup explanation. Source
URLs/hashes and observed counts are in `evidence/desktop-v2-count-analysis.json`.

v3 keeps evdev grabbed while enabling the device, uses pygame's public finger-
count query to refresh an unknown XI2 ID, and then verifies that exact ID and
zero fingers in SDL. The Python binding may raise during the unknown-ID refresh;
that is accepted only if subsequent enumeration and a clean known-ID query
prove registration. It never accepts an unregistered ID or hidden held finger.
The parent releases its grab only after this acknowledgement and a raw idle check.
The waiting screen shows no tap target until setup is ready.

Both raw and SDL reports now have bounded contact ledgers with monotonic receipt
times; the raw ledger also records the kernel-provided timestamp without claiming
a shared clock or a latency benchmark. Only the newly created touch device is
observed. SDL input must match its configured touch ID. No keyboard/global input
stream is recorded. The physical v3 attempt failed during its idle check as
recorded below; the current operator command above uses v4.

## v3 arming failure: idle zero-count binding behavior

v3 stopped before READY with an empty arm exception. Its complete report is
`evidence/desktop-trial-v3.json`: XInput configured successfully, then restored
its matrices; module/client removal and protected baseline preservation passed.
The source-hashed diagnosis is `evidence/desktop-v3-idle-analysis.json`.

In [pygame-ce 2.5.8's binding](https://github.com/pygame-community/pygame-ce/blob/2.5.8/src_c/_sdl2/touch.c),
`get_num_fingers` raises whenever SDL returns zero, including valid idle zero.
After the SDL error string is cleared, that produces the observed empty error.
The readiness test incorrectly used the count call to verify an idle known ID.

v4 retains the unknown-ID registration query and exact-ID verification, but uses
the binding's supported `get_finger(known_id,0)` lookup to check the idle state.
None is accepted only after registration is verified, and the raw idle check
must also pass before releasing evdev. Missing IDs, held fingers and exceptions
from the idle probe remain failures; blank exceptions are never treated as zero.
The count-matching acceptance gate is unchanged. Error packets now include their
exception type and method context even when the exception text is empty.

The three headless cases now model the binding's zero-count exception. A separate
on-board check using real pygame with dummy video verifies that a nonexistent
touch ID is refused even though its finger lookup returns None; that is recorded
in `evidence/desktop-v4-real-api-negative-check.json`. These are software checks,
not a physical v4 pass by themselves. No library/system upgrade, kernel change or
reboot was needed. The subsequent physical v4 result is recorded below.

## v4 live desktop input passed

The complete original is `evidence/desktop-trial-v4.json`; source-hashed analysis
is `evidence/desktop-v4-live-analysis.json`. In **13.180 seconds**, the run passed
all five targets and drag/release. There were **six raw downs, six raw releases,
six SDL downs and six SDL ups**, with 78 SDL motions and no active contacts at
the end. There were no dropped reports or driver/acknowledgement errors. Raw
coordinates were not fed to the UI; the app used ordinary desktop SDL FINGER
events from the matched touch device.

SDL readiness recorded no touch IDs initially, then registered the matched
device ID 9 through the preflight query without a synthetic touch. The known-ID
finger lookup verified idle before the grab was released. The first physical
target and all later gestures matched the strict count gate; no warm-up touch
was omitted to produce acceptance.

Target distances were 9.46, 11.50, 7.50, 6.60 and 11.58 pixels, including human
placement. Drag validation used 80 model samples across all nine bins, with
start/end distances 5.42/12.37 pixels and a clean release. These are acceptance
observations for one finite run, not a sensor accuracy or latency benchmark.

Original X11/libinput identity matrices restored, the input client/module were
removed, protected state was preserved and kernel taint stayed 4096. Fresh
metadata-only preflight confirmed disabled touch and the working panel binding.
The current touch prototype is accepted for single-finger landscape input.

Next is production packaging and lifecycle work. The diagnostic module's
90-second deadline must be replaced with reviewed continuous operation and
recovery behavior; calibration/startup must persist with an explicit rollback.
Reboot/cold-start, longer-use and power-recovery tests remain. Multitouch and
other applications/frameworks need their own acceptance. No permanent driver,
calibration, service or boot change was installed by this trial.
