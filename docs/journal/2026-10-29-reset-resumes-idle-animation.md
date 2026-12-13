# Resume Heart Pulse after Ctrl-C and reset

**Date:** 2026-10-29, America/Los_Angeles

**Status:** Correction activated; installed and live controller readback passed.

The user observed that Ctrl-C during a Torque turn returned the matrix to the
old single-dot idle display. The validation UNO Q confirmed the cancelled turn,
standby/status mode, no device owner, no reset fault, a stopped binary single-dot
frame and firmware 0.4.0 with the original MCU boot unchanged.

The original status-animation rollout intentionally preserved the earlier
steady-dot reset contract. `Device.reset()` stopped playback, drew and verified
the static standby frame, then set both `state` and `rendered` to `standby`.
The normal renderer therefore skipped Heart Pulse until a later state change
or explicit matrix release. Existing tests enforced that behavior; the gap was
in how reset and animated idle were specified together.

The correction keeps the verified reset checkpoint and clears `rendered`.
After the daemon finishes cancellation/readback and releases maintenance, its
next ordinary rendering tick starts Heart Pulse. Subsequent ticks do not restart
the clip. A retained `--blank` display, failed reset, maintenance or independent
foreground owner still prevents status writes. Foreground cache replacement
continues to invalidate and reload the status clips.

Regression coverage exercises actual reset calls from working and already-idle
states, repeated reset, no writes during maintenance, one cached playback on
resumption, replaced foreground caches, retained blank, readback failure and a
real terminal Ctrl-C returning to chat. The live acceptance helper now waits for
at least two distinct, exact Heart Pulse framebuffers with matching preset,
frame count, index and grayscale format. It rejects the old static dot and a
stalled or incorrect clip. The installer end-to-end idle check uses this helper.

The [CLI reference](../cli.md#reset-managed-outputs),
[status animation contract](../design-spec/2026-10-25-status-animations.md#explicit-reset)
and [reset contract](../design-spec/2026-10-25-model-selection-and-device-reset.md#reset-sequence-and-ownership)
describe the new behavior. This is a Linux coordinator correction; no firmware
change, Arduino app restart, service configuration or boot-default change is
required. Deployment uses only these reviewed changes over the installed runtime
through the unattended updater, preserving the microphone work already installed.

## Validation and activation

- The complete Python suite passed 326 tests on the Mac (two optional skips) and
  UNO Q (four optional/compiler skips). The candidate's installed CLI passed all
  27 model/control tests, including the real terminal Ctrl-C test with a managed
  process, without a model request or real hardware effects from that fixture.
- The reviewed update changed only the coordinator reset marker, reset/idle
  acceptance helpers and their documentation. It was frozen from installed
  `0.2.0-6d9abc9bfb75`; unrelated working-tree changes were excluded. All 18
  installed application modules matched their bundled Python source.
- Unattended transaction `19bcd2d2802a4b61966326c91cb85abc` activated the correction
  as `0.2.0-b628d57ad3ef`. Readiness identified the intended release and a new
  daemon epoch. The updater verified the same MCU boot, service configuration,
  Arduino boot default and user settings. No firmware upload was performed.
- Installed reset acceptance passed retained blank, the stopped reset checkpoint,
  matching moving Heart Pulse frames, both MCU RGB GPIO readbacks and ownership
  release. Three calls through the installed chat Ctrl-C handler each resumed
  Heart Pulse without another prompt or state transition.
- A final 1.6-second readback sample observed six distinct Heart Pulse framebuffers
  across 18 frame indices, with preset 1 playing 28 native grayscale frames. MCU
  boot ID remained `1295313560`. Model, conversation and permission mode were
  preserved; no inference or audio capture was performed. These checks are
  firmware readback, not a person's optical observation of the LEDs.

The architecture and installed-agent instructions also replace the obsolete
steady-dot reset guidance. Private receipts and the frozen source are under
`~/.cache/torque/reset-idle-29i5j9wk/`, including `prepared.json`, `applied.json`,
`arm-tests.log`, `installed-controls-tests.log` and `acceptance.json`. A follow-up
documentation-only update carries the finalized instructions and this acceptance
record; its transaction and final readback are saved in the same directory.
