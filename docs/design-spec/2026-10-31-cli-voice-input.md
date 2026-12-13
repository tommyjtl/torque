# Torque CLI voice input

**Date:** 2026-10-31, America/Los_Angeles

**Status:** Experimental V1 implemented after the capture/gain investigations.
The user confirmed editable transcript review, requested a distinct voice-mode
matrix animation, and authorized implementation. Broader conversational accuracy
remains unaccepted. See the [usage guide](../voice.md).

## Intended experience

`torque --voice` adds local speech input to the existing interactive chat.
Preload CPU Zipformer, then prepare and start recording automatically on entry
and after completed replies. Ctrl-C pauses recording for typed input. Capture uses the UNO Q Media
Carrier microphone, including when the terminal is accessed through SSH or VNC
from a Mac; forwarding the Mac microphone is outside this design.

The first interaction is explicit recording followed by an editable
transcript. Review before sending accommodates the recognition errors seen in
the current live experiment. Automatic sending and hands-free listening are
later options, pending accuracy and whole-turn validation.

```text
torque --voice

Voice starts automatically · Enter finishes · Ctrl-C pauses
Get ready · keep quiet while the microphone prepares
Opening sweep →
Listening · Enter to finish
Recording ended ←
Recognizing speech

› Fill the entire LED matrix.
Edit if needed · Enter to send · Ctrl-C to discard
```

Recording starts automatically; Enter finishes it. A separate line-editor input
reviews the prefilled draft; only that explicit submission becomes a prompt.
Ctrl-C discards unsent input and pauses at the typed prompt. Empty Enter resumes
there; ordinary typing keeps its normal meaning. No signal, an agent error or
cancellation also pauses automatic capture. After a successful submitted turn,
prepare the next recording automatically. A Keychron hold-to-talk binding remains a possible later
extension, not part of V1.

## Existing implementation

| Component | Current behavior | Role in voice chat |
| --- | --- | --- |
| [Shared speech capture](../../packages/session/src/torque/speech/capture.py) | Native mono 48 kHz S16_LE using the existing finite helper's lease and routing rollback | Reused by the example and voice CLI; the general S32 capture API is unchanged |
| [Shared processing](../../packages/session/src/torque/speech/operations.py) | Explicit recording end, quiet calibration, bounded normalization, 3× input boost/soft limiting and all-segment transcription | No expected reference text or recorded command execution |
| [Native CPU worker](../../projects/zipformer-cpu/live_worker.cpp) | Stateful resampling to 16 kHz, greedy or four-path beam decoding, segment aggregation, 180-second process alarm and 35-second stream cap | The session manager refreshes it before a recording once it reaches 90 seconds; native code remains unchanged |
| [Chat CLI](../../packages/session/src/torque/cli.py) | Supports typed lines and optional voice drafts, then ordinary prompt/approval handling | Review is always separate from stopping capture |
| [Daemon](../../packages/session/src/torque/daemon.py) | Owns prompt admission, conversations, permissions and tool execution | Accept the submitted transcript through the existing prompt path |

The native worker's `finish` returns the decoded state and discards the stream.
V1 retains a 0.4-second real capture tail and supplies 0.6 seconds of synthetic
silence after processing the selected window. It does not call native
`InputFinished`; general final-word/turn-end acceptance still needs more speech.
The manager refreshes a dead worker or one at least 90 seconds old before the
next bounded recording, accounting for the native 180-second process alarm.
The existing CPU model/runtime and closed GPU direction are preserved.

## Recording and turn boundaries

The flow is preparation, opening sweep, recording, closing sweep, recognition,
draft review, submitted work, then preparation again. The recognizer's 0.3-second silence endpoint ends a segment,
not necessarily the person's turn. Accumulate completed segments and partial
text until the user explicitly stops; do not submit each segment as a prompt.

Keep the microphone closed during draft review, agent work and approval prompts.
Close capture and restore routing before submitting the transcript. If another
frontend has started work, preserve the draft and report busy without cancelling
that work or automatically retrying the submission. Preserve the CLI's daemon
epoch checks and rule against replaying a prompt after disconnect.

The speaking window is limited to 20 seconds, after one second of settling,
three quiet calibration seconds without a numeric countdown, and a 0.64-second
opening sweep. The sweep's audio is retained so an early first syllable is not
discarded. V1 records ordered audio before inference,
with bounded helper buffering and stall detection. Worker failure or
capture cleanup failure must produce a visible error and leave text entry
available. An empty recording creates no agent turn. Keep partial drafts local
and unsent on failure. Ctrl-C discards an unsent recording or draft; Ctrl-C during
capture cleans up local audio, while Ctrl-C during agent work retains Torque's
existing cancellation/reset behavior. Exit, terminal loss and parent death
must reap workers and release capture ownership.

## Feedback and data handling

Show readiness, active capture and finalization in the terminal. V1 presents
text after recording, not live partial transcription. Matrix cues must respect
foreground ownership and retained drawings. Release any temporary cue before
agent work so normal working, waiting, error and idle animations resume.

Echo Ring, shared with gallery preset 4, identifies paused/voice-ready mode:
32 frames at 50 ms, peak level 4, a 1.6-second loop. Quiet preparation uses a
steady dot. Opening and closing are full-height, fading column sweeps across
all 13 columns, left-to-right and right-to-left respectively. Each is 32 frames
at 20 ms, played once. The closing sweep completes before the 24-frame pulsing
recognition dots start looping. The hollow listening circle and review check
remain. These cues share the example's definitions. Voice status belongs to one frontend connection, does not acquire
the MCU or erase retained intent, and is released on exit/disconnect. Agent work,
approval waiting, foreground programs and retained drawings retain priority.

Audio remains local and in memory by default. Unsent drafts are temporary.
Only explicitly submitted text enters the normal Modular Cloud conversation
and durable history. Treat speech as ordinary prompt text: preserve permissions
and exact-action approval; recognized speech does not approve pending actions
or invoke slash commands automatically. Speech output is outside this proposal.

The frontend owns voice mode for its lifetime. No listening service or boot
default is added. Coordinate worker/capture release leases with the existing
runtime updater and report active use instead of bypassing update admission.
An idle warm worker pins its release without taking the managed-program lock;
capture/transcription take that lock, and the capture helper retains it through
cleanup. Daemon epochs guard voice control and reviewed prompt submission.

## Accuracy evidence and remaining work

The [live trial record](../journal/2026-10-30-cpu-zipformer-live-input.md) reports
responsive capture/transcription but connected-speech errors with both decoders.
Those trials used different utterances, so they do not establish a causal
improvement from beam search. The recorded-clip median of 0.387 seconds after
file end is separate from live recognition accuracy and human speech-end
latency. Neither decoder has passed live acceptance.

The next investigation should first separate microphone signal, capture timing,
resampling, endpoint truncation and decoder errors. Inspect clarity, clipping,
noise, leading/trailing word loss and sample continuity before changing model
weights. Compare decoding settings on identical audio, using memory-only replay
where practical; any retained personal recordings need an explicit retention
decision and stay outside Git. Do not provide the expected answer to the decoder.

Use a small set of ordinary connected-speech phrases and Torque commands with
verified reference text. Keep tuning examples separate from held-out evaluation.
Measure word errors, exact phrases and correctness of important action words
alongside finalization latency, queue lag, CPU/RSS and cleanup. The acceptance
set and numerical targets must be defined before choosing a winning change.
Do not replace natural connected speech with unusually separated pronunciation
to make the test pass.

The [input boost comparison](../journal/2026-10-31-recognizer-input-boost.md)
corrected four saved private recordings and kept aggregate public-test errors
unchanged. Those recordings are now reused development/regression data, and
the earlier longer conversational failure was not retained. V1 uses review to
let the user correct errors; it does not claim conversational accuracy is
solved. Weight fine-tuning or a larger CPU model remains a separate decision.

<a id="voice-presentation-follow-up-proposed"></a>

## Voice presentation follow-up

**Production integration implemented, 2026-11-01:** the enhanced frontend now
owns one fixed voice panel, hides the editor during capture/recognition, and
displays rate-limited raw PCM level windows. Shared speech recording has an
optional progress callback; the frontend coalesces its numeric payload in one
slot outside the output queue. Errors close their resources and wait for an
explicit retry. MCU protocol, capture ordering, normalization and inference
settings are preserved. Rollout validation is recorded in the
[voice panel journal](../journal/2026-11-01-voice-panel-rollout.md).

**Local preview implemented, 2026-11-01:** the
[voice-panel experiment](../../projects/cli-tui-prototype/voice_preview.py)
runs in a dedicated local tmux session via `projects/cli-tui-prototype/start-voice`.
It uses generated PCM for the level meter and simulated recognition/replies.
An initial paused gate waits for Enter so the speaking window does not expire
before attachment; subsequent successful replies resume capture automatically
unless a typed draft is present. No live microphone, cloud request or board
connection is opened. This prototype preceded production integration.

Eight focused input/meter tests and two launcher tests passed. A real tmux check
at 80×24 and 40×16 verified the hidden capture editor, moving meter, purple
recognition spinner, editable review, typeahead, clipping, silence/error retry,
Unicode paste and terminal restoration. The repository suite also passed:
482 tests, with 13 optional skips in the system-Python environment. This is
presentation/state evidence, not live capture or speech-accuracy validation.

Following the conversation UI rollout, give voice input one compact status area
above the fixed composer rather than appending each transient phase to history.
Retain the current automatic start, matrix sweeps, Enter-to-finish and mandatory
editable review. This is a presentation proposal; it does not change recognition
quality, audio processing or turn admission.

| Phase | Terminal presentation | Input behavior |
| --- | --- | --- |
| Preparing | `Microphone preparing · keep quiet` | Ctrl-C pauses and cleans up |
| Listening | `Speak now · 4s / 20s` with an audio-level meter | Enter finishes; Ctrl-C pauses |
| Recognizing | Purple spinner and `Recognizing local speech` | Microphone already closed; no submission |
| Review | Transcript prefilled in the composer, `Edit · Enter sends · Ctrl-C discards` | Only Enter sends the edited text |
| Paused or empty | Explicit paused/empty label with retry hint | Type normally; empty Enter resumes |

The meter must come from bounded, rate-limited measurements of actual captured
PCM, not a decorative animation or invented confidence value. Silence produces
an empty meter; clipping has a distinct indicator. Reuse the capture owner's
samples without opening a second microphone or retaining audio. Do not echo
live partial recognition into the editor during this pass.

Keep local speech state separate from submitted agent activity and approvals.
After a successful turn, automatic capture resumes only if no typed draft is
present. Validate these transitions with replay and simulated capture first;
fresh live capture needs the person's readiness. This follow-up is separate
from the earlier conversation UI rollout.

## Later integration checks

Validate repeated recordings without repeated model loads, final-word retention,
multi-segment turns, transcript editing and exactly-once submission. Cover
silence, busy microphones, disconnects, cancellation, queue limits, worker
timeouts, narrow terminals and runtime update conflicts. Check that typing,
permissions, conversation continuity and matrix ownership still behave normally.
Use the normal Linux updater for a later authorized rollout, preserving firmware,
Arduino app selection, service configuration and boot defaults.

See [CPU Zipformer next steps](2026-10-30-cpu-zipformer-next-steps.md) for the
retained baseline and [local microphone design](2026-10-29-local-microphone-input.md)
for capture ownership and cleanup.
