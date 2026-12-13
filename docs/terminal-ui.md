# Terminal feedback

The interactive `torque` and `torque --voice` frontend uses prompt_toolkit when
its pinned dependencies and a Unicode terminal are available. Startup details
appear beneath the purple Ogre ASCII wordmark in a compact two-column table:
Model/model ID, Workspace/path and
Device/readiness. Long values wrap within their cells. Purple labels/model and
quiet borders retain the terminal's existing background and monospace font.

The editor grows for multiline input. Pasted newlines remain one unsent draft;
Alt-Enter inserts a newline manually, and Enter submits. During a running turn,
typing edits your next draft, but Enter does not queue or automatically submit it.
Approval and model-selection prompts have separate input focus and preserve
that draft. `/model` or F2 opens the arrow-key model picker at a typed prompt:
Up/Down chooses a row, Enter selects, Esc cancels. The Model field updates only
after the daemon confirms selection. History is held in memory for the frontend
session only.

Write approvals initially show the tool, filename and byte count. Tab opens a
readable exact-action view with the proposed file content and normal newlines;
Tab or Esc closes details. Other short action arguments remain visible directly.
The yes/no decision still applies to the original request/session token and
unchanged arguments. Expanding or hiding details never grants permission.

The enhanced view owns a scrolling conversation viewport with shaded submitted
messages and a fixed shaded composer at the bottom. There is no rule or empty
editor between the submitted message and its activity/reply. Page Up/Down browse
the viewport while retaining the draft. The display keeps up to 400 messages
with a bounded text budget; older display text is trimmed with a notice. The
engine's durable conversation history is preserved independently.
The viewport fills available space without measuring the full transcript as
layout content. Wrapped lines are cached so long code and approval payloads do
not require repeated character-by-character work on every animation frame.

Actual model and host-tool activity appears with paths, timings, result counts,
success/failure and token counts when reported. Model phases come from verified
libfx lifecycle hooks; executing tool phases are emitted by the daemon only
after its validation and permission checks. Approval waits do not imply execution.
Raw hook bodies, reasoning, file contents, shell commands and program arguments
are excluded from progress labels. The activity snapshot is bounded to 16 rows;
event gaps restore that current snapshot without repeating a prompt or effect.

Assistant deltas remain separate from the progress metadata and are appended
exactly once to the current displayed reply, including original code newlines.
One controller thread owns the existing serialized daemon connection and all
effectful operations; one event loop owns input and rendering. UI refreshes do
not make model requests, retry prompts or grant permissions.

Voice mode uses a fixed status panel for preparation, matrix sweeps, listening
and recognition; the empty editor is hidden until review. `Speak now` shows
captured speaking time and a raw-input level meter with a clipping indicator.
Numeric measurements are rate-limited and coalesced outside the output queue;
audio never enters the renderer. Recognition uses the purple spinner. Paused,
empty-input and failure states retain clear retry/text-entry hints, without
appending each transient phase to conversation history.

Voice mode keeps its microphone lifecycle, automatic preparation,
matrix sweeps, Enter-to-finish, recognition and editable review. Ctrl-C pauses
unsent voice input and discards its transcript. If you already typed a draft
during a reply, automatic recording pauses so the draft can be sent or cleared.
Capture/recognition errors close their resources and wait for explicit Enter to
retry; they never restart capture automatically after failure.
Ctrl-C during agent work still uses the verified reset path; leaving a running
turn with EOF detaches the frontend without resending or cancelling the turn.

`--plain` selects the original line editor. Non-TTY/`TERM=dumb` and ASCII-only
terminals also retain that path. `ask`, `attach`, JSON and other command output
keep their existing behavior. `NO_COLOR` disables colors in both presenters.
The following describes the original presenter, also used by command-oriented
output and standalone speech examples.

Torque uses a purple accent for the `Torque · MODEL` header, the Workspace and
Device labels, and its working spinner. Chat and editable voice drafts use the
ASCII prompt `> `.

While the agent is working, a single updating row shows a rotating spinner,
`Working`, and elapsed time observed in the current view. Voice transcription
uses the same widget with `Recognizing speech`. The animation runs locally at
8 frames per second while blocking work continues; it does not make model calls
or retry operations.

The row clears before assistant text streams, errors print or approval input
appears. Tool start/end boundaries allow it to resume during later work in the
same turn. It disappears when the turn finishes. Ctrl-C and exceptions clear
the row before the existing cancellation/error handling runs. The spinner does
not alter permissions or approve an action.

Colors and animation use terminal capability checks. Redirected output and
`TERM=dumb` use plain output without spinner cursor controls. `NO_COLOR` disables
purple accents while preserving a suitable terminal's plain spinner. Narrow
terminals truncate the label to keep the indicator on one row. An ASCII spinner
is used if the stream cannot encode the Unicode frames.

Elapsed time starts when this frontend begins observing work. An attached view
does not infer time before attachment. The enhanced view adds the model/tool
phases described above; live managed-program output remains later work in the
[agent activity design](design-spec/2026-10-30-cli-agent-activity.md).
