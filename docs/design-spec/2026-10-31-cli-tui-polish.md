# Torque terminal interface polish

**Date:** 2026-10-31, America/Los_Angeles

**Status:** Implemented and deployed on 2026-11-01 in release
`0.2.0-a9d389589d8d`, including the conversation viewport and real activity traces.
See the [conversation rollout](../journal/2026-11-01-conversation-ui-uno-q-rollout.md)
and [initial framework rollout](../journal/2026-11-01-real-tui-rollout.md).
The isolated [prototype](../../projects/cli-tui-prototype/README.md) remains
available for synthetic layout experiments.

## Purpose and scope

Make Torque feel like a coherent interactive chat application: readable
conversation output, a comfortable editor, clear activity and consistent purple
styling. Preserve the current `>` prompt and the voice recording/review flow.
The initial version used ordinary terminal scrollback with a small managed
input/status area. Follow-up review selected the full-screen conversation
viewport described under Installed layout below.

The original screenshot showed the previous Python CLI: purple branding and
labels, plain conversation output and an editable prompt. Its compatibility
path retains Python `input()`/readline and the small ANSI spinner. The enhanced
interactive path now gives prompt_toolkit ownership of input and rendering.

Torque's frontend and daemon are Python. A separate Node worker runs unmodified
libfx and the model integration. Local speech uses the existing native CPU
worker under Python control. This proposal changes frontend presentation and
input handling; daemon/tool permissions and MCU control retain their authority.

## Framework recommendation

| Option | Relevant capabilities | Fit for Torque |
| --- | --- | --- |
| `prompt_toolkit` | Editable prompts, history, completion, custom bindings, formatted text, dynamic toolbars and asyncio support | Recommended for polishing the existing chat workflow and voice transcript editor |
| Rich | Styled text, Markdown, syntax-highlighted code, tables and live displays | Useful for output formatting; choosing it alone still leaves the input/controller coordination work |
| Textual | Widget layouts, reactive state, styling, screens and inline application mode | Strong candidate if Torque becomes a dashboard with panels and a managed conversation viewport |

Recommend `prompt_toolkit` as the first rendering/input owner. It can replace
the hand-built prompt/spinner coordination while retaining the familiar
scrollback workflow. Textual is not restricted to full-screen applications,
but adopting its widget application model would be a larger design step here.
Rich can be considered later for richer answer formatting if needed.

Do not combine independently refreshing prompt_toolkit and Rich/ANSI live
renderers. One component must own cursor movement and input focus. Any later
formatting library should feed that renderer rather than run another display
loop.

## Proposed layout and styling

Illustrative ready state; brackets indicate the cursor, not literal UI text:

```text
Torque · MiniMaxAI/MiniMax-M3.1-Flash
Workspace: ~/torque    Device: ready

> Show a heart on the matrix.
Done.

────────────────────────────────────────────────────
> [cursor]
Ready                         /help · Ctrl-D exit
```

The input area has an explicit state. During work its status can become:

```text
⠹ Working · 4s                       Ctrl-C stop
```

Use the existing purple accent, ANSI palette index 141 / `#af87ff`, for Torque,
the model identifier, Workspace/Device labels and spinner. Keep response text
at normal contrast. Retain the terminal's background and monospace font; the
desktop's Instrument Sans setting is separate.

Print the compact header once. Keep the complete model ID when width permits;
wrap or stack fields cleanly at narrow widths. Abbreviate a home-relative
workspace as `~/torque` visually without changing the underlying configured path.
Use one subtle separator above the editor rather than boxes around every turn.

After reviewing the prototype, the user requested a table for the startup
details. The installed interface uses two columns: Model/model ID, Workspace/path
and Device/status. Purple labels/model and quiet borders preserve the existing
styling; long values wrap within their cells at narrow widths.

At narrow widths, stack Workspace and Device and shorten optional key hints.
The editor wraps text by display width, including wide/combining characters.
The interface should remain usable in an 80-column SSH terminal and the smaller
VNC terminal on the 2.8-inch display.

## Input and activity behavior

| State | Input/action | Visible feedback |
| --- | --- | --- |
| Typed ready | Edit text, Enter submits | `>` editor and compact ready hints |
| Voice preparation/recording | Automatic start; Enter finishes; Ctrl-C pauses | Existing preparation/sweep/listening messages and synchronized matrix cues |
| Recognition | Wait or cancel | Purple `Recognizing speech` spinner |
| Transcript review | Edit the prefilled buffer; Enter submits; Ctrl-C discards | Clear review label and the same editor |
| Agent working | Existing Ctrl-C stop/reset | Purple `Working` spinner |
| Assistant streaming | Read streamed text | Text above the input/status region, with no spinner overwriting it |
| Approval | Existing exact-action decision | Clear approval input; no competing spinner or voice capture |
| Error/disconnect | Read error; inspect/reopen as needed | Persistent concise message with transient activity cleared |

Accept one agent turn at a time. Disable Enter submission during work and retain
typed-ahead text as an unsent draft; finishing a turn must not automatically send
that buffer. An approval has its own input focus. Retain draft text through
focus changes. Pasted multiline text must remain one unsent
draft, with no submission caused by embedded newlines. Enter remains the send
key; an additional shortcut for manually inserting newlines is an open choice.

Use in-memory history for the UI session initially. Do not add persistent prompt
history files merely by adopting a library; existing engine history keeps its
current behavior. Completion may later expose known slash commands without
triggering model requests.

Keep the shipped 8 Hz spinner and its two truthful labels for the first polish
pass. Its timer is the frontend's observed wait duration, including on attach.
Detailed model/tool labels follow the separate activity contract. Receiving a
proposed tool call is not authority to describe an action as completed.

## Voice behavior

Preserve automatic recording on entry and after a completed reply, quiet
preparation, left-to-right opening sweep, Enter-to-finish, right-to-left closing
sweep and animated recognition dots. Recognition still occurs after recording
and requires editable review before a normal prompt is submitted.

Ctrl-C during unsent input pauses automatic recording for typed input. Silence,
agent errors and cancellation also pause it; empty Enter resumes. The renderer
must not capture stdin at the same time as the old select/readline loop.

Keep microphone cleanup, finite capture limits, 3× input boost/soft limiting,
worker refresh and release/program admission leases in the speech controller.
UI animation is not their lifetime owner. Preserve the daemon-owned voice cue
profile and its display priorities; the framework must not take the MCU away
from a foreground program or retained drawing.

## Frontend architecture

```mermaid
flowchart LR
    UI[Python terminal renderer and editor] <--> Controller[Python session controller]
    Controller <--> IPC[Serialized daemon connection]
    IPC <--> Daemon[Torque Python daemon]
    Daemon <--> Engine[Node and libfx]
    Controller <--> Speech[Local CPU speech components]
    Daemon --> MCU[MCU display and device coordinator]
```

The renderer owns terminal input, focus, styles and repainting. A frontend
controller owns the conversation/voice state machine and emits bounded UI
events. Backend execution, permissions and existing epoch checks stay in their
current layers. UI events describe observable state rather than model reasoning.

Use the framework's event loop for rendering and input. Existing blocking IPC
and speech work need an adapter or controller worker so they cannot freeze the
renderer. Serialize requests on the existing `Connection`; its counter and
socket stream must not be shared concurrently across UI and recording threads.

Enter/interrupt actions become controller events. Recording reads those events
instead of independently polling stdin. Cancellation must reach the existing
cleanup owner: keep routing restoration and worker teardown, and show Stopping
until cleanup finishes. Do not report reset success merely because the user
pressed a key.

Replace the legacy spinner thread and readline hook on the enhanced TTY path.
Route assistant deltas and approved permanent output through framework-aware
printing; use mechanisms such as `patch_stdout` for incidental background
output during prompts. Do not implement a second direct ANSI draw loop beside
the framework.

Coalesce status repaint requests and bound transient UI queues. Preserve the
order and exact content of received assistant deltas. Do not coalesce away text
or approval events. Keep the existing explicit warning for a daemon event-ring
gap; a missed event must not trigger another model request or repeated tool.
Avoid storing a second unbounded transcript in the client when terminal
scrollback already owns displayed output.

## Compatibility and deployment

Keep `torque`, `torque --voice`, `ask`, `attach` and existing slash commands.
Non-TTY output, `TERM=dumb`, redirected output and JSON commands retain a plain
path. Respect `NO_COLOR`; do not make cursor control sequences part of JSON or
assistant stdout. Preserve terminal state on normal exit, EOF, exceptions and
interrupts, with ASCII fallback where required.

Adding a framework introduces a dependency change. The current updater
explicitly rejects new dependency declarations in ordinary source updates.
The implementation adds an explicit `--frontend-bundle` preparation path for
the reviewed prompt_toolkit 3.0.53 and wcwidth 0.2.13 pure-Python wheels, with
pinned SHA-256 hashes. Only those additions are allowed; existing requirements,
build tools and unrelated dependency versions cannot change through this path.
Installation takes place offline in an isolated home-directory seed before the
normal managed build and activation. Ordinary dependency changes still fail
without that explicit bundle; the active environment is never edited in place.

After bundle preparation, use the supported normal-account rollout/recovery
workflow. Preserve service policy, user settings, firmware identity/boot, Arduino
boot default, recordings and credentials. This UI feature requires no firmware
upload, Arduino app replacement or Node engine rewrite.

## Implementation stages and acceptance

1. Build an isolated UI prototype with synthetic conversation/events. Validate
   layout, wrapping, purple styling and terminal restoration before connecting
   it to real prompts or microphones.
2. Integrate typed chat and approval input, with a single rendering owner and
   existing plain-output fallback.
3. Integrate the voice controller and editable transcript using the same editor;
   replay existing saved audio for tests before requesting fresh live trials.
4. Prepare the reviewed dependency/runtime bundle, validate it on the UNO Q and
   deploy only after existing work is idle.

Required checks include streaming without duplicate/lost deltas, typing/paste
during repaint, narrow and resized terminals, prefilled transcript editing,
separate review/submission, exact-action approval focus, Ctrl-C in every phase,
EOF/disconnect, epoch changes, busy drafts and no automatic replay. Test silence
and cancellation without repeated automatic capture. Verify that UI stalls do
not prevent microphone cleanup and that idle/active leases retain their update
admission behavior.

Use framework input/output test facilities plus real SSH/VNC-terminal checks.
The prototype should demonstrate responsive spinner/input rendering while
synthetic blocking work runs; do not confuse UI refresh timing with model or
speech latency. Live program-output tracing, richer Markdown rendering and
dashboard panels can be designed as follow-up features.

### Local Bash and tmux workflow

Use this Mac for the first interactive prototype. Run a clean Bash session
inside a dedicated tmux server with its own temporary socket and configuration;
disable shell history writes. Keep the prototype separate from existing terminal
sessions and the installed Torque runtime. The harness should print an attach
command so a person can review and interact with the same session.

Drive the dedicated pane with tmux key input, capture its rendered output and
resize its window. Start at 80 columns by 24 rows, then test 40 by 16 and other
narrow sizes representative of the small display. Exercise typing, editing,
multiline paste, streaming text, spinner updates, approval focus and Ctrl-C while
synthetic work runs. Use literal key input for text and explicit key events for
Enter and interrupts. Combine pane captures with manual review of animation and
terminal restoration; a captured frame alone does not prove either.

Synthetic agent and voice events should cover the UI states without invoking a
model, opening a microphone, changing services or controlling the MCU. Shut down
only the harness's own session/server when finished. Local feasibility has been
checked with tmux 3.4 and Bash 3.2: key input, output capture and resizing from
80 by 24 to 40 by 16 all worked. This checks the terminal harness, not the TUI
implementation.

The Mac currently has Python 3.14; the board uses Python 3.13 on Linux ARM64.
Local interaction tests therefore complement the later target-Python,
SSH/VNC-terminal and board microphone/lifecycle checks; they do not replace them.

## Follow-up review

### Local conversation layout experiment

After using the installed interface, the user reported that the horizontal rule
and empty editor above the working status obscured the reply hierarchy. They
provided a Codex screenshot and requested a simpler layout experiment in local
tmux before further deployment.

The new [conversation prototype](../../projects/cli-tui-prototype/conversation.py)
places shaded submitted messages and the spinner/reply in the conversation area,
with one fixed shaded draft composer at the bottom. It removes the intervening
horizontal rule. The table remains at the start of the conversation and scrolls
away when space is tight. User markers and activity retain purple accents;
assistant text stays at ordinary contrast. An observed-duration note appears
after the synthetic reply.

Page Up/Down browse history without changing the draft. During work, the bottom
composer is explicitly a follow-up draft and Enter cannot submit it. Approval
temporarily uses that bottom input area and restores the retained draft afterward.
Voice preparation, listening and editable review are simulated through the same
input owner.

Subsequent local refinements put a purple ASCII Torque wordmark above
the table and rename its first field to `Model`. The user selected the FIGlet
**Ogre** rendering (33 columns × 6 rows). Short/narrow windows use a
one-line wordmark. `/model` or F2 opens a highlighted model picker: Up/Down (or a
number) chooses a row, Enter applies it and Esc cancels. Opening/closing the
picker preserves the draft; selection immediately updates the Model field.

An optional live mode now connects this local layout to Modular Cloud through
the same pinned, unmodified native libfx version. It offers visible models with
known metadata and real streamed text/multi-turn history, while advertising zero
host tools. Credentials and temporary session files remain outside the checkout.
Mock voice/approval demos are disabled in live mode. See the
[local live verification](../journal/2026-11-01-local-live-terminal-preview.md).

This experiment used a full-screen viewport/alternate screen instead of ordinary
shell scrollback, and retained at most 80 messages / 32,000 text characters in
memory. The later production integration below expands that bounded display
budget. The local tmux check covers message/activity order,
composer position, 40-column wrapping, Unicode paste, history navigation,
approval/voice focus and terminal restoration.

### Installed layout

The selected implementation uses a full-screen prompt_toolkit conversation
viewport, a fixed shaded composer, Ogre wordmark, Model/Workspace/Device table,
and Alt-Enter for manual newlines. Page Up/Down browse the bounded display
history (400 messages / approximately 256,000 text characters); engine history
remains separate. The arrow-key model picker applies only daemon-confirmed
choices and retains the draft. Real model/tool metadata appears above the reply
with counts, timings and permission outcomes. Long write approvals show their
path and byte count first; Tab opens readable exact-action details.

Wrapped text is cached and the transcript window skips preferred-size content
measurement, avoiding repeated work on long approvals. Render-event failures
exit visibly instead of leaving input waiting. Richer Markdown, dashboard
panels and live managed-program output remain follow-up work. The existing
voice capture/review key meanings remain the baseline; its next presentation
pass is described in the [voice spec](2026-10-31-cli-voice-input.md#voice-presentation-follow-up-proposed).

Sources: [prompt_toolkit overview](https://python-prompt-toolkit.readthedocs.io/en/master/),
[input, toolbars and asyncio prompts](https://python-prompt-toolkit.readthedocs.io/en/master/pages/asking_for_input.html),
[framework testing](https://python-prompt-toolkit.readthedocs.io/en/master/pages/advanced_topics/unit_testing.html),
[Rich](https://rich.readthedocs.io/en/stable/introduction.html),
[Textual application and inline modes](https://textual.textualize.io/guide/app/).

Related Torque references: [terminal feedback](../terminal-ui.md),
[agent activity design](2026-10-30-cli-agent-activity.md),
[voice input design](2026-10-31-cli-voice-input.md), and
[runtime updater](../../packages/session/src/torque/update.py).
