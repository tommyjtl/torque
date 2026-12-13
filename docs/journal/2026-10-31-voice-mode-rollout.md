# Reviewed voice mode rollout

**Date:** 2026-10-31, America/Los_Angeles. Deployment timestamps fall on November
1 in UTC.

The user approved `torque --voice` with an editable transcript before sending
and a distinct idle matrix animation. V1 is installed and verified through unit
checks, native framebuffer readback, recorded-audio transcription and a real
terminal review/submission flow. No microphone recording was started during
this implementation verification.

## Behavior and implementation

Empty Enter starts a bounded recording. Enter ends capture, and the resulting
transcript is prefilled in the normal terminal line editor. Only a separate
review submission enters the existing prompt path. Ctrl-C discards unsent input;
Ctrl-C during agent work keeps the existing cancel/reset behavior. Typed messages
and control commands remain available. Recognized slash-prefixed text is sent
as a prompt rather than executed as a CLI control command.

Echo Ring identifies voice-ready mode: shared with gallery preset 4, 32 frames
at 50 ms and peak 4. The daemon owns a connection-scoped, low-priority voice
status profile, not a foreground hardware lease. Agent work/approval cues,
retained drawings, foreground programs, maintenance and reset-fault protection
keep their existing priority. Disconnect or exit removes the profile. Record,
processing and review cues share the example's definitions.

Capture, processing, pinned model validation, native worker handling and optional
diagnostic export were extracted into `torque.speech`. The reference example
uses those shared components. Voice mode uses the existing experimental S16
capture path and 3× post-normalization boost with soft limiting. It records
before transcription and retains all decoded segments; no partial transcript
is advertised while recording. Audio stays in memory in the voice CLI.

A warm speech worker holds a release-use lease, but not the program-admission
lock while idle. Capture/transcription hold the active-program lock, and the
capture helper retains its inherited cleanup leases. The session manager
refreshes a dead worker or one at least 90 seconds old before recording, keeping
bounded turns away from the unchanged native 180-second lifetime limit.

Voice controls and reviewed prompts carry the daemon epoch. Busy drafts return
to review without rerecording. Uncertain submissions are never automatically
resent. Speech input does not change permission mode or bypass pending tool
approval. There were no libfx, model-weight or firmware changes.

## Software and board verification

- Full local suite: 438 tests passed, two optional skips.
- Targeted voice/status/epoch tests against the reviewed source on the UNO Q:
  27 passed. The staged source excludes an unrelated pending reset change.
- Built-package help, shared model-resource checks and saved-file replay passed.
  Replay reproduced the expected six-word phrase using the extracted code.
- Real `torque --voice --permissions ask` startup showed voice-ready state,
  no hardware owner, and a playing 32-frame MCU preset in slot 4, while all
  capture endpoints stayed closed. `/exit` restored normal status.
- Six distinct Echo Ring firmware framebuffers were observed. This is software
  readback, not a person's optical observation of the physical LEDs.
- A saved-audio smoke harness substituted only microphone collection. The real
  CLI displayed the recognized draft; Ctrl-C discarded it with no prompt sent.
  A second draft was edited using the real terminal line editor into a harmless
  request for `VOICE_MODE_READY`. It was submitted once, and the actual agent
  returned that exact marker. No recognized hardware command was replayed.
- Native worker refresh was exercised with an injected age clock. The worker
  PID changed, and status/microphone ownership remained intact. Idle voice mode
  also allowed acquisition of the updater's program-admission lock.

Terminal testing exposed a duplicate prefilled prompt caused by explicitly
redisplaying inside the readline startup hook. Removing that redundant redraw
fixed it; the final terminal run showed one editable draft. The initial smoke
invocation nested the CLI inside `torque run`, whose parent catches Ctrl-C and
exits; the definitive terminal checks invoked the diagnostic script directly
with the managed interpreter to test the CLI's own signal handling.

## Reviewed deployment and storage

The system partition initially had about 263 MB free, insufficient for another
managed release plus rollback. Before cleanup, all eligible releases passed
managed-tree verification and their release-use locks were free. Process
references were found only in the current release, and container mounts did
not reference Torque releases. Normal `torque update gc` removed nine verified
unused releases, retaining the current release, its rollback and a prepared
candidate. Projects, recordings, credentials, transaction receipts, active
leases and vendor tooling were preserved. Free space rose to about 3.04 GB.

The first reviewed source was built from the active release under
`~/.cache/torque/reviewed-voice-mode-20261031`. Exactly 22 application files
changed: voice/shared speech code, CLI/daemon/device/status integration, shared
Echo Ring, example compatibility imports, package-data registration and focused
voice documentation. Other dirty working-tree changes were not shipped.

Transaction `dfc43dc2b9794cda8cd04630e56ab5ea` committed release
`0.2.0-cdca1db838ee`. The one-line editor redraw correction was then frozen
separately from that release; transaction `85465d475ec64ce28761a58b0649896c`
committed final release **`0.2.0-fc7f3df063aa`**, daemon epoch
**`9f483d58c08744e58860ccfa91163651`**.

Both transactions used the normal-account unattended updater. MCU boot
**197538155**, controller 0.4.0/protocol 1.3, Arduino boot default, protected
service configuration and user settings were preserved. No firmware upload,
Arduino app switch or new sudo policy was used.

Final inspection found no device owner or speech/capture worker, all capture
endpoints closed, voice mode released and Heart Pulse playing in slot 1.
The default permission mode remained `auto`; the verification request used
`ask` only for its turn. Torque, the DSI display service and LAN VNC remained
active. Recognition is still experimental and the live microphone path needs
broader conversational testing; review remains part of every voice turn.

See the [voice guide](../voice.md), [design](../design-spec/2026-10-31-cli-voice-input.md)
and [speech example](../../examples/08-speech-recognition/README.md).
