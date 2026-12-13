# Torque terminal layout prototypes

A runnable local version of the [TUI design](../../docs/design-spec/2026-10-31-cli-tui-polish.md).
Uses prompt_toolkit with a growing editor, a purple 8 Hz spinner, and one
input/rendering owner. Session details appear in a compact
two-column table with wrapped values and purple labels/model. A compact purple
ASCII Torque wordmark in the user's selected **Ogre** font sits above it; the
first table row is `Model → model ID`.
The banner collapses to one line for short/narrow terminals. Retains terminal
background/font.

The Ogre rendering is stored as fixed text (33 columns × 6 rows), so neither
FIGlet nor pyfiglet is required at runtime. The font is the
[Ogre FIGfont](https://github.com/patorjk/figlet.js/blob/master/fonts/Ogre.flf).

The current default is a second layout experiment inspired by the supplied
Codex screenshot: a scrolling conversation viewport and a fixed shaded composer
at the bottom. Sent messages have a subtle background band. The purple spinner
and assistant reply appear immediately below the submitted message, above the
composer. There is no horizontal rule in the middle of a turn. Page Up/Down
browse the in-memory conversation while retaining the draft. This experiment
keeps up to 80 messages / 32,000 text characters and does not save them on exit.

Unlike the first inline version, this layout uses the terminal's alternate
screen; its history is browsed inside the preview instead of shell scrollback.
It is a local experiment and has not been deployed to the UNO Q.

Replies, approval actions and voice transcripts are simulated by default. The
optional live mode makes real Modular Cloud requests through pinned unmodified
libfx. Live mode defaults to zero tools; read-only workspace tools are opt-in.
Neither mode connects to the UNO Q or opens a
microphone. The installed `torque` command and its dependencies are unchanged.

## Run locally

### Voice panel experiment

Run this from any directory:

```bash
~/Documents/Projects/arduino-uno-q/torque/projects/cli-tui-prototype/start-voice
```

It creates or revisits the dedicated `voice` session, preserving the existing
`activity` and `preview` sessions. A missing or exited session is restarted.
To attach to the already running experiment directly:

```bash
tmux -L torque-tui-preview attach -t voice
```

Press Enter to begin the demonstration. This initial paused gate keeps the
speaking window from expiring before you attach. Preparation, a simulated
opening sweep, listening, closing and recognition replace the empty editor in
one fixed bottom panel. The purple meter is calculated from generated S16 PCM,
clearly labelled simulated; it does not access a microphone. Enter finishes
listening. Recognition reveals an editable sample transcript, and only another
Enter sends that edited text to a simulated reply. The next recording begins
automatically unless a draft was typed during the reply. Ctrl-C discards unsent
voice input and pauses; empty Enter resumes. Transient speech phases stay out
of conversation history.

While paused, try `/silence`, `/clip` or `/error` to inspect empty input, clipping
and recognition failure. `/voice` starts a normal cycle, `/help` lists controls,
and `/exit` closes. Page Up/Down retain the current draft; multiline paste stays
unsent. Detach with Ctrl-B, then D. To close only this experiment externally:

```bash
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/preview.py --stop --session voice
```

This voice presentation is local only. Audio, recognition and replies are
simulated; no credential, cloud model, UNO Q connection or MCU operation is used.
The installed voice implementation is unchanged. The prototype reuses the
conversation layout while keeping its new state panel in `voice_preview.py`.

### Existing chat experiments

For the configured live read-only preview, use the starter from any directory:

```bash
~/Documents/Projects/arduino-uno-q/torque/projects/cli-tui-prototype/start
```

It starts a missing/ended `activity` preview and attaches, or attaches to one
already running. Unlike a bare `tmux attach`, it does not require an existing
session. On UI exit, a clean Bash prompt keeps the exit status/error visible;
run the starter again to reopen the UI. Detach with Ctrl-B, then D. Failed outer
panes are also retained instead of disappearing. This affects only the dedicated
preview tmux server, not normal user tmux configuration.

From the repository root, create an isolated environment outside the checkout:

```bash
python3 -m venv "$HOME/.cache/torque/tui-prototype/venv"
"$HOME/.cache/torque/tui-prototype/venv/bin/python" -m pip install --require-hashes -r projects/cli-tui-prototype/requirements.lock
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/preview.py --color always
tmux -L torque-tui-preview attach-session -t preview
```

The launcher uses its own tmux socket, an empty tmux configuration and a clean
Bash session with shell history writes disabled. Re-running it revisits the same
session. Detach with Ctrl-B, then D. Close the UI with `/exit` or Ctrl-D at an empty
prompt. Close just this preview session with:

```bash
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/preview.py --stop
```

To run directly in your current terminal, use that Python executable with
`projects/cli-tui-prototype/conversation.py`. To compare the original inline
layout, stop the preview and launch `preview.py --layout inline --color always`
(or run `main.py` directly). Color defaults to `auto`, respecting
`NO_COLOR`; `--color always` explicitly enables the purple preview even when the
launching environment disables color. Piped input and `TERM=dumb` use plain output.

## Try it

- Type a message and press Enter. Type your next draft during the spinner/reply;
  it stays unsent, including when you press Enter while the turn is still busy.
- Paste several lines: embedded newlines do not submit. Alt-Enter inserts a
  newline manually; arrows and normal editor shortcuts work within the draft.
- `/model` or F2 opens the model picker. Up/Down (or a number) highlights an
  option, Enter selects, and Esc cancels. The draft stays intact and the Model
  row updates immediately. These options are simulated in default mode.
- `/approve` opens separate yes/no input. Your next draft stays intact; empty
  Enter declines. The action is a virtual matrix drawing, never a real command.
- `/voice` runs simulated preparation and listening. Enter finishes, recognition
  animates, and a sample transcript appears for editing. Another Enter sends it.
- `/error` shows a persistent failure state. Ctrl-C during a turn stops it and
  preserves your next draft. Ctrl-C during review discards the unsent transcript.

In the original inline layout, a bounded active reply area grows above the
editor, then commits completed text once to terminal scrollback. The conversation
layout instead renders replies in its managed viewport and keeps its limited
history in memory. Neither prototype implements conversation persistence.

## Real local model session

Keep the credential outside the checkout, in an owned file with mode 600 at
`~/.config/torque/local-preview.env.local`, containing one `MODULAR_API_KEY=`
assignment. Existing `.gitignore` rules exclude repository `.env.*` files, but
this preview does not need a credential file in the repository.

```bash
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/live.py --check
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/preview.py --live --color always
tmux -L torque-tui-preview attach-session -t preview
```

Close an existing mock preview before switching to live mode. The live check
performs discovery and native-engine startup without inference. Interactive mode
sends real prompts and streams replies; `/model` lists visible models with known
metadata, and `/new` starts another conversation. A model change applies to the
next turn, restarting the engine with that model and preserving the conversation
history. Voice and approval demos are disabled in live mode.

Libfx 0.0.14 is verified against the repository's pinned SHA-512 integrity and
extracted into an external cache. Library sources and permission checks are not
patched. Default live mode advertises no tools. The key is never placed in arguments or logs. Native
session state and the private credential copy live in a temporary directory
outside the repository and are removed on normal exit. Errors are redacted
before display; failed prompts are not automatically retried.

### Actual tool calls and verbose activity

The read-only mode was explicitly requested for local testing:

```bash
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/preview.py --live --workspace-tools --session activity --color always
tmux -L torque-tui-preview attach-session -t activity
```

It offers `list_directory` and `read_file` within this checkout. Paths must be
workspace-relative; hidden/credential files, paths outside the workspace and
external symlinks are denied. Directory results are limited to 100 entries and
UTF-8 reads to 32 KiB. Writes, shell commands and board actions are unavailable.
The existing `preview` session is preserved. To stop just the activity session,
use `preview.py --stop --session activity`, or exit it normally.

Progress uses allowlisted lifecycle metadata from libfx and authoritative host
read start/end events. It shows native startup, prompt dispatch, model requests,
available token counts, actual read paths, entry/byte counts, success/failure and
observed elapsed time. Long model waits retain a live elapsed indicator. The
trace is bounded to 16 recent activities per turn; earlier entries are counted
as omitted. Raw hooks, reasoning, file contents, provider bodies and arbitrary
arguments are not printed in the activity trace. SDK content capture stays off.

Try `List this workspace, then read README.md and summarize the project.` Tools
appear only when actually called; the UI never invents calls to fill a pause.

## Validate

```bash
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/test_main.py -v
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/test_tmux.py
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/test_conversation_tmux.py
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/test_live.py -v
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/test_activity.py -v
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/test_preview_launcher.py -v
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/test_voice_preview.py -v
"$HOME/.cache/torque/tui-prototype/venv/bin/python" projects/cli-tui-prototype/test_voice_tmux.py
python3 -m unittest discover -s tests -v
```

UI tests feed actual terminal key sequences through prompt_toolkit's pipe input.
The tmux check uses a temporary isolated server, exercises 80×24 and 40×16, checks
spinner motion/color and verifies terminal modes after returning to Bash.
The main repository suite remains independent of the prototype dependency.
Local testing targets the Mac/Python 3.14. Integration with daemon permissions,
voice cleanup/leases, Python 3.13/ARM64 packaging, and target-board validation
remain later stages of the design. Voice sweeps and matrix animations are not
sent to hardware by these previews. The voice-panel experiment simulates their
directional cues in the terminal. Its focused checks cover capture cancellation,
silence, clipping, timeout, explicit edited submission, automatic resumption,
typeahead preservation, 80×24 and 40×16 terminals, and terminal restoration.
