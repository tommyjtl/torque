# Real Torque terminal interface rollout

The user approved updating real Torque after reviewing the local prototype and
requesting the two-column startup table. The installed release is
**`0.2.0-a8d3fc46111f`**, daemon epoch
**`9702a3f4c6804cd5a3ee47984d6330b5`**.

## Behavior and authority

`torque` and `torque --voice` now use prompt_toolkit in a suitable Unicode TTY.
The startup table shows Torque/model, Workspace/path and Device/readiness, with
purple labels/model and wrapping values. The editor supports safe multiline
paste, Alt-Enter for newlines and in-memory history. Typed-ahead drafts remain
unsent while a turn runs; approval and model-choice inputs have separate focus.
The purple spinner starts at submission and refreshes at 8 Hz. The first Ready
indicator waits for an actual controller input request.

The existing synchronous chat controller remains responsible for prompts,
permissions, epoch checks, reset and speech lifetimes. One controller thread
owns the serialized socket; the event loop owns terminal rendering and input.
Thread-local presentation hooks replace direct stdin reads on the enhanced
path. A bounded 256-item queue carries output/status. Completed lines commit
once to scrollback; at most a bounded unfinished line is retained for repainting.

Ctrl-C wakes a blocked socket read by shutting down that transport, without
sending a second IPC request. The controller then follows its existing
reconnect/reset path. Stopping stays visible until cleanup finishes. EOF detaches
from running work without cancelling or resending the turn. Microphone reads
and speech-worker waits check cancellation; worker, helper and lease ownership
remain in the speech controller. Automatic recording yields to a typed-ahead
draft. Recognition still requires editable review before submission.

`--plain`, piped/JSON output, `TERM=dumb`, ASCII-only terminals and existing
command-oriented output retain their previous paths. `NO_COLOR` disables color.
Libfx, its worker, tool permission authority, SDK and MCU firmware are unchanged.

## Reviewed dependency preparation

The active runtime did not contain prompt_toolkit. Ordinary updater preparation
still rejects dependency changes. An explicit `--frontend-bundle` path now permits
only these reviewed additions, with SHA-256-verified pure-Python wheels:

| Distribution | Version | Wheel SHA-256 |
| --- | --- | --- |
| prompt_toolkit | 3.0.53 | `01c0891d7f9237d5e339f7d3e42cdae80b7534abb1c7c0e3352efba6231492f2` |
| wcwidth | 0.2.13 | `3da69048e4540d84af32131829ff948f1e022c1c6bdb8d6102117aac784f6859` |

The bundle cannot remove/change existing requirements or upgrade conflicting
installed versions. It installs offline in a temporary home-directory copy;
the normal updater then builds at the final managed prefix and verifies the
source and dependency identities. The active environment and protected launcher
remain unchanged during preparation. The temporary seed is removed afterward.

Source snapshots began from the actual installed release, excluding unrelated
working-tree changes. The first source changed only `update.py` and the new
bundle helper. Relative to that installed stage, the interface snapshot changed
only nine selected UI/voice/package/documentation files. The startup correction
changed only `tui.py`.

## Activation and recovery

All operations ran as `arduino` over SSH through `torque update prepare`, `apply`
and `status`, using the existing delegated Torque restart. No sudo Python helper,
service-policy change, new sudo grant, OS package operation or firmware upload
was used.

| Transaction | Resulting release | Result |
| --- | --- | --- |
| `78145b6b5f2e42d6ab8e69b16858bdcf` | Original retained | Busy admission first refused activation; a later attempt timed out during graceful shutdown and rolled back safely |
| `222494a95e6d49ee81342eb2029254f2` | `0.2.0-fd418a717586` | Reviewed updater support committed on the recovered idle instance |
| `a0dc183d7206494b85fc7b990be8fadd` | `0.2.0-3ce1af5b0913` | Framework bundle and real frontend committed |
| `7bb15621accc4b9098a6475b6c128fe8` | `0.2.0-a8d3fc46111f` | Startup readiness/spinner correction committed |

The shutdown deadline and service configuration were not broadened to make the
retry fit. The initial timeout is recorded as an existing shutdown limitation;
the subsequent idle activations completed with their normal checks.

Root storage was initially 98% full. Before managed cleanup, process references
pointed only to the active release and no container mounted a release. The
existing `gc` removed eight validated unused releases, retaining current,
rollback, prepared targets and live leases. No home projects, private recordings,
credentials, source snapshots or vendor tools were pruned.

## Validation

- The full local suite passed: **469 tests, two optional skips** with the pinned
  frontend environment. The required system-Python run also passed, with eight
  skips including framework tests unavailable in that environment.
- **Nine focused tests passed against the actual installed Python 3.13 wheel on
  the UNO Q**, including single-thread socket ownership, paste/typeahead,
  exact-request approval, blocked-read cancellation, detach, voice-review
  cleanup and bundle rejection checks.
- A real SSH session in an isolated tmux terminal showed the purple table and
  **ten distinct spinner frames**. A harmless text-only request under temporary
  `ask` policy returned `TUI_READY`. The typed-ahead draft remained unsent, and
  `/exit` closed normally. No tool was requested or executed for that check.
- A private saved clip replayed through the native CPU recognizer and produced
  its accepted six-word reference. The actual frontend displayed its editable
  transcript; editing it and pressing Enter returned the edited text to the
  review controller. This replay opened no microphone and sent no agent prompt
  or MCU command. It does not establish general conversational speech accuracy.
- Repeating preparation with the identical final source and explicit bundle
  returned `unchanged: true`, `no_restart: true`, retaining the verified epoch.

Final checks found Torque idle and ready, no pending approval/update or device
owner, default permission mode `auto`, unchanged settings/service hashes and MCU
boot **273331609**, controller **0.4.0 / protocol 1.3**. The Arduino boot default
remained `/var/lib/torque/device/uno-q/controller`. LightDM, display initialization
and LAN VNC remained active. No physical LED observation is claimed.

Reopen `torque` or `torque --voice` to load the new interface. Use `torque --plain`
for the original line editor. See the [terminal guide](../terminal-ui.md) and
[design](../design-spec/2026-10-31-cli-tui-polish.md).
