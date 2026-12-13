# Local banner, model picker and live conversation experiment

After the conversation-layout experiment, the user requested a small ASCII
Torque wordmark, `Model → model ID` in the table, and an interactive model picker.
They then authorized a local real-model session using Modular Cloud and saved
the credential in the private external file prepared for that purpose.

The changes remain under [the local prototype](../../projects/cli-tui-prototype/README.md).
Production frontend, MCU, services and UNO Q configuration were not changed.

## Presentation

- The compact purple three-line ASCII wordmark appears above the metadata table.
  Short/narrow terminals use `[ TORQUE ]` instead of spending three rows.
- The first table label is `Model`; its value remains purple and updates on
  selection. Workspace and Device retain their existing presentation.
- `/model` and F2 open a highlighted picker in the bottom area. Up/Down or a
  number changes the highlighted row, Enter selects, and Esc/Ctrl-C cancels.
  The current model has an asterisk. The draft survives both selection and cancel.

## Live mode and credential handling

`preview.py --live --color always` launches `live.py` in the isolated local tmux
session. Default mode remains simulated. Live mode uses libfx **0.0.14** from
the repository's exact SHA-512-pinned public archive, including its native
Darwin backend. No library source, provider-error workaround or permission bypass
was introduced. The local host advertises **zero tools**; it can return text and
code but cannot execute commands or touch the board.

The credential is read as data from
`~/.config/torque/local-preview.env.local`, with strict regular-file, owner,
single-link and 0600 checks. It is not loaded into process arguments, repository
files, manifests or logs. Existing repository ignore rules cover `.env.*`, but
no repository credential file was needed. Temporary native session state and
the credential copy are kept outside the checkout and cleaned on normal exit;
live UI handles HUP/TERM through its normal shutdown path. Displayed errors are
redacted. Hooks use `captureContent: false`.

Model discovery uses the existing redirect-refusing Models API helper. The
picker offers returned IDs with known configured metadata. Changing a model
restarts the next native worker with that selection, while reusing the local
conversation history. `/new` starts a different conversation. A failed or
cancelled prompt is not automatically retried. Local mock voice/approval demos
are disabled in live mode.

## Verification

- The local tmux checks passed at **80×24** and **40×16**, covering the banner,
  Model field, highlighted selection/cancel, draft preservation, message/reply
  order, fixed composer, Unicode paste, history scrolling, voice/approval focus
  in mock mode and terminal restoration.
- Nine existing prototype controller tests and three credential/redaction tests
  passed; Node syntax checking passed. The required main suite passed:
  **469 tests, eight skips** in the system-Python environment.
- Discovery returned four configured model IDs; native startup reported the
  selected MiniMax model and zero tools. An initial host adapter omitted the
  required `hooks.onEvent` callback, causing validation to fail before inference.
  The adapter was corrected to the installed public API; libfx was not modified.
- Real MiniMax requests returned the expected verification reply and preserved
  a continuity word across a second turn.
- A separate live tmux session showed a real streamed reply while retaining an
  unsent draft. Arrow-key selection changed the next turn to Gemma, which
  returned its expected verification reply. The test session exited normally.
- A separate fresh live session was left ready for the user on MiniMax, without
  injecting test prompts into that user's session.

Attach from the Mac with
`tmux -L torque-tui-preview attach-session -t preview`.
This is a local text-only experiment; deployment of the revised layout remains
separate from the already installed inline interface.
