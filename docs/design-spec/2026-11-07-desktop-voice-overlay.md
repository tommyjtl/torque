# Torque desktop voice overlay

**2026-11-14 caption revision:** the user requested a maximum of two visible
lines for each of the user and assistant captions. Show the newest text with a
leading ellipsis, keep full agent context, and retain full error/approval-command
review. This supersedes the earlier untruncated caption/scroll presentation below.

**Date:** 2026-11-07, America/Los_Angeles

**Current status, 2026-11-08:** the [standalone implementation](../../projects/desktop-control/PHASE3.md)
now connects GPT-Live 1 to the cloud planner, local desktop tools and Torque's
permission broker. Shared versioned schemas, isolated window capture and native
approval controls are implemented. Real voice-model round trips with synthesized
speech, physical audio-helper clocks, draw/save, returned speech and cleanup
passed, along with native capture/approval fixtures. Real-person microphone
accuracy and acoustic audibility still need a person to check. The dated revisions below preserve the earlier design stages;
statements that integration was deferred describe those stages.

**Permission default revision, 2026-11-08:** per the user's later request,
the native Torque Desktop frontend now defaults to Full (always allow).
Explicit `--permissions ask` and `--permissions auto` override it for a launch.
This supersedes the earlier Auto default below for the native frontend; normal
Torque chat's saved policy and the stopped HTML previews are unchanged.
Task scope, freshness, cancellation and one-use operation checks remain active.

**2026-11-08:** an [interactive HTML preview](../../projects/desktop-control/ui-preview/README.md)
now exercises the floating card with synthetic captions,
task/approval states, interruption, tap/hold and close interactions. Thirteen
browser checks passed, including narrow layouts and reduced motion. This is a
presentation prototype; native focus, input routing and capture isolation remain
unvalidated. Production desktop integration is still deferred.

**User revision, 2026-11-08:** Auto is the default unless the user explicitly
selects another approval mode. The preview remembers that choice. Remove the
visible routine status heading and empty caption rows; use the dotted indicator
for routine state. Idle is a small dots-only pill, expanding only for actual
captions or approval details. The earlier status-line layout below has been
updated to this direction.

**Caption width revision, 2026-11-08:** retain both the user's message and
Torque's reply, in that order from top to bottom. Use only the 480 px floating
card, clamped to the screen; the caption-bar alternative is removed. Wrap text naturally
instead of truncating it with an ellipsis. The dots-only idle, hidden routine
status heading and Auto default remain.

**Native voice implementation, 2026-11-08:** the separate
[UNO Q GTK overlay](../../projects/desktop-control/native-voice/README.md) is
installed as Torque Voice. Synthetic native controls, rendering, focus and input
shape were checked. Per the user's additional direction, audio output prefers
Bluetooth and falls back to wired headphones, with a small route symbol and no
device-selection prompt. The original full-screen orb is preserved. The native
listening test was initially deferred and later confirmed through back-and-forth
conversation. Physical touch, desktop automation/capture and production
permission integration remain separate.

**Native interaction revision:** opening Torque Desktop starts the voice
conversation automatically once. The user no longer needs an initial tap. The
small indicator now reuses the original orb animations with microphone-driven
visual feedback; the Bluetooth/headphone graphic and separate spectrum bars are
removed. Hold still ends a conversation and leaves the card idle, with no
automatic reconnect. Normal cursor visibility and automatic audio routing remain.

**Read-only information revision:** the native GPT-Live 1 session now has a
client-delegation reader for desktop shortcut names/counts. It does not receive
screen pixels, open-window information or system control. This answers the
initial desktop-icon question while the scoped executor/permission integration
remains separate. Reader/protocol tests passed locally and on ARM64; the user's
next screenshot confirmed the correct spoken shortcut count. Realtime mini
remains conversation-only.

**Voice self-close revision:** an explicit “Close Torque Desktop” or “Say goodbye
and quit” request closes this overlay after one brief farewell and estimated
playout. User transcript matching is bounded and local, with a short correction
window and cancellation support; assistant text cannot authorize the action.
“Stop talking” remains an interruption. This adds no other application control.

**Latest ask/reference context revision:** the native GPT-Live connector now
keeps timestamped, bounded session memory separately from visible captions. The
card shows the latest exchange. The backend packet contains the exact latest
ask, recent history, explicit versioned task interpretation, verified shortcut
facts and a separate (currently empty) completed-actions field. A new utterance
alone does not rewrite an active task; semantic refinement is an explicit future
planner call. Lookup results are checked against the request revision under the
socket write lock, with superseded/provisional results returned as quiet
reference context. This does not enable desktop execution. No transcript memory
is written to status files or persisted between sessions. Grouping remains a
provisional UI heuristic because Live does not emit completed-turn boundaries.

## Intent and agreed direction

Keep the desktop and target application visible during conversation and desktop
work. Present a small overlay with a purple dotted ring, the user's message,
the assistant's spoken reply and icon-based activity feedback. Routine activity names are available
to assistive technology, without a visible status heading, numbered steps or raw
tool names. The user requested consolidation of
this UI before starting the production desktop integration.

The desktop model loop is already an isolated, verified triangle experiment;
see [its architecture](../../projects/desktop-control/PHASE2.md) and
[evidence](../../projects/desktop-control/evidence/RESULTS.md). Its operator grant
does not yet connect to production Torque permissions. The current Live Voice
Orb has separate voice transports and a full-screen Pygame presentation at
`projects/live-voice-orb-2026-11-06/`. The proposed desktop overlay uses those
voice/session concepts without treating the existing full-screen window as an
overlay or claiming that its acoustic behavior has been validated here.

## Presentation contract

Proposed initial layout on the 640×480 UNO Q display:

```text
Idle:       ╭─────────╮
            │  ◌   ×  │
            ╰─────────╯

Captions:   ╭──────────────────────────────────────────╮
            │  ◌  You     Draw a triangle.          ×  │
            │     Torque  There. One very respectable  │
            │             triangle.                    │
            ╰──────────────────────────────────────────╯
```

The small indicator now uses a miniature version of the original orb animation,
with microphone-driven motion. It has no device glyph or separate spectrum row.
Status and actual spoken captions have distinct meanings; no permanent visible
status headline is needed.

Starting visual defaults, to assess in the preview:

- Bottom-center placement, roughly 104×56 px while no captions are present. With
  captions, the floating card is 480 px wide and about 68 px tall before longer
  text needs additional lines. Keep a 12 px edge gap.
  Clamp width to the display with readable margins. Placement must be movable
  or adapted when it obscures a target; compatibility testing precedes the final
  placement decision.
- Flat dark card, modest rounded corners, subtle border, no blur dependency.
  Use the existing purple `(175,135,255)` and Stack Sans Text assets; roughly
  readable caption text. An opaque background is an acceptable compositor
  fallback if transparency is unavailable.
- No visible status line. Retain both speaker rows with subtle You/Torque labels;
  hide each row when empty. Let text
  wrap rather than using horizontal clipping or ellipses; the card may grow for
  longer replies. Short replies fit the stable minimum card height. Do not turn
  the overlay into a scrolling conversation history.
- No banner, model table, FPS, raw/boosted bars, numbered trace or button row in
  this compact presentation. The ring may reflect the existing sent-audio level
  while listening. Changing microphone gain, VAD or echo suppression is outside
  this UI work.
- A subtle × retains explicit whole-program close. Its touch hit area and the
  ring's hit area must be larger than their visible marks. Avoid invisible
  interaction over unrelated app controls.
- Keep the normal system cursor visible, including while pointing at the card.
  Do not reuse the previous full-screen orb's blank-cursor policy.

The existing full-screen voice launcher remains available while the separate
overlay prototype is evaluated. It is not silently replaced during design work.

## State model

Use independent voice/session and desktop-task tracks. A user can speak while
the desktop task is planning or executing; one `working` flag cannot represent
both correctly.

| Track | States |
| --- | --- |
| Voice session | Idle, connecting, active, disconnecting, expired, failed |
| Speech | Quiet, user speaking, assistant speaking |
| Desktop task | Idle, planning, proposed, awaiting approval, executing, verifying, completed, cancelling, cancelled, failed |

Derive presentation from these states with stable priority: approval or failure,
then cancelling/disconnection, active desktop work, then ordinary speech/ready
feedback. A microphone animation must not hide a pending approval or error.
Transcript updates continue independently of the icon state. Keep a visually
hidden live status description for assistive technology.

| Situation | Suggested visible feedback |
| --- | --- |
| Idle/disconnected | Quiet dots; no empty captions |
| Connecting | Slow rotating dots |
| Listening | Dots react to the existing audio level |
| Planning/proposal/execution | Busy dotted ring; details stay in task metadata |
| Verifying | Busy ring continues until verification completes |
| Approval | Paused dots/attention icon and scoped approval details, when Ask first is selected |
| Verified completion | Brief check in the ring, then return to listening if connected |
| Cancelling | Stopping animation until owned input and work are released |
| Cancelled/failed | Pause/error icon; any actual spoken explanation is captioned |
| Session cap | Return to idle after cleanup; caption an actual spoken explanation if present |

A status is a description of a lifecycle event, not a transcript. Do not place
“Saved.” in the assistant caption unless that wording was actually sent through
the voice response path. Completion requires verification, not a model claim.

## Events and wording

Normalize events once for the overlay and terminal. The UI maps them to labels
and animations; the backend determines their order and outcome. Define stable
phrasing for common operations rather than a hard-coded drawing sequence.

| Source | Event family | Meaning |
| --- | --- | --- |
| Voice client | Session connected/ended, user/assistant caption partial/final, speech/playback activity | Actual session, caption and audio feedback |
| Planner | Request started/finished/failed | Planning activity only |
| Permission owner | Approval requested/resolved | A scoped pending decision, not authorization inferred from speech |
| Executor | Action proposed, started, completed, rejected, interrupted | Distinguish an intention from dispatched/completed input |
| Verifier | Check started/passed/failed | Evidence for the saved/done label |
| Task owner | Cancelling/cancelled/completed/failed | Final task lifecycle |

Future desktop events should carry a version, task/run ID, monotonic sequence,
action ID where relevant, type, phase/outcome and bounded public label/detail.
Ignore old-task or out-of-order updates. Keep voice captions separate from the
metadata-only activity stream; never include credentials or private model
reasoning. Do not persist microphone audio, unsent text or live captions merely
to drive this presentation. Synthetic captions may be used in preview evidence.

The current prototype prints model proposals before sending them to the worker.
Those lines are not a reliable action-start signal. Production activity needs
executor acknowledgement after permission/freshness checks and completion after
the actual result. A stale rejected proposal should produce replanning feedback,
not another completed “Saved” activity.

Recommended starting speech policy: one short acknowledgment, then a brief
result or a necessary approval/error explanation. Keep detailed stage progress
visual. The earlier narration-choice question has not received a specific option;
this remains a proposed default rather than a confirmed per-stage narration
preference. Preserve the user's conversational personality for ordinary replies.

## Interaction contract

Proposed desktop-mode controls, to validate before changing the launcher:

- Auto is the default. A deliberate Ask first choice is remembered until the
  user changes it. Auto skips the preview's confirmation stop; Ask first waits
  for explicit Allow once/Not now. These preview settings do not change the real
  Torque configuration or replace its permission owner.
- Opening the native app starts one voice session automatically. After a session
  ends, tap the idle orb to reconnect. Once active, conversation is hands-free;
  an ordinary tap does not submit another turn. `--manual-start` is an explicit
  diagnostic override, not the normal desktop behavior.
- Hold the active ring for one second to end the linked conversation and request
  cancellation of its own desktop task, release owned input and return to idle.
  The full-screen orb currently ends conversation only; linked desktop-task
  cancellation is new proposed behavior, not existing implementation.
- × requests whole-program close through the same cleanup path. Preserve the
  target application's document and leave its window available on cancellation.
- The dedicated keypad's volume knob and session controls are candidates for
  reuse. Verify that leased keypad events do not also trigger shortcuts/typing
  in the target app. The current `torque.input.Keypad` is explicitly passive:
  its project lease does not suppress normal desktop delivery or take an OS
  input grab. Carrying over number-key model/exit bindings as exclusive overlay
  controls is therefore not accepted. Start the preview with ring/× interaction.
  Do not install a global keyboard hook or consume ordinary
  keyboard digits/Escape from other applications to implement this UI.
- Ordinary pointer/keyboard intervention keeps the executor's existing handoff
  semantics. Overlay interaction must coordinate cancellation or pause before
  requesting focus; it must not cause a false target-window failure followed by
  automatic replay. A one-second end gesture may follow an earlier input handoff.

Approval can expand into a readable details surface only after execution is
paused and owned input is released. It must identify the scoped operation and
target and route the answer through Torque's actual request/epoch/approval flow.
The passive card may announce approval but cannot manufacture a permission grant.
Recognized “yes” is not an automatic approval mechanism. Preview approval controls
must be clearly synthetic and have no execution path.

## Focus and capture are acceptance gates

The passive status/caption area must not activate or take keyboard focus from
the controlled application. Pointer input should pass through areas that are
not actual controls. Isolate the ring, × and explicit approval controls as needed.
An always-on-top appearance alone does not establish these properties.

The current runtime compares full captured pixel hashes before dispatch. Animated
dots and changing captions appearing in those captures could make every frame
stale. They could also leak conversation text to the desktop planner.

Before real integration, demonstrate a capture route that excludes the overlay
while preserving the target application's geometry, content and coordinate
mapping. Do not simply weaken freshness validation or turn off focus checks.
Evaluate a native non-activating overlay and target-window capture separately
from the current full-screen renderer. The implementation/backend choice is not
accepted until measured with the installed desktop stack.

## Implementation order

1. **UI contract:** this document fixes visual roles, parallel states, event
   meanings and proposed controls. Adjust layout/verbosity based on user review.
2. **UI-only preview:** a separate on-demand prototype with synthetic captions
   and events. Exercise idle, listening, planning, execution, verification,
   approval, completion, cancellation and failure. No microphone, paid API,
   desktop input, MCU action or production permission changes.
3. **Desktop compatibility check:** use an owned empty test window to measure
   focus, input routing, capture isolation and rendering overhead. Report blockers
   instead of changing compositor/services, boot defaults or freshness policy.
4. **Real task activity:** feed verified worker/planner lifecycle events into the
   accepted presentation while retaining the explicit experimental task grant.
5. **Production permission and voice integration:** expose tools through Torque's
   existing policy/approval owner, then connect the existing voice transport and
   transcript events. Keep normal chat desktop access opt-in. Preserve the model
   lock, five-minute session cap, personality, output selection and audio cleanup.

There is no need for a new paid voice session to validate the overlay layout.
This document does not change CPU Zipformer CLI voice input, its transcript
review, matrix cues, MCU programs or desktop services.

## Preview acceptance

- Readable at 640×480 with long/partial/synthetic captions, stable dimensions and
  no raw tool name or debug counter. Verify placement and target occlusion.
- Exercise the full state matrix, simultaneous speech/task updates, late events,
  repeated proposals and a stale rejection. Never show a verified result early.
- Show a status update within 100 ms of receiving the corresponding local event;
  measure CPU and frame timing with a 30 FPS animation cap rather than a busy
  loop. These are proposed preview targets, not measured performance claims.
- Passive appearance/animation/caption updates do not change target focus. Actual
  overlay controls produce an intentional pause/cancel/approval interaction.
- For a static owned target, captures are unchanged with the animated overlay
  visible; no overlay/caption pixels reach planner images. Validate crop origin
  and any rendering/capture coordinate transforms.
- Exit, session expiry, task cancellation, transport loss and preview approval
  cancellation leave no held input, leaked preview process or continued work.
- Save screenshots only from the explicitly synthetic preview. Keep a person's
  assessment of screen readability/touch separate from software assertions.

UI acceptance precedes production `torque --desktop` implementation and any
change to the installed voice launcher.
