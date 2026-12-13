# First local Torque TUI prototype

The user requested a runnable first version after the
[design and local tmux workflow](../design-spec/2026-10-31-cli-tui-polish.md).
The result lives in [projects/cli-tui-prototype](../../projects/cli-tui-prototype/README.md).
This is a local UI review stage; the installed CLI and board runtime were not
changed.

The prototype uses prompt_toolkit 3.0.53 with wcwidth 0.2.13, pinned to hashed
pure-Python wheels in a separate project lock. Its virtual environment and wheel
cache are under `~/.cache/torque/tui-prototype`, outside the checkout. The runtime
dependency declaration and updater admission rules are unchanged.

The UI has a compact purple header, `>` prompt, wrapping editor, an 8 Hz activity
spinner, an active streamed-reply area, separate approval input and an editable
sample voice transcript. Completed replies commit once to terminal scrollback.
Typed-ahead drafts remain unsent, including when Enter is pressed during work.
Bracketed multiline paste stays one draft. Alt-Enter inserts a newline. Ctrl-C
stops a simulated turn while retaining the next draft; review cancellation
discards the transcript. History is kept in memory only.

All replies, voice states and approval actions are synthetic. There is no daemon,
model, microphone or MCU connection. Speech lifecycle/lease integration and real
permission handling remain in their existing production controllers, to be
integrated in later stages. The preview launcher uses a dedicated tmux socket,
empty tmux configuration, and Bash without profile or history-file writes.

Validation on this Mac with Python 3.14.5, tmux 3.4 and Bash 3.2:

- Nine prototype tests passed, covering actual key input, safe multiline paste,
  typeahead, approval focus, edited/discarded transcript review, cancellation,
  errors and exactly one committed reply.
- The isolated real-terminal test passed at 80×24 and 40×16. It checked purple
  header/prompt, changing spinner frames, Unicode paste, draft retention, approval
  focus, voice review, failure state, `NO_COLOR` and terminal restoration.
- Terminal-mode comparison excludes only Darwin's transient `PENDIN` bit, which
  clears when pending input is consumed. Persistent modes and control characters
  must match before and after exiting the UI.
- The required repository suite passed: 452 tests, two skipped. It does not
  depend on the prototype's virtual environment.

The review session can be attached with
`tmux -L torque-tui-preview attach-session -t preview`.
Real Python 3.13/ARM64, SSH/VNC-terminal and microphone/MCU integration checks
remain outstanding; local presentation checks do not establish board readiness.
