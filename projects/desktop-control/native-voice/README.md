# Torque Desktop — native UNO Q agent

A small native GTK3 voice card on the UNO Q's Linux desktop. It reuses the
existing voice clients, Media Carrier microphone/AEC helper, private credential,
Stack Sans Text font and **The Other You** personality. The connected version
uses GPT-Live 1 for voice and MiniMax-M3.1-Flash through Modular for desktop
planning, with orchestration and tools on the UNO Q. The Mac can be off.
Its reviewed SDK update adds the desktop contract/permission broker and CLI
entry point. No MCU sketch, service configuration or boot default is changed.

## Use

### Hybrid backend

Torque Desktop and Torque Voice now start Hybrid by default, at the user's
request. This uses agent-desktop for native accessibility while retaining the
existing capture/drawing fallback. The equivalent explicit command is:

```bash
torque run projects/desktop-control/native-voice/main.py --live \
  --python /home/arduino/torque/projects/live-voice-orb-2026-11-06/venv/bin/python \
  --desktop-backend hybrid
```

This starts the normal voice session. Models, endpoints, audio behavior and
permission defaults are unchanged. `--desktop-backend legacy` selects rollback
on the next launch; changing modes does not replay an old task. An already-open
frontend keeps its selected backend until reopened. Hybrid needs the
private [prepared CLI](../README.md#hybrid-accessibility-backend). Missing or
unusable accessibility is reported in observations while visual control remains
available. See the [rollout evidence](../../../docs/journal/2026-11-14-agent-desktop-hybrid.md).

### Voice controls

Open **Torque Desktop** on the UNO Q desktop/application menu; **Torque Voice**
is also available as an alias. Opening either connects the voice session
automatically; no extra tap is required. Keep quiet while the existing audio
preparation runs, then the short greeting signals that the conversation is ready.

- Startup connects once and listens hands-free. After ending a session or its
  five-minute limit, the card stays idle; tap the orb to reconnect explicitly.
- Your message is above Torque's reply. Each caption displays at most two lines
  of its newest text, with a leading ellipsis when older text is hidden. Full
  transcript context still reaches the agent. Idle is a 104×56 px pill; captions
  expand the card to 480 px width on the 640×480 screen. Error/approval details
  retain their readable scroll area; approval commands are never caption-clamped.
- GPT-Live captions show the latest exchange rather than all session text joined
  together. Starting a new ask clears the previous reply from the card; late
  fragments update their original exchange. Short backchannels do not split an
  unfinished request. Message boundaries are provisional timestamp-based groups,
  not a guarantee of speech endpoint detection.
- Hold the active ring for one second to end the conversation and return to
  idle. × closes the card after voice/audio cleanup.
- In GPT-Live 1, say **“Close Torque Desktop”** or **“Say goodbye and quit”**
  to close the whole app by voice. A typed backend decision requests
  one brief goodbye, waits for the reply's estimated playout plus a quiet margin,
  then uses the same session/audio cleanup as ×. “Stop talking” only interrupts
  speech. A correction such as “Wait, don't close it” cancels a pending exit.
  A failed/missing goodbye has a 15-second limit before cleanup, so closing does
  not hang or reconnect. “End this conversation” can leave the card idle instead
  of closing it. The legacy exact-command parser is not the full desktop route.
- The miniature orb reuses the original Thinking Orbs breathing, connecting,
  listening, weaving and working geometry. Its size and brightness respond to
  actual microphone levels, including while a reply is queued. There is no
  separate spectrum or level-bar row.
  It does not contain a Bluetooth/headphone graphic. This is display feedback;
  it does not change microphone gain, playback or voice-turn detection.
- Output defaults to the Media Carrier **LINE OUT** jack feeding the PAM8302.
  The compatibility `auto` choice also selects Line Out without Bluetooth
  discovery or fallback to another jack. The app does
  not present a device-selection dialog. A route is selected before each
  conversation and remains fixed during it. An output failure stops that
  session; a later tap rechecks the available route rather than replaying audio
  or silently opening another paid session.
- The normal system cursor stays visible, including over the card. Ordinary
  keyboard input stays with the underlying application. The overlay uses ring/×
  controls and does not take a global keyboard/keypad grab. The
  original full-screen **Live Voice Orb** launcher remains available with its
  existing keypad controls.

The model defaults to GPT-Live 1 and keeps the existing five-minute session cap.
The existing Realtime 2.1 mini client can be selected with `--model` at launch;
it has not received a new live test through this UI and remains conversation-only.

## Connected desktop capabilities

GPT-Live uses [client delegation](https://developers.openai.com/api/docs/guides/live-delegation)
to pass the current request/reference context to `desktop_service.py`. The cloud
planner emits one typed decision at a time. `desktop_tools.py` checks it through
Torque's permission broker before dispatching any GUI action.

- Find registered installed applications, desktop shortcuts and project bundles.
  These scopes are distinct; a missing desktop icon does not mean an app is
  uninstalled. The catalog is not a census of every package/executable.
- Launch a registered application and verify its window; list/focus/observe
  other visible application windows.
- Use scoped clicks, printable ASCII typing, app-local keys and drawn paths.
  Each input consumes a fresh focused-window observation. Human input, focus
  changes and changed images stop dispatch or require replanning.
- Open a fresh private rgbPaint document, select its brush, draw and save.
  Saved output goes under `projects/desktop-control/outputs/`. File/hash/ink
  checks are independent of the model's visual description.
- Continue a verified managed document in a later request, including after
  reopening the frontend. Process, executable and exact document-path checks
  reconnect the document with a new task/window grant. Opening a different file
  in that window disables the managed paint helpers until it is verified again.
- Query/cancel a task, end conversation or close this overlay by voice. Ending
  voice/closing the app cancels its owned task and cleans up input first.

Full (**always allow**) is the default for Torque Desktop. Desktop tasks still
pass through Torque's permission broker using scoped, single-use grants, without
approval prompts. Explicit `--permissions ask` or `--permissions auto` selects
that session's policy; saved settings and normal Torque chat keep their own
defaults. Auto permits routine operations in a task's own new rgbPaint document
and asks for broader application control. When approval is needed, the floating
card shows **Allow task / Not now**. After human approval, a fresh image must
match before an old coordinate decision can run.

The planner can correct one invalid typed proposal before execution. HTTP/network
errors and uncertain input are not retried. If a later step stops, the voice
model receives confirmed partial progress and save status, rather than inferring
that no drawing happened. Drawing dispatch does not establish shape accuracy.
Owned paint canvases also get a private recovery image after a fully visible
observation. This preserves a last observed canvas if the app later exits;
it does not mark the document saved or recover edits made after that observation.

Each GPT-Live desktop session also writes a private metadata log in
`runtime/session-logs/`, named in `runtime/status.json` and the final run summary.
It records planner/token/HTTP timings, local tool stages and safe Live error
codes with client-event correlation. It excludes audio, transcript text, typed
text, command contents and screenshots. Logs have a 1 MiB per-session cap;
logging errors are reported in status. The model continues to stop on unknown
Live errors without replaying audio. Local window-context prefill, consistent
post-action observation flags and faster paper detection reduce extra work.

Ordinary applications accept `type_text`. A dedicated `terminal_command` action
enters and submits one command at a ready shell prompt. It uses Torque's existing
Shell permission for that exact command: Full runs without a prompt, while
Ask/Auto show Run once/Not now. Interrupted typing never submits Enter or replays
the partial command. Command dispatch is separate from verified success.
Generic terminal typing/chords and shell launch flags remain blocked. The planner
must not run system/Arduino lifecycle or MCU/service/boot operations. General application accuracy
has not been established by the paint test. This is cooperative X11 control,
not an OS sandbox or a claim that arbitrary Linux tasks always succeed.

The original voice clients and libfx are unchanged. Gemma/Jev are not
dependencies; a future decision adapter can use the same contract. See
[the integration contract and rollout](../PHASE3.md).

## Current ask and reference context

`conversation_context.py` keeps bounded session memory separate from the card:

- `latest_ask` preserves the exact transcript fragments, source timing, a
  revision and provisional/truncated flags.
- `recent_history` keeps a bounded selection of earlier speaker messages as
  reference. Clearing a caption does not discard that history.
- `current_task` records an explicit backend interpretation separately from the
  user's words. Refinements preserve source requests and increment its version;
  an ordinary side question cannot rewrite the task by itself.
- `verified_facts` records actual runtime observations/results and provenance,
  never treating generated speech as evidence. `completed_actions` holds bounded
  execution receipts separately from those observations.

The delegation path captures this versioned packet, waits briefly for transcript
continuation, and pauses before input when the user speaks again. The backend
classifies a follow-up as status, cancellation, clarification or a changed task.
Status preserves the existing goal. A changed task cancels owned pending work
before starting its revision. Outdated results are quiet reference context.
The voice model already hears the audio; captions are not replayed into it.

The prompt now limits desktop membership claims to the returned names, marks a
list as complete/partial, and distinguishes a missing desktop shortcut from an
unknown installed-app status. Launch requests cannot be replaced by an unrelated
count lookup. These instructions improve grounding; they do not prove that every
live spoken answer follows them.

Memory is capped at 32 message groups and 32,768 characters of message text, with bounded
fragments and recent facts. Oversize requests are marked incomplete. It is reset
on a new connection and never written to status/evidence files. Status exposes
counts/revisions only. The app does not infer a new executable goal from each
pause. Task interpretation comes from a schema-checked model decision and never
changes permissions by itself.

The full desktop route interprets lifecycle requests through the planner's
`session_end`/`overlay_close` decisions, not caption regex execution. Goodbye
playout is estimated from the existing audio client; context acknowledgments do
not prove heard playback. The legacy reader/parser remains only for isolated
compatibility tests. The real voice API → planner → GUI → saved file → spoken
reply path has passed using synthesized speech and the physical audio helper.
Room capture was discarded locally. A real person's microphone recognition and
acoustic audibility still need a person to check.

## Developer commands on the UNO Q

```bash
torque --desktop
torque --desktop --permissions ask
torque --desktop --permissions auto
```

```bash
torque run ~/torque/projects/desktop-control/native-voice/main.py --live \
  --python ~/torque/projects/live-voice-orb-2026-11-06/venv/bin/python
```

`--audio-output line-out` is the default. Explicit `headset` or `bluetooth`
choices remain available; `auto` also selects Line Out. `--volume` defaults to
100% application playback gain; system/speaker volume remains under user control.
`--manual-start` is available when an explicitly idle launch is desired. The
desktop shortcuts use the normal automatic-start default.

Read-only audio/GUI prerequisite check:

```bash
torque run ~/torque/projects/desktop-control/native-voice/main.py --check \
  --python ~/torque/projects/live-voice-orb-2026-11-06/venv/bin/python
```

Synthetic UI-only preview, with no microphone, playback or API session:

```bash
torque run ~/torque/projects/desktop-control/native-voice/main.py --demo \
  --seconds 60 --demo-autostart \
  --python ~/torque/projects/live-voice-orb-2026-11-06/venv/bin/python
```

The GTK bindings and voice venv use the installed Python 3.13 ABI. The launcher
carries the active Torque SDK path through the existing interpreter handoff and
loads the installed GI distribution path. The font is registered in this
process, without modifying system font settings. There is no new OS package.

The normal-user installer adds `~/Desktop/Torque-Voice.desktop` and an
application-menu entry, validates them and preserves the old orb shortcut. The
optional `gio` trust-metadata command is skipped when absent; executable launcher
files are still installed. No administrator setup is required.

## Validation and boundaries

The synthetic native GUI rendered on the actual 640×480 X11 desktop. XTEST
tap/hold/close checks passed: tap starts the demo, hold returns to the small idle
pill and × closes it. The active underlying window retained keyboard focus
through those control interactions. Server-side X11 input-shape inspection found
only the two 44×44 px control regions for a short-caption card; the passive
caption area passes pointer input through. Long-caption scrolling explicitly
adds an input region. Idle CPU sampled 4.5% of one core over two seconds; this is
a small sample, not a peak-load or audio-performance guarantee.

Fifteen focused state/output-policy/animation tests cover wrapping, speaker order, geometry,
scroll bounds, stale caption clearing, independent error text, output selection,
Bluetooth preference, wired fallback and preserving volume between sessions.
Eight additional tests cover bounded shortcut facts, capability instructions,
delegation IDs, duplicate requests, audio pass-through, lookup failures and
discarding late results during close. Eleven exit tests cover command fragments,
negation/quotes, self-corrections, unrelated speech, farewell/audio timing,
cancellation, timeout and watcher cleanup. ARM64 checks and the full-suite result
are recorded with the rollout evidence. The current revision adds 14 context
tests for latest captions, history/reference separation, corrections, timing,
duplicates, bounds, reset and stale lookup delivery (including a busy socket).
The connected revision's test counts and source hashes are recorded in
`../evidence/standalone-rollout.summary.json`. A synthetic
native close sequence displayed the card and exited through its normal cleanup
path in 4.68 seconds, with no running client afterward and no audio/API session.
The context revision also rendered the actual native card with synthetic
rectangle/triangle exchanges: only the final exchange was visible, the original
request remained in history, and cleanup left no running client. Its cropped
demo screenshot contains no live conversation.

The automatic-start/mini-orb revision was exercised on the native desktop with
synthetic voice levels: no tap was needed to begin, microphone activity selected
the listening geometry, captured frames changed, and hold ended the session
without reconnecting or taking focus. This made zero model calls. The miniature
renderer uses the existing 20 px design profiles at a 20 FPS active cap; idle
remains at 5 FPS. The new live microphone feedback still needs the user's
physical listening check. Both Mac preview servers (8874/8875) were stopped at
the user's request and are not restarted by this native app.

The live audio preflight succeeded and selected Bluetooth without opening a
microphone or changing routes. The user subsequently confirmed back-and-forth
conversation through the native app. Its last completed-run summary also
confirmed final usage and no running voice thread after cleanup. Broad acoustic
quality, physical touch and heard wired-fallback output are not established by
that conversation. Synthetic screenshots contain no personal
conversation. Runtime/status summaries never contain caption text or keys.

Isolated capture now uses the application's XComposite client pixmap. A native
fixture proved its overlay visible on screen, absent from planner pixels, and
the application's own content preserved. Unsupported formats/capture failures
stop; there is no full-desktop screenshot fallback and no weakening of focus or
freshness guards. The connected cloud trial used seven Modular calls in 21.38 s
to discover rgbPaint, open it, draw a triangle and save a verified image. It used
synthetic Live transcript/delegation events: no microphone, OpenAI voice call or
playback. A separate native fixture tapped the real approval card, then verified
one authorized click and cleanup, with no model call.
