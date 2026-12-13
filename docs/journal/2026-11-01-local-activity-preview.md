# Actual local tool activity in the terminal preview

The user requested more verbose progress and actual tool calls instead of a
single `Working` label. They explicitly selected read-only workspace tools for
the local experiment. This work remains under
[projects/cli-tui-prototype](../../projects/cli-tui-prototype/README.md); the UNO Q
runtime and its permissions/services were not changed.

## Observable progress

The host adapter forwards only selected fields from pinned libfx lifecycle
hooks: model start/output-start/end and input-wait start/end. Model usage appears
only when the engine reports it. Content capture remains false, and reasoning
deltas, full hook payloads, tool arguments/results and provider bodies are not
forwarded as activity output.

Host read start/end events are canonical for tool activity. A call first appears
as a request. Validation happens before a relative path is displayed as being
read; success is recorded only after the actual operation returns. Failure and
denial have distinct failure marks rather than successful completion. Counts
describe returned directory entries or bytes read, not model-generated claims.
Durations use the frontend's local monotonic observation clock. Redraws and long
wait notices make no additional model requests and do not resubmit work.

Each turn keeps at most 16 recent activity rows; older rows are counted as
omitted. Duplicate terminal events and late events after a closed turn are
ignored. Active rows stop on cancellation/terminal outcome without inventing a
successful tool result. Assistant text remains separate from the metadata trace.

## Opt-in read-only scope

`--live --workspace-tools` exposes only `list_directory` and `read_file`. The
host validates workspace-relative paths, resolves containment, excludes hidden
and credential names, rejects external symlinks and opens files read-only with
no-follow/nonblocking flags. Directory results are capped at 100 entries; reads
require a regular UTF-8 file up to 32 KiB. There is no write, shell or board tool.
Libfx itself and its permission implementation remain unmodified.

The original user's `preview` session was left intact. A separate live `activity`
session holds the revised UI and its real tool example. The credential stays in
the existing private external file; temporary session data remains outside Git.

## Verification

- Four focused tests passed for bounded metadata, duplicate/late/overlapping
  events, controls/content omission, actual bounded reads/listing, and rejection
  of traversal, hidden/env/credential paths, symlinks, oversize files and unknown
  tools. Credential/redaction and existing prototype tests also passed.
- An actual libfx/Modular turn called `list_directory` once and `read_file` once
  on README, received both successful results and returned its verification
  marker. Native model lifecycle events were observed alongside host tool events.
- The live `activity` tmux session then ran the same kind of inspection for a
  one-sentence project summary. Its visible trace reported **26 directory
  entries**, **14,047 README bytes**, and **three actual model requests** with
  observed durations and engine-provided token usage. File contents were not
  copied into the progress rows.

Attach from the Mac with
`tmux -L torque-tui-preview attach-session -t activity`.
