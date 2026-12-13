# Purple terminal feedback and prompt

**Date:** 2026-10-31, America/Los_Angeles; deployment timestamps are November 1 UTC.

The user requested a simple working spinner, purple accents for the Torque/model
header and Workspace/Device labels, and `>` as the chat prompt. The change is
installed in Torque's Linux Python runtime. It requires no MCU firmware or SDK
protocol update.

## Behavior

The new `terminal.py` presenter draws one transient row at 8 Hz, independently
of blocking model or transcription work. The spinner glyph uses ANSI palette
color 141. The fixed labels are `Working` and `Recognizing speech`, followed by
elapsed time observed by the current frontend. No reasoning content, provider
body or tool arguments are used as spinner labels.

The agent spinner clears before assistant text and approval input. Existing
streamed `tool_start`/`tool_end` events allow it to resume after a text/tool
boundary. Assistant deltas are printed once without adding spinner controls to
stdout. The transient row clears on completion, interrupt and exceptions.
Recognition uses the same presenter after the closing matrix sweep completes,
then clears it before transcript review. Microphone timing, matrix cues,
recognition parameters and approval authority are preserved.

The Torque/model header is purple. Workspace and Device labels are purple while
their values retain normal styling. The prompt is plain ASCII `> ` in both typed
chat and the prefilled voice editor. The status command's human-readable header
shares the accents; JSON remains plain.

Non-TTY or `TERM=dumb` output has no spinner cursor controls. `NO_COLOR` disables
color. ASCII-only streams receive ASCII spinner frames. Narrow terminal labels
are truncated to leave the indicator on one row. The terminal guide documents
these boundaries; detailed lifecycle labels and live program-output streaming
remain later activity-design work.

## Verification

All 452 Python tests passed, with two optional skips. Added tests cover:

- Purple header/label formatting and the `>` prompt in chat and voice review.
- Plain-output behavior, ASCII fallback, resize limits and label sanitization.
- Independent redraws while work blocks, one-row output and exception cleanup.
- Preserving assistant deltas, spinner pause/resume at tool boundaries and
  approval input with the existing decision submitted exactly once.
- Restart/interrupt cleanup without another prompt or action request.

Read-only inspection of the installed pinned libfx type declarations confirmed
the output event names. Libfx and the worker adapter were not changed.

Before activation, an SSH-side pseudoterminal test observed six distinct spinner
frames, purple header/label escapes and the ASCII prompt from the built package.
A native saved-audio replay displayed the recognition spinner and reproduced the
expected six-word transcript. No microphone or MCU program was opened for that
replay.

After activation, a real `torque --permissions ask` SSH session showed the purple
header and `>` prompt. A harmless text-only request returned
`PURPLE_SPINNER_READY`. During its eight-second wait, the spinner advanced on the
same row and cleared before the reply. The final prompt was clean, and `/exit`
closed normally. Default permissions remained `auto`; `ask` applied only to the
verification session.

## Deployment

The reviewed source was copied from the active release to
`~/.cache/torque/reviewed-purple-spinner-20261031`. Exactly seven application
files differed: the CLI, voice prompt, shared speech cues/operations, new terminal
presenter and two focused documentation files. Unrelated working-tree changes
were excluded.

Normal-account transaction `2b592da548df465fb778278437d2f3da` committed release
**`0.2.0-2e67ba11bcd4`**, daemon epoch **`58ec07d4549b49e795dfee2ce1c52c8b`**.
The board's pre-update MCU boot **525309218**, controller 0.4.0/protocol 1.3,
settings, Arduino boot default and protected service configuration were preserved.
No firmware upload, Arduino app switch, provider change or new sudo policy was
used.

Final inspection found the daemon idle, no device owner, normal status preset 1
and all capture endpoints closed. Torque, the display service and LAN VNC were
active. Existing interactive frontends need reopening to load the new styling.

See [terminal feedback](../terminal-ui.md), [CLI usage](../cli.md) and the
[activity design](../design-spec/2026-10-30-cli-agent-activity.md).
