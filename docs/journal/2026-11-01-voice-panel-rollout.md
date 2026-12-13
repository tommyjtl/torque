# Voice panel and shared Python package rollout

The user approved integrating the local tmux voice experiment and updating the
SDK. The shared Torque Python distribution now includes the fixed voice panel
and raw microphone level telemetry. Release **`0.2.0-fb7e73a14acb`** was activated
through transaction **`89c69cac03994096b48bf97fd85fb8d9`**, with verified daemon
epoch **`906f345b7ee6470c87a0bb9cc38a0c84`**.

## Behavior

The enhanced frontend hides the empty editor during preparation, opening sweep,
listening, closing sweep and recognition. One fixed panel presents `Speak now`,
captured speaking time, a purple microphone meter and a recognition spinner.
The editor returns for explicit transcript review. Paused, empty and failure
states leave clear retry/text-entry hints; transient speech phases stay out of
conversation history. Typed-ahead drafts stop automatic recording from resuming.

The optional shared recording `progress` callback receives only elapsed/limit
seconds, a normalized RMS level and a clipping flag. Level windows aggregate all
raw S16 samples between reports, including peaks, before normalization/3× boost.
Reports are limited to eight per second. The frontend coalesces their scalar
fields in a single slot outside the output queue, so a slow renderer cannot
block microphone draining or accumulate audio in the UI. The logarithmic display
range is approximately −54 to −6 dBFS; raw samples with magnitude at least 32760
set the clipping indicator. It is not speech confidence or sound-pressure level.

Existing recording calls can omit the callback. Tests verify identical PCM,
calibration ordering, speaking window and real tail with or without feedback.
The general S32 `torque.audio.Microphone` interface, `Board`/`Frame`, MCU protocol,
native CPU worker, gain, model and inference settings are preserved.

Capture/recognition failures close microphone and worker resources, retain a
visible error and pause. An explicit Enter can retry; failures do not trigger
automatic capture or replay a submitted prompt. Transcript review, ordinary
permissions, slash-text handling, daemon-epoch checks and cancellation/reset
authority remain in the existing controller.

## Verification

- Both full local suite runs succeeded: **487 tests**, two optional skips with
  pinned prompt_toolkit, and 15 skips with system Python.
- A production-controller fixture in real local tmux passed at 80×24 and 40×16:
  generated PCM followed the real recording/preprocessing/progress path, while
  capture hardware, recognizer output and daemon transport were simulated.
  Checks covered clipping, hidden capture editor, recognition, edited review,
  retained typeahead, silence/error retry and terminal-mode restoration.
- **46 focused tests passed on the UNO Q's built ARM64 Python package**,
  including level-window sampling, rate limiting, capture ordering, exact
  reviewed submission, cancellation, leases, cue priority and worker cleanup.
- The actual built frontend was exercised over SSH in tmux at both sizes with
  synthetic capture: meter/clipping, review and pause/resume passed without
  opening a microphone or changing the physical board.
- After activation, a saved private clip passed the real native CPU recognizer
  reference check; the installed UI accepted an edited transcript exactly.
  No live recording or agent prompt was made for this replay. This is regression
  evidence, not new conversational speech-accuracy acceptance.
- Installed Python/source parity and the recording callback signature were
  verified. Repeating preparation with identical frozen inputs returned
  `unchanged: true` and `no_restart: true`.

## Update and preservation

The frozen source started from the actual active `0.2.0-a9d389589d8d` release.
Only eight reviewed Python files and three voice/UI documents differed; unrelated
working-tree edits, dependencies and libfx were excluded. Normal `arduino` SSH
used prepare/apply/status outside the daemon, without administrator bootstrap,
in-place release edits or sudo-policy changes.

The committed updater receipt verifies unchanged MCU boot **1865968902**,
controller **0.4.0 / protocol 1.3**, Arduino boot default, protected service
configuration, user settings, selected model and default permissions. No firmware
was flashed or Arduino app started. Unit/settings hashes match the baselines;
Torque, LightDM, display initialization and LAN VNC remain active. Final status
was idle and device-ready, with no pending approval, owner or reset fault.
Software checks do not establish a physical LED observation.

The root filesystem was nearly full after retaining update releases. Before
managed cleanup, process references pointed only at the current release and no
container mounted a runtime path. Cleanup uses the existing validated-release
collector and retains current, rollback, prepared updates and live leases.
It removed six unused releases, with no skips, increasing root free space from
243 MiB to 2023 MiB. Home storage remained approximately 13.3 GiB free.
Projects, private recordings, sources, receipts, credentials and vendor tools
are outside that cleanup.

Open a new `torque --voice` session to use the installed panel. A fresh live
microphone trial remains for the person to run when ready. See the
[voice guide](../voice.md) and [design](../design-spec/2026-10-31-cli-voice-input.md).
