# Standalone voice desktop integration

Date: 2026-11-08. The native Torque Desktop launcher now connects voice,
application discovery, cloud planning and the local executor. It runs on the
UNO Q's Linux processor with cloud inference; a Mac process is not required.

## Architecture

```mermaid
flowchart LR
    V[GPT-Live 1 voice] --> C[Versioned task and reference context]
    C --> P[Modular MiniMax planner adapter]
    P --> D[Typed decision]
    D --> A[Torque permission broker]
    A --> E[Scoped local Python tools]
    E --> R[Observed results and execution receipts]
    R --> C
    R --> V
```

The native frontend uses `DesktopConnection` client delegation. The original
Live/Realtime clients, audio DSP and libfx are unmodified. GPT-Live hears the
continuous conversation; the app keeps timestamped transcript fragments for
captions and backend context without feeding captions back into voice.

`desktop_service.py` owns task routing, subprocess inference, action budgets,
follow-up pauses, result delivery and cleanup. `desktop_plan.py` is the current
adapter for `MiniMaxAI/MiniMax-M3.1-Flash` at Modular's configured endpoint. It
loads the UNO Q's existing private Modular credential from Torque settings.
Credentials are never passed in command arguments, model context or UI messages.
Its child environment contains only the required home/path/language/SDK paths.
Gemma/Jev remains a possible replacement decision adapter, not a required hop.

## Shared schemas

- [Context](schemas/context.schema.json): exact latest ask, source timings and
  revision, reference history, task interpretation, verified facts, completed
  action records and separate uncertain-operation records that forbid automatic
  replay. User words and model interpretations remain separate.
- [Decision](schemas/decision.schema.json): one tool name and exactly its typed
  arguments. A model cannot supply permissions, task identity or a lease token.
- [Command](schemas/command.schema.json): the trusted runtime stamps schema
  version, task ID/revision and a unique operation ID around that proposal.
- [Result](schemas/result.schema.json): a receipt binds the operation to its
  command digest and distinguishes a read, dispatch, verified window or verified
  file. Tool-specific data accompanies the receipt. Model prose is not evidence.

The executable contract is `torque.desktop_contract`; JSON schemas are its
reviewable interface artifacts. Future model adapters should emit the same
decision schema. Natural completion/question prose is whitespace-normalized and
bounded before validation. Effectful arguments are never truncated or coerced.

Key names are enumerated in the executable and published schemas, including
`Control_L`, `Return` and printable ASCII letters/digits. Duplicate keys and
aliases such as `Ctrl` or `ctrl+s` are rejected before dispatch. The existing
restrictions on global shortcuts still apply. Raw terminal keystrokes remain
blocked; `terminal_command` uses the existing shell authorization policy.

An invalid typed proposal gets at most one new model proposal, with bounded
validation feedback and the same request, reference context and observation.
The rejected proposal never reaches the executor. Cancellation or a changed
request prevents this correction; HTTP/network errors and possibly dispatched
actions are not retried. Model-call timing counts the correction separately.

Stopped tasks report completed tool steps, the number of drawn paths dispatched,
whether a saved file was verified, the actual failing tool and uncertain effects.
Drawing input alone does not verify the requested shape. The native status file
retains bounded decision/error metadata without arguments, captions, images or
credentials; a successful later task clears the previous failure.

For a Torque-managed rgbPaint document, a fully visible isolated canvas observation
also writes a private `runtime/desktop-documents/DOCUMENT/recovery.png` checkpoint
and metadata. This crops out window chrome and never includes the voice overlay
or another app. It does not send Ctrl-S, change `drawing.png`, or count as a
verified user save. Clipped/failed observations retain the earlier checkpoint
without claiming the latest state was captured. Only the latest checkpoint per
task is kept. Task cleanup records whether the app was still running, without
closing it. The existing reaper records exit status while its parent remains
alive; exits after that parent ends may still lack an exit record.

Recovery rollout validation (2026-11-08): 722 repository tests passed with 16
optional skips; 95 focused ARM64 tests passed without skips. Two real Modular
rocket draw/save trials passed in 22.611 s (6 model calls) and 26.642 s (7 calls).
These trials used synthetic voice delegation events, not a new OpenAI audio
session. The latter trial's checkpoint pixels match its saved PNG exactly, and
both new paint processes remained running after cleanup. A separate disposable
paint fixture confirmed that unsaved source data was unchanged while the canvas
checkpoint retained ink after an intentional SIGTERM; no model/audio calls were
used for that fixture. See `evidence/rocket-with-checkpoint.summary.json`,
`evidence/checkpoint-recovery-trial.summary.json` and
`evidence/recovery-update-final.summary.json`.

The earlier unsaved rectangle's process exited without a retained exit status.
Its task folder contains only the blank starter PNG, so that work was not
recovered and the cause of its exit remains unconfirmed. The new recovery and
lifecycle records apply to future owned-document work.

Document identity is separate from task permission. Selecting a previously
created paint window reconnects its private ownership manifest only when the
Linux PID/start tick/boot identity, bundled executable, window class, exact
document filename in the title and private file ownership still match. This
works across follow-up requests and frontend restarts. It never adopts an
untracked document solely from its title, nor rewrites the original owner/task ID.
Each follow-up obtains its own task/window lease; only a new document created
by the current task uses the routine project scope. Open/Save As to another
filename disables the managed paint helpers. Observations expose
`paint_tools_available` and `paint_document_reused` so the planner can choose
the appropriate tools. An unverified document stops before paint input and
returns the specific blocker without marking an unknown drawing effect.

The follow-up rollout passed 757 repository tests (16 optional skips) and 111
focused ARM64 tests. `followup_trial.py --execute` passed three separate cloud
planner/GUI requests on the UNO Q: open (8.988 s), draw without saving (33.487 s),
then save (9.436 s). All three used the same document/process and new task
receipts; leases were released between requests. Fifteen MiniMax calls took
53.869 s including settling. These were synthetic transcript/delegation requests,
with no new OpenAI audio session. The saved PNG was also inspected visually as
a rectangle. Evidence: `evidence/followup-trial.summary.json` and
`evidence/followup-rectangle.png`.

## Session diagnostics and responsiveness

Native desktop sessions now write private, bounded JSONL logs under
`native-voice/runtime/session-logs/`. The runtime status and final run summary
name the current log. Each session is capped at 1 MiB; reaching the cap or an I/O
failure is visible in status and does not interrupt the user's operation. Logs
are retained without automatic deletion. They contain timestamps, task and
operation IDs, safe key-gesture labels, command hashes, counts and timings.
Audio, transcript text, typed text, command contents, screenshots, raw provider
messages and credentials are excluded.

Planner events separate total request time from HTTP time, request/image/context
sizes and token counts. Tool events include execution, permission, window lookup,
capture, decode, paper detection and checkpoint timing. Live error events retain
validated technical code/type/parameter fields and correlate the client event
type through hashed IDs. Cancellation and timeout have distinct outcomes. The
original generic-error session cannot be reconstructed from these new logs.
Unknown Live errors still stop without audio replay; this update improves their
diagnostics rather than guessing their cause.

Each desktop task supplies an initial, authorized, bounded windows list locally.
The planner can use those IDs without a separate model lookup. Input tools return
a fresh post-action frame with `requires_new_observation=false`; the consumed flag
now explicitly refers to the prior input observation. Freshness checks, rendering
comparisons, process identity and human-input guards remain in the executor.

Paper detection uses row runs and four-connected region merging, with memory
bounded by active rows. Its threshold, clipping, component-area and ambiguity
rules match the previous pixel flood fill. Tests compare region bounds and exact
pixel counts against an independent detector, including near-white channel
alignment, disconnected diagonals, outlines and random images. It requires no
new system packages. The current model and permission defaults are unchanged.

The advertised tool list also follows the current observation: input tools are
withheld until an image/window observation exists, paint helpers require a
verified managed document, and terminals expose the dedicated command action.
Returned proposals are checked against that exact advertised schema before
dispatch. The original executor's checks remain in force.

Rollout validation: 781 repository tests passed with 16 optional skips, and 186
focused ARM64 tests passed without skips. On the same 640×448 synthetic fixture,
canvas detection fell from a median 779.642 ms to 12.327 ms (63.25×). The real
three-request open/draw/save workflow fell from 53.869 s and 15 model calls to
31.537 s and 10 model calls; drawing fell from 33.487 s to 12.496 s. These are
individual controlled runs, not percentile guarantees. The full log preserved
all 10 planner and 10 local tool timings. See `evidence/speed-after-followup.summary.json`,
`evidence/speed-followup-timings.summary.json` and `evidence/speed-followup.session.jsonl`.

A real GPT-Live fixture test also passed on a newly created, test-scoped paint
process, with room audio discarded, Bluetooth reply audio forwarded, final
session closure confirmed and audio state restored. Its diagnostic stop condition
uses reply text/audio rather than requiring a particular completion word.
Known optional history-compaction permission notices are logged separately from
fatal errors, matching the existing client's behavior. The original user-session
fatal error was not reproduced. One cloud HTTP request in the final voice test
took 5.761 s, so provider/network variability remains a latency contributor.

## Tools and permissions

The tool catalog exposes app discovery, visible-window metadata, registered app
launch, focus/observe/fit/close, click, printable ASCII typing, app-local keys,
drawn paths, owned-paint brush/save, task status/cancel, clarification, finish,
conversation end and overlay close.

Application inventory distinguishes desktop shortcuts from registered installed
launchers and project bundles. It never claims to inventory every executable or
package. Raw launcher commands and credential paths are not model observations.

`torque.desktop_authority` runs in the daemon behind private same-user IPC:

- Torque Desktop defaults to Full (always allow), with no approval prompts for
  its supported desktop tools. Scoped grants and executor checks still apply.
- Explicit Auto uses the existing routine policy for a task's own new rgbPaint
  document. Other application control requests a bounded scoped task grant through
  Torque's existing pending-approval mechanism. The native card exposes human
  Allow task/Not now controls; no model tool can approve a request.
- Ask/auto/full can be selected explicitly for the frontend. Saved defaults and
  normal Torque/fx policies remain unchanged.
- Grants bind task identity/revision, app/window scope, deadline and one-use
  operation identity/digest. A rejected, cancelled, expired or repeated request
  cannot dispatch. Existing shell approval remains in place.
- Human approval may move the cursor onto the card. The runtime waits for input
  release, refreshes the app image and compares geometry/pixels before using an
  earlier coordinate decision. An ordinary pointer move still cancels input.
- Active/cancelling leases block conflicting model work and runtime update
  fencing until cleanup/expiry. Disconnect and explicit cancellation revoke
  outstanding approvals. The local runner releases only its own held input.

The executor retains process/boot identity, focus, geometry, human-input,
image-freshness and single-use observation checks. `type_text` types in ordinary
applications; `terminal_command` requires a selected terminal with a ready shell
prompt. It clears the input line, types one bounded ASCII command and presses
Enter as one operation. If typing is interrupted, Enter is not sent and the
possibly partial input is not replayed. Dispatch does not prove command success.
Each command uses `policy.needs_approval('shell', session_mode)` for its exact
text, even after a broader desktop grant. Full skips the prompt; Ask/Auto show
the command with Run once/Not now. Shell launchers and terminal command launch
flags remain blocked. The planner must not run MCU/Arduino/service/boot operations
or send input to running programs/password prompts. This is cooperative
user-account X11 control, not an OS sandbox.

## Capture and task lifecycle

`window_capture.py` obtains the focused application's XComposite client pixmap.
It requests/relinquishes automatic redirection for that client only, queries the
extension version and uses the source window's Visual for pixmap RGB masks.
It does not change compositor settings or root-window redirection. Capture
failure/unsupported formats stop the task; no full-desktop screenshot substitutes.
This keeps the floating captions out of planner pixels without masking user data.

A changed spoken request pauses dispatch before the next effect and asks the
voice frontend to delegate its interpretation. Status and read-only app/window
catalog questions preserve the original task. A correction/new task cancels
owned pending work before a new task starts with reference context. Duplicate
delegations are serialized/coalesced; completed operations are not replayed.

Closing/ending voice cancels owned work first. A typed `overlay_close` or
`session_end` requests a short goodbye and waits for estimated playout plus a
quiet margin; playback is not proven by an API context acknowledgment. A
retracted close cannot arm after asynchronous cleanup. No automatic reconnect.

Each task has a 180-second deadline, up to 20 planning calls/32 tool calls,
25-second provider timeout (30-second subprocess wall limit), bounded images and
context, and no automatic provider retry. Inference children can be stopped
without leaving an inference thread blocked. GUI dispatch failures that may have
had effects are not replayed. A later summary failure retains prior verified
file/window receipts instead of discarding already-completed work.

## Validation and rollout

- A real standalone run through synthetic GPT-Live transcript/delegation events
  found rgbPaint, opened a private new document, drew a centered triangle through
  GUI input and saved it. Seven Modular calls, 21.38 s, verified saved hash and
  nonempty ink, no remaining desktop lease. The model chose the path; no triangle
  template or drawing pixels were injected. The saved image was visually checked.
- A second connected run drew/saved a centered diamond: seven Modular calls,
  24.263 s, verified file/hash/ink and cleanup. Both drawings remained visible.
- Earlier runs exposed a missing installed GTK decoder path and overlong finish
  prose. The former was fixed without installing packages; the latter is bounded
  only for non-executing prose. Earlier completed saves were not replayed.
- The capture fixture proved an overlay visible on the display, absent from app
  pixels, and a known black application marker preserved. Zero model/input calls.
- The native approval fixture tapped the real card, passed through the real
  broker, refreshed an identical image, delivered one authorized click to its
  separate owned test window and closed its fixtures. Zero model/audio calls.
- Unit tests cover schema rejection, scope/revision/owner/expiry, one-use grants,
  denial, cancellation, genuine approval versus existing grants, pointer/image
  refresh, preservation of side questions, stale-action blocking and duplicate
  delegation. Counts/hashes are in `evidence/standalone-rollout.summary.json`.

The SDK was activated with the normal unattended updater, from a frozen copy of
the installed release plus only the reviewed SDK changes. Unrelated working-tree
changes were excluded. Final release: `0.2.0-dc60e0317ffc`. Updater receipts verify
new daemon epochs, readiness, unchanged MCU boot, boot default, service config,
saved model/policy and credentials. No firmware upload or OS package operation.

## Real voice E2E follow-up

The next check used the actual native UI, original GPT-Live client, real
OpenAI/Modular services, Torque broker and physical duplex audio helper. A known
synthesized request was substituted for captured mic data; room samples were
discarded locally and never sent to either provider or recorded.

Real runs completed recognition → real GPT-Live delegation → app discovery →
rgbPaint launch/drawing/save → returned spoken confirmation → session close and
audio restoration. They took 56.074 s (seven Modular calls) and 40.2 s (five
calls). The latter confirmed the requested paint/triangle/save terms, returned
voice after the verified result, and finalized session usage. Both left zero
desktop leases/approvals and preserved the daemon epoch.

The first response spelled the machine-generated path aloud. A small frontend
speaking rule now keeps routine confirmations concise and reserves exact paths/
IDs for an explicit user request. The second real-voice run verified that rule.
The stricter retest exposed a late-transcript timing bug: another fragment of
the same utterance could pause for a handoff that never arrived. Same-utterance
updates now revoke the old scope, refresh the request/revision and discard the
old decision before replanning; a genuinely new ask still pauses for routing.
A regression reproduces the timing case, and the real-voice rerun completed in
45.35 s with seven Modular calls. The frontend now has a clean full-desktop
capability policy and receives verified quiet progress records, rather than
speculative narration based on tool names. Its final caption was visually checked.
Independent native allow/deny and pending-cancellation tests also passed, with
the rejected/cancelled fixture receiving no click. Current receipts are under
`evidence/live-audio-trial.summary.json` and `evidence/e2e-check.summary.json`.

At test time, Bluetooth audio was unavailable; the working fallback was the
wired headset route at 8% application gain. The microphone capture clock and
physical playback helper were exercised, but recognition of a real person's
microphone speech and acoustic audibility still need a person to check.
General app grounding, arbitrary complex tasks, physical touch accuracy and
broad acoustic reliability are not established by these fixtures. Realtime mini
remains conversation-only.

Open Torque Desktop or run `torque --desktop`. Suggested first live task:
“Find rgbPaint, draw a triangle, and save it.” The result stays visible.

Developer checks (each `--execute` is an explicit Linux fixture/task grant):

```bash
torque run ~/torque/projects/desktop-control/capture_check.py --execute
torque run ~/torque/projects/desktop-control/approval_check.py --execute
torque run ~/torque/projects/desktop-control/approval_check.py --execute --deny
torque run ~/torque/projects/desktop-control/approval_check.py --execute --cancel-pending
torque run ~/torque/projects/desktop-control/integrated_trial.py --execute
```

`live_audio_trial.py --execute --fixture PATH` uses owned synthetic 24 kHz mono
PCM16 speech (up to 30 seconds), the existing private OpenAI/Modular credentials,
the native card and real audio helper. It never forwards room capture bytes.
The fixture is prepared separately; its hash, counters and results are recorded
without saving room recordings, transcripts, provider headers or keys.

## Measured latency

A timestamped real-voice rerun completed in 41.55 s, including startup,
greeting/test wait, 4.52 s of synthesized input, the final spoken reply and
shutdown. After the last input audio packet, the window was verified at 8.72 s,
the saved file at 19.70 s and the first completion-reply PCM at 21.84 s.
Final backend result → first reply PCM was 0.64 s. Acoustic onset is not measured.

| Step | Planner roundtrip | Local tool | Combined |
| --- | ---: | ---: | ---: |
| Find app | 1.69 s | 0.81 s | 2.50 s |
| Open/verify app | 1.19 s | 2.71 s | 3.90 s |
| Select brush | 1.50 s | 1.66 s | 3.16 s |
| Draw path | 1.82 s | 2.73 s | 4.55 s |
| Save/verify | 1.49 s | 1.77 s | 3.26 s |
| Finish decision | 1.50 s | — | 1.50 s |

There was also 0.95 s of desktop runtime setup for this task and approximately 0.63 s
of request settling before the first planner call. Six planner roundtrips
totaled 9.19 s; local tools totaled 9.68 s. Planner timing includes process,
network, cloud decision and validation; local timing includes permissions,
execution, settling, capture and verification. These are one-run observations,
not percentile latency or isolated inference/gesture measurements. Raw stage
timestamps and action records are in `evidence/pipeline-latency.summary.json`.
