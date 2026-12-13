# Voice input in Torque

Run on the UNO Q, including through an SSH terminal:

```bash
torque --voice
```

Voice mode uses the Media Carrier microphone and local CPU Zipformer. The
matrix shows **Echo Ring** while voice input is ready and the microphone is
closed. Replies still appear as text in the terminal.

## Record and review

1. Recording starts automatically on entry and after a completed agent reply.
   Stay quiet while the microphone prepares; there is no numbered countdown.
2. A fading **left-to-right sweep** cues the start. Speak when it finishes and
   the hollow circle and Listening message appear.
3. Press Enter to finish. A **right-to-left sweep** closes the recording, then
   three animated dots indicate recognition. The speaking limit is 20 seconds.
4. Wait for transcription. Edit the prefilled draft with the normal terminal
   line editor, then press Enter to send it.

The enhanced terminal keeps preparation, sweeps and recognition in one fixed
bottom panel. The empty editor is hidden during capture and recognition, then
returns with the transcript for review. Listening shows `Speak now`, captured
speaking time out of the 20-second limit, and a purple microphone level meter.
Recognition uses a purple spinner. These transient phases do not fill chat
history. `--plain` retains the original line-oriented feedback.

The meter measures the raw mono S16 microphone stream before normalization and
the 3× recognizer boost. Its logarithmic range is approximately −54 to −6 dBFS;
silence leaves it empty. Near-full-scale raw samples show an amber `CLIPPING`
indicator. This is a digital input level, not speech confidence or a calibrated
sound-pressure measurement. Updates are limited to eight per second and retain
only the latest numeric measurement in the frontend.

The Enter that ends recording does not send a prompt. Review is a separate
input step. Ctrl-C discards unsent input and pauses automatic recording at the
typed prompt. Empty Enter resumes recording there; ordinary typed messages and
`/exit` work there too. No usable speech, an agent error or cancellation also
pauses the loop. Ctrl-D leaves chat. During agent work, Ctrl-C retains
Torque's existing stop-and-reset behavior.

If a draft was typed during a reply, automatic recording pauses and retains it.
Capture or recognition failures close the microphone/worker, show the error,
and pause; Enter explicitly retries, or you can type a message. A daemon restart
or uncertain prompt submission still requires checking status/reopening the CLI.

The model uses the tested 3× input boost and soft peak limiting. It processes
the complete recording after capture closes; live partial transcription is not
part of this version. Recognition can still make mistakes, particularly in
unfamiliar conversational speech, so review the draft before sending.

## Matrix behavior

| Phase | Cue |
| --- | --- |
| Voice ready/paused, microphone closed | Echo Ring, 1.6-second loop |
| Quiet preparation | Steady dot |
| Start cue | Fading left-to-right sweep, 0.64 seconds |
| Recording | Hollow circle |
| End cue | Fading right-to-left sweep, 0.64 seconds |
| Transcribing | Three dots pulsing in sequence |
| Draft review | Check mark |
| Agent working | Existing Half Helix |
| Approval waiting or error | Existing session cues |

Foreground programs, retained drawings, maintenance and failed-reset protection
keep their existing priority. Voice mode does not acquire the MCU or erase a
drawing to show its status. When the matrix is occupied, follow the terminal
cues. Leaving voice mode or disconnecting releases its status indicator; normal
session display resumes when eligible.

## Conversation and permissions

Only the text you finish reviewing is sent through Torque's ordinary prompt
path. Existing conversation history, model selection and permissions apply:

```bash
torque --voice --permissions ask
```

Typed `/new`, `/model`, `/status` and `/reset` commands still work. A transcript
that happens to begin with `/` is sent as prompt text, not executed as a CLI
control command. Spoken words do not approve pending actions; use the existing
approval prompt.

If another turn is busy, the reviewed draft is retained and shown for review
again. If submission becomes uncertain after a connection failure, Torque does
not resend it. Check `torque status` before manually sending again. Reopen the
CLI after a daemon restart.

## Setup and diagnostics

The prepared speech assets must be in `WORKSPACE/projects/zipformer-cpu/`:
the pinned native worker under `runtime/` and seven model files under `models/`.
No package installation or download is automatic. Check the setup without
recording:

```bash
torque example --mode check speech-recognition
```

Voice mode needs an interactive terminal and line-editing support. From the Mac,
use `ssh -t` if launching the command directly over SSH. It records the UNO Q's
microphone, not the Mac's. An existing microphone reader is reported busy and
is not stopped.

Audio stays in memory in `torque --voice`. For an explicitly saved diagnostic
sample, use `torque example speech-recognition --save` separately; that command
does not submit text to the agent. The example and voice CLI share capture,
processing, model validation and worker code.

## Shared Python package

The updated Torque Python distribution includes the voice frontend and shared
speech components alongside `Board`, `Frame` and the SDK. No MCU protocol or
firmware change is needed for the voice panel.

The experimental shared `torque.speech.operations.recording` helper accepts an
optional keyword-only `progress` callback. It receives `elapsed` and `limit`
seconds, a normalized `fraction`, and a `clipped` flag while listening. PCM and
transcript text are excluded. Existing callers can omit the callback; calibration,
capture sample ordering, real tail and recognition input remain the same. The
general `torque.audio.Microphone` API retains its S32 format and cleanup contract.
