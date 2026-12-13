# Speech recognition example with shared cues

**Date:** 2026-10-31, America/Los_Angeles

The user requested a Torque example that presents speech-recording cues on both
the LED matrix and the CLI. `torque example speech-recognition` is now installed
as a reference example under `examples/08-speech-recognition/`.

## Interaction and scope

The example loads the pinned CPU model, waits for Enter, and presents matching
3–2–1 countdown labels and matrix digits. The participant stays quiet during
that calibration. A hollow circle and the CLI's Listening message mark the
speaking window. Enter ends it early; otherwise it stops after 20 seconds by
default, configurable from 5 to 25 seconds. A short real tail preserves pending
capture samples before the microphone closes.

Three dots and the CLI's Transcribing message accompany local recognition.
The CLI prints the complete transcript; a check mark indicates processing
finished, not verified accuracy. No-signal/text and errors have separate cues.
The example runs once, then releases the matrix to normal status. Ctrl-C and
termination request capture, worker and device cleanup.

The command transcribes only. It never sends the text to the agent or executes
spoken instructions. Microphone PCM and transcript text are not saved by the
example. The previously authorized private corpus remains separate.

The capture helper is an example-local native S16 adaptation of Torque's existing
finite helper and rollback protocol. The public capture API's default format
is unchanged. Preprocessing matches the frozen `peak-window` policy: bounded
normalization, a padded outer energy window preserving internal pauses, greedy
CPU decoding, and a 0.6-second synthetic tail. Model loading precedes recording;
inference processes the complete recording after capture closes. The model and
native executable are pinned by hashes and remain external prepared assets in
`WORKSPACE/projects/zipformer-cpu`.

Preview, check and replay are separate manifest modes. Preview prints labels
and matrix patterns without hardware. Check verifies assets and endpoint access
without capture or inference. Replay reads an existing bounded WAV without
microphone or MCU access. No package installation or model download is automatic.

## Verification

All 414 Python tests passed, with two optional skips. New tests verify catalog
modes, terminal/frame cue agreement, ordered calibration and tail capture,
finite termination, no-signal handling, retention of later decoded segments,
read-only preview/preflight, and interruption cleanup for mic, worker and board.
The first test run exposed a test-only use of a nonexistent `Frame.rows()`
method; the assertion now compares the actual pixels with the shared cue rows.

Before installation, the staged example's read-only check verified the existing
native worker and seven model files. A saved-file replay reproduced the earlier
15-word transcript. After activation, the registered CLI catalog, preview and
check modes passed again, and replay through `torque example --mode replay
speech-recognition` reproduced that same transcript from the private original.
This is packaging/regression verification, not a new independent accuracy test.

The new live microphone entrypoint was not started as part of creating the
example. Cue patterns and lifecycle were checked in software; there is no new
human optical observation or live-capture acceptance claim in this rollout.

## Narrow deployment

The reviewed source was created from the active release's example tree at
`/home/arduino/.cache/torque/reviewed-speech-example-20261031`. All existing
example files matched the active release. Exactly eight new files under
`08-speech-recognition/` were added; unrelated working-tree changes and private
recordings were excluded. Local CLI documentation updates stay in the checkout;
the new example README is bundled in the release.

The normal-account unattended updater used `--scope examples` and committed
transaction `03af50a0f7f64f35b491ec1920eab62f`, from release `0.2.0-5cfc22cd58b1`
to `0.2.0-d4a3b4cfc968`. Daemon epoch changed from
`a31fe510752c41019f387c816c2e64c1` to `f989ec0c61d74d6a994d1892e210db23`.
The updater verified MCU boot `197538155`, controller 0.4.0/protocol 1.3,
Arduino boot default, service configuration and settings preservation. There
was no firmware upload or Arduino app switch.

Final inspection found the daemon idle with no device owner, status Heart Pulse
playing in slot 1, all capture endpoints closed, and no speech/capture worker
left running. Torque, the display service and direct LAN VNC remained active.

## Conversational accuracy follow-up

The participant subsequently ran the live example and reported a clearly poor
transcript during natural conversational speech. The M-1 microphone was about
5 cm from the mouth, and the participant pressed Enter after finishing; this
was not the 20-second limit cutting the recording off. The exact spoken words
were not remembered and the default memory-only recording had been discarded.
No word-error score or specific capture/decoder cause can be established from
that transcript alone. The prior short held-out success did not establish
conversational accuracy.

Read-only inspection confirmed that the installed example sources and native
worker matched the tested versions. The daemon was idle, the device had no
owner and all capture endpoints were closed. Inference settings were left
unchanged pending a repeatable difficult input.

An explicit `--save` option now preserves the original WAV and diagnostic
metadata under a unique private folder in
`~/.local/share/torque-speech-eval/live/`. The CLI also distinguishes Enter from
the time limit and reports the captured speaking-window duration. Metadata
records sample count/hash, stop reason, normalization/window information and
an unconfirmed reference placeholder, but no transcript text. Files are 0600
inside a 0700 recording folder. Saving precedes recognition so an inference
failure does not lose the sample. The default remains memory-only, and an
interrupted capture does not save a partial recording.

All 416 tests passed, with two optional skips. Added coverage verifies raw WAV
preservation, private permissions, unknown-reference handling and absence of
file saving in a completed default live run. Existing capture tests now check
the distinct Enter/time-limit reasons. The reviewed follow-up source changes
only the example's main program and README; it does not alter recognition,
capture routing, model assets or native code.

The examples-only updater committed transaction
`f53a98ae8e2a4aa68026d3c9c57930d7` to release `0.2.0-737f49ddb600`, with daemon
epoch `43a06fc4e5a44439ae79cc1b4bf0ef3e`. MCU boot `197538155`, service
configuration, user settings and Arduino boot default were preserved. Installed
help exposes `--save`, the read-only asset/access check passes, and capture
remains closed. No new user audio was recorded during this diagnostic update.

## Inspection of a saved short phrase

The participant saved recording `20261031T233234Z-2244488e` and supplied its
reference: “hello this is a beautiful day.” The output differed only in spelling
the first word as `HULLO`. This short clip is separate from the earlier failed
conversational attempt, whose waveform was not retained.

On request, the original was copied to Downloads and its SHA-256 verified.
Waveform, Welch spectrum, 20 ms RMS and spectrogram inspection found raw peak
0.01401 (−37.07 dBFS), utterance-window RMS −54.01 dBFS and quiet-prefix RMS
−72.12 dBFS, with no full-scale clipped samples. The window-energy difference
was 18.11 dB; it is not independently annotated speech SNR. The quiet spectrum
had a narrow peak near 60 Hz, consistent with hum, without establishing its
electrical/acoustic source. The waveform shows the spoken phrase distinctly
above the quiet background.

The recognizer's saved metadata shows 35.695× gain, bringing the selected
window peak to 0.5 (−6.02 dBFS). The quiet original is therefore not the level
actually fed to recognition. Requested 2× and 3× listening copies were made
without clipping; their peaks are −31.05 and −27.53 dBFS. Reprocessing those
copies selects the same window and compensates with lower normalization gain,
so playback amplification alone does not increase this recognizer's input level.
The original remains unchanged. Plots and numeric analysis are in Downloads;
the reusable analysis script is `projects/zipformer-cpu/inspect_recording.py`.

The subsequent [recognizer input-level experiment](2026-10-31-recognizer-input-boost.md)
changed the actual post-normalization signal, rather than WAV playback level.
A 3× boost with soft limiting corrected the four private clips and kept the
public aggregate error count unchanged. It is now the example default, with
`--input-boost 1` retaining the previous behavior. Saved WAVs remain raw; their
metadata now includes the actual recognizer input level and limiting statistics.

See the [example guide](../../examples/08-speech-recognition/README.md),
[CLI reference](../cli.md), and [offline policy study](2026-10-31-offline-speech-policy-selection.md).
