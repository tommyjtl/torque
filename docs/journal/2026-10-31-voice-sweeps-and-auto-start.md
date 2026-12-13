# Voice sweeps and automatic recording

**Date:** 2026-10-31, America/Los_Angeles; deployment timestamps are November 1 UTC.

The user requested a fading left-to-right cue before speaking and a right-to-left
cue on Enter, followed by a recognition animation. They explicitly chose
automatic recording when voice mode is ready.

`torque --voice` now starts preparing a recording on entry and after a completed
agent reply. It no longer waits for an initial Enter or displays numbered
countdown cues. Ctrl-C discards unsent input and pauses at the typed prompt;
empty Enter resumes there. No usable speech, agent errors and cancellations
also pause rather than entering an endless recording loop. Editable transcript
review and a separate Enter to submit remain required.

## Visual and audio sequence

- Quiet preparation uses a steady dot, preserving one second of startup settling
  and three seconds of noise calibration without displaying numbers.
- A full-height column with a fading wake travels across all 13 columns from
  left to right. The 32-frame, 20 ms sequence lasts 0.64 seconds and plays once.
- Ordered microphone audio continues during the sweep and is retained. The
  listening circle and terminal prompt appear after the sweep completes.
- Enter, or the finite speaking limit, triggers the mirrored right-to-left
  sweep. The existing 0.4-second real audio tail remains, and capture cleanup
  finishes before inference.
- The closing transition is allowed to finish before recognition starts. Three
  dots then brighten in sequence over a 24-frame, 50 ms looping animation.

Animations are preloaded before capture and played from MCU cache: opening
slot 5, closing slot 6, recognition slot 7. Echo Ring remains in slot 4.
Foreground programs, retained drawings and maintenance keep priority. No
inference settings, model assets, capture gain, firmware or permission behavior
were changed. The standalone speech example shares these cues but retains its
explicit initial Enter because it is a finite diagnostic command.

## Verification

All 444 Python tests passed, with two optional skips. Added checks cover full
column travel, reversed geometry, fade to blank, recognition-dot motion,
transition completion before recognition, retained audio during the opening
sweep, automatic start/restart and pause behavior on silence or cancellation.

Offline SVG previews and a contact sheet were generated under
`projects/voice-mode-design/`. Visual inspection showed the intended fading
column direction; these are software previews rather than optical evidence.

MCU framebuffer observations showed four distinct opening frames with the
horizontal brightness center moving from 3.7 to 9.3, and three closing frames
moving from 8.7 to 3.3. Both finite sweeps had stopped by the end of observation.
Recognition produced six distinct framebuffers and remained playing. The
telemetry samples cover part of each short sweep; the complete generated
32-frame sequences are tested across columns 0 through 12.

A paced-file capture fixture exercised the actual CLI/recording/cue sequence
without opening ALSA. It started automatically without an initial Enter,
displayed both sweeps and recognition, and produced the saved six-word
transcript for review. Enter ended a recording and the speaking-limit path
also completed. An edited, harmless request returned `VOICE_SWEEP_READY`, after
which the next recording began automatically. Ctrl-C at review paused the loop
and `/exit` released it. No private recorded command was submitted to the agent.

## Deployment and final state

The reviewed source at `~/.cache/torque/reviewed-voice-swipes-20261031` was copied
from the active release. Exactly 11 application files changed for the cues,
automatic-start flow and focused usage documentation. The unrelated pending
reset-renderer change was excluded from the staged Device file.

Normal-account transaction `9471f58c533a474796cca932ed974d24` committed release
**`0.2.0-06885aa747f4`**, daemon epoch **`ab156c9ddf794c2395a3314cf6360a3f`**.
MCU boot **197538155**, controller 0.4.0/protocol 1.3, service configuration,
settings and Arduino boot default were preserved. No firmware upload occurred.

Final inspection found voice mode released, no device owner, Heart Pulse
playing in slot 1, all capture endpoints closed and no speech/capture worker
remaining. No live microphone recording was started during verification.

See the [voice guide](../voice.md), [design](../design-spec/2026-10-31-cli-voice-input.md)
and [initial voice rollout](2026-10-31-voice-mode-rollout.md).
