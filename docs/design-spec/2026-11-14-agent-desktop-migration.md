# Desktop control migration to agent-desktop

Date: 2026-11-14. Status: Hybrid implemented and selected as the native frontend default by the user.

Implementation update: the [opt-in Hybrid migration](../journal/2026-11-14-agent-desktop-hybrid.md)
is installed and validated on the UNO Q. It adds bounded observations, semantic
click/type, owned launcher handoffs and a reviewed Little Macintosh recipe.
The user subsequently requested Hybrid as the native launcher default; explicit
legacy rollback remains available. Complete local verification still exceeds
the initial one-second target. The original plan and remaining cutover gates
below are retained; optional pointer/scroll additions are still future work.

Follow-up: the subsequently requested [Agent-S comparison](../../projects/desktop-backend-comparison-2026-11-14/README.md)
also ran an explicitly authorized, disposable GTK experiment on the UNO Q.
Native launch, a complete tree, three semantic clicks, text readback, a drawn
line/window capture and graceful interrupted-drag release passed. The read-only
assessment below preserves its original scope; this later fixture adds evidence
without enabling a production backend or satisfying every acceptance gate.

Adopt agent-desktop incrementally as an accessibility backend behind Torque's
existing Python tools. Start with its native CLI. Retain the existing X11 drawing,
capture, permission, document and verification implementations until equivalent
behavior passes tests. A complete replacement is premature: agent-desktop's
straight-line drag cannot implement Torque's multipoint drawing contract, and its
window inventory depends on accessibility registration.

The Modular endpoints, configured models, credential handling and libfx stay
unchanged. LFM3-Omni is outside this proposal. No agent orchestration rewrite is
needed. The inspection staged a checksum-verified binary in a private board
temporary directory; it did not launch/control applications, change services,
install OS packages, or update the runtime or MCU.

## 1. Current implementation audit

The current integration is [Phase 3](../../projects/desktop-control/PHASE3.md),
not the older Phase 0–2 status paragraphs in the project README. This audit read
the implementations below. SHA-256 values for eight principal desktop modules
match their installed board copies; the [measurement record](../../projects/desktop-control/evidence/agent-desktop-feasibility-2026-11-14.summary.json)
records those hashes. The checkout contains substantial unrelated working changes;
its Git HEAD alone does not identify the deployed source.

| File | Current responsibility | Migration treatment |
| --- | --- | --- |
| `projects/desktop-control/backend.py` | Persistent stdio MCP client for pinned `agent-sh/computer-use-linux` v0.7.47; restricts calls to discovered observation tools. Supplies the graphical environment. | Keep as the legacy metadata backend. Add a separate agent-desktop adapter rather than replacing its incompatible protocol in place. |
| `projects/desktop-control/desktop_tools.py` | Agent-facing dispatch, XDG launcher validation, app launch, selection, permissions, normalized input, post-action observation, receipts, paint saves and checkpoints. | Preserve public operations; inject backend selection and optional accessibility observations/actions. |
| `projects/desktop-control/desktop_runtime.py` | Exclusive input lease; PID/start-tick/boot identity; expiring single-use observations; focus, geometry, image and human-input checks; cancellation and cleanup. | Keep as the authority around both implementations. Refactor dispatch seams only after backend parity tests. |
| `projects/desktop-control/x11_executor.py` | ctypes Xlib/XTEST input, bounded paths with locally timed interpolation, click/chords, US-layout ASCII typing, key/button ownership and release. | Keep multipoint drawing and terminal input. Retain physical input until subprocess guard parity is established. |
| `projects/desktop-control/window_capture.py` | Focused client XComposite pixmap capture, visible client crop, PNG encoding; excludes the floating voice overlay without masking. | Keep the default capture until agent-desktop passes geometry and overlay-isolation tests. |
| `projects/desktop-control/scene.py` | PNG decode, white-paper detection, clipping and coordinate transforms. | Keep for visual fallback and paint verification. |
| `projects/desktop-control/registry.py` | XDG installed entries, desktop shortcuts, hidden-entry precedence, fingerprints and project aliases. | Keep. agent-desktop `list-apps` enumerates running accessible apps, not this installed/shortcut catalog. |
| `projects/desktop-control/paint_documents.py` | Managed-document identity and safe reattachment. | Keep; accessibility IDs do not establish ownership of a drawing. |
| `projects/desktop-control/desktop_service.py` | Voice delegation, context/revision handling, cancellable planning subprocess, action budgets, serialized execution, stale-observation recovery, uncertain-operation records. | Keep the loop. Extend compact context and metrics for accessibility, with no new orchestration layer. |
| `projects/desktop-control/desktop_plan.py` | Current desktop decision adapter: one required typed function call per request to Modular chat completions. | Keep endpoint/model/request flow; add capability-dependent tool descriptions and bounded accessibility context. |
| `projects/desktop-control/planner.py`, `model_worker.py`, `model_trial.py`, `task_policy.py` | Historical, narrower vision/triangle experiment; planner on the Mac and executor on the board. | Preserve as regression evidence; do not mistake it for the current integration. |
| `packages/session/src/torque/desktop_contract.py` and project `schemas/*.schema.json` | Strict tool schemas, normalized coordinate bounds, command digest, task/revision and operation identity. | Retain v1 behavior; add negotiated semantic operations separately. |
| `packages/session/src/torque/desktop_authority.py` | Daemon-backed scopes and one-use operation authorization; existing approval policy and update fencing. | Preserve; every new mutation must use the same broker. |
| `packages/session/src/torque/policy.py`, `daemon.py`, `protocol.py` | Permission modes, same-user IPC, cancellation and runtime coordination. | No general policy or service change. Register only explicitly supported additional tool kinds if needed. |
| `projects/desktop-control/native-voice/main.py`, conversation/approval/overlay modules | Native frontend and existing voice transports. | Keep UI/audio behavior; later add an explicit per-launch backend selector. |
| `projects/desktop-control/session_journal.py` | Bounded, sanitized counts/timings and command hashes. | Add backend/observation/wait timings, without raw trees or text. |

The desktop tool catalog currently contains app/window discovery and launch,
observe/focus/fit/close, coordinate click, ASCII typing, app-local key chords,
`draw_path`, paint brush/save, and task/conversation lifecycle tools. There is no
general scroll, hover, drag/drop or semantic-ref tool in the shared contract.
`DesktopTools.call()` stamps receipts after the broker authorizes each operation.
The service supplies an initial windows list and returns a new observation after
input, avoiding a separate model call just to obtain that same image again.

There are two Modular integrations to preserve:

- Normal Torque uses [`engines/fx/worker.mjs`](../../engines/fx/worker.mjs),
  unmodified libfx, `createFxAgent`, and `https://api.modular.com/v1`. Host tools
  become `tool.request` events; the daemon authorizes and returns `tool.result`.
  The desktop catalog is a separate integration, not silently enabled in normal
  chat.
- The desktop frontend delegates to `DesktopService`, whose inference subprocess
  runs `desktop_plan.py`. It uses `MiniMaxAI/MiniMax-M3.1-Flash` at
  `https://api.modular.com/v1/chat/completions`, one function call with parallel
  tool calls disabled. `ModelCatalog.credential()` reads the existing private
  settings/credential. Images are bounded and hash-checked. Provider errors are
  not retried. The historical planner uses the same endpoint/model.

### Fullscreen WASM application

The concrete application is [Little Macintosh](../../projects/retro-mac-uno/README.md).
Its desktop shortcut executes `bash latest/launch.sh`; the script changes into
the release directory and runs `python3 serve.py --launch`. `serve.py` presents a
GTK chooser, serves loopback port 18791 with cross-origin isolation headers, then
starts Chromium with a dedicated profile and `--kiosk`. The installed `latest`
resolves to release 0.1.11. Browser lifecycle and server lifecycle are coupled.
Guest disks are scratch storage.

The current generic `launcher_arguments()` rejects shell launchers, including
this shortcut. A catalog entry therefore does not mean `app_open` can launch it.
Add a specific reviewed recipe using the Python entrypoint and its release cwd;
do not bypass the shell restriction by passing its `.desktop` entry straight to
another backend. Browser renderer ownership must be discovered after the GTK
chooser/launcher handoff; its PID is not necessarily the Python launch PID.

## 2. UNO Q feasibility

Read-only checks used the ordinary `arduino` account on the Linux processor.

| Item | Observed result | Consequence |
| --- | --- | --- |
| OS and architecture | Debian 13.1 trixie, `aarch64` | Outside the named Ubuntu distribution support, but native execution works. |
| glibc | 2.41; Debian libc6 2.41-12 | Above the documented 2.35 floor. |
| Desktop | Xfce 4.20, `xfwm4`, `DISPLAY=:0`, X11 | Eligible for Linux pointer gestures; no Wayland migration is proposed. |
| Compositor/display | Xfwm compositing enabled; rotated DSI display is logically 640×480 | Test exact window/client capture geometry and scaling; retain capture isolation. |
| Session D-Bus | `/run/user/1000/bus`, reachable as the desktop user | Use the existing graphical user's bus, not a new SSH-private bus. |
| AT-SPI | at-spi2-core/libatspi/ATK bridge 2.56.2; bus and registry running; registry reports 13 applications | No service/accessibility repair is indicated. |
| GTK2 | libgail-common/libgail18t64/GTK2 2.24.33 installed | rgbPaint has its toolkit bridge prerequisites; its useful tree remains untested. |
| Chromium | 142.0.7444.134 | Test app-specific registration flags on a fresh test-owned process. |
| Services | Torque, Torque display and display-manager active before/after checks | No restart or configuration change was made. |
| Runtime | `/opt/torque/releases/0.2.0-d636f5ec077b` | Preserve updater/service boundaries during any later rollout. |
| Storage | Root/`/opt/torque`: 762M available, 92% used; `/home/arduino`: 9.4G available | Prefer a small native artifact on the home pool; do not compile Rust or prune caches on root as a setup side effect. |

The [Linux documentation](https://agent-browser.dev/desktop/platforms/linux)
requires a graphical session and working AT-SPI. On Linux, pointer movement,
wheel scrolling and drag need X11 and headed mode. Wayland is unsuitable for this
project's drawing requirement. Toolkit registration remains app-specific; a
healthy bus alone does not prove useful application controls.

### Actual binary check

The assessed release is [v1.3.1](https://github.com/vercel-labs/agent-desktop/releases/tag/v1.3.1),
published 2026-11-13, source commit
`b0b7277bea09b770ef9d1fb45aad667bc432cd57`. The native ARM64 archive is
3,407,558 bytes, SHA-256
`438990a703fbeb19775596c341c3701435e80adbfa1b2f64b82ff17567d5573b`.
The downloaded bytes matched the release asset digest. The archive contains the
CLI and matching Linux clipboard helper. Execution used a private temporary state
root, no global install, and no inference calls.

`version` identified Linux/aarch64 v1.3.1 with JSON contract 2.6. `status` reported
accessibility granted and `window`, `sheet`, `alert`, `menu` surfaces. `list-apps`
returned 13 applications. `list-windows` returned an empty array. Skeleton
snapshots of the existing Thunar and Xfce panel processes returned structured
`WINDOW_NOT_FOUND`: the application was running without a matching window.
This is a useful refusal result, not a successful native-window/tree test. The
empty inventory's cause was not established; the X11 client list also includes
desktop infrastructure that need not appear as ordinary accessible windows.

Five sequential local-process measurements per command, excluding SSH transfer
and with no new GUI application, gave:

| Command | Median elapsed |
| --- | --- |
| `version` | 14.619 ms |
| `status` | 39.605 ms |
| `list-apps` | 198.045 ms |
| `list-windows` | 184.967 ms |

These are small-sample timings, not p95 estimates or evidence that actions are
faster. Application tree quality, successful GUI input, screenshots, drawing,
loading and cancellation remain the PoC gates below. The probe files remain in
`/tmp/torque-agent-desktop-assessment-2026-11-14` on the board; only sanitized
measurements are included in the repository.

### Capability gaps and gains

Accessibility brings named controls, roles, values/states and qualified refs,
plus local predicate waits. It can avoid visual grounding for conventional
widgets. Identical unnamed controls and custom canvases can still be unusable.
On Linux a ref identifies a unique combination of stable fields, not a durable
widget instance. Retake observations after structural changes and verify the
effect. See [snapshots and refs](https://agent-browser.dev/desktop/snapshots-and-refs).

Multipoint drawing is a retained capability. The pinned Linux
[`drag_plan.rs`](https://github.com/vercel-labs/agent-desktop/blob/v1.3.1/crates/linux/src/input/mouse/drag_plan.rs)
interpolates between two endpoints. Its default timing includes two 200 ms pickup
pauses, 300 ms movement and 150 ms drop delay. A series of such gestures lifts the
button between segments. It is not equivalent to one continuous polygon/curve.
The [mouse commands](https://agent-browser.dev/desktop/commands/mouse) reserve
`mouse-down`/`mouse-up` without delivering held input; keyboard hold commands are
also disabled. Neither MCP nor the C interface supplies a missing path primitive.

Screenshot replacement is conditional. The board uses a compositor, and
agent-desktop can select a client or decorated frame with different bounds from
Torque's clipped client image. Validate pixel dimensions, capture origin,
occlusion behavior and overlay exclusion. Never replace a refused window capture
with a full-desktop image. The pinned
[`window.rs`](https://github.com/vercel-labs/agent-desktop/blob/v1.3.1/crates/linux/src/system/capture/window.rs)
shows the distinct client/frame routes.

The WASM guest's controls are pixels inside a canvas; a Linux/Chromium tree cannot
be assumed to expose Finder or MacPaint widgets. Use accessibility for the GTK
chooser and host controls, then the existing image/path adapter for the guest.
The [Chromium guide](https://agent-browser.dev/desktop/guides/chromium-and-electron)
describes renderer-accessibility flags and optional CDP. Try a test-owned browser
with `--force-renderer-accessibility` and, if needed, `ACCESSIBILITY_ENABLED=1`.
agent-browser is deferred: DOM/CDP may help page-level controls, but cannot create
guest-widget semantics absent from the canvas. Do not restart an existing browser
or add a debugging port merely to inspect it.

## 3. Adapter design

```mermaid
flowchart TD
    U[User instruction or existing voice delegation] --> O[Existing DesktopService and context revisions]
    O --> M[Existing Modular endpoint and model]
    M --> T[Existing typed Torque tool proposal]
    T --> A[Torque broker, scope, lease and operation digest]
    A --> G[DesktopSession identity, freshness, focus and input guards]
    G --> R[Small Python backend router]
    R --> C[agent-desktop native CLI: trees, semantic actions, waits]
    R --> X[Retained X11 executor: paths and guarded physical input]
    R --> L[Legacy metadata and isolated window capture]
    C --> D[Linux native applications and Chromium host UI]
    X --> D
    L --> D
    D --> V[Fresh state, screenshot, file checks and receipts]
    V --> O
```

### Integration choice

| Option | Fit and cost | Decision |
| --- | --- | --- |
| Native CLI from Python | Bounded argv/subprocess calls; clear failure isolation; native archive needs no added Node runtime. Each call initializes its backend and reads persisted refs. | First implementation. |
| Built-in stdio MCP | Matches the broad transport already used by the legacy backend, but exposes many more tools than Torque permits. In v1.3.1 each tool call spawns the same CLI binary. | Optional transport later; not a latency optimization or direct model tool catalog. |
| Native C interface | Can avoid process startup, but adds ABI/threading/ownership work and in-process failure exposure. Some JSON APIs lack CLI window selection and skeleton/drill-down features. | Defer until profiling justifies it; use a separate worker if adopted. |

The MCP process behavior is explicit in
[`src/mcp/call.rs`](https://github.com/vercel-labs/agent-desktop/blob/v1.3.1/src/mcp/call.rs).
The [C interface documentation](https://agent-browser.dev/desktop/ffi) describes
its API limits. Rust implementation alone is not evidence of lower task latency.
Prefer the native release archive and matching helper rather than an npm wrapper;
see [installation](https://agent-browser.dev/desktop/installation).

The Python adapter should expose `health`, `list_windows`, `snapshot`,
`execute`, `wait`, `capture` and `cancel` behind a narrow interface. It must use
an absolute pinned executable, `shell=False`, an allowlisted graphical-session
environment, private state, bounded stdout/stderr and child-process deadlines.
Credentials never enter this process. Pass text through stdin where supported;
never persist command arguments, typed text or raw UI trees in telemetry.

Use a task-specific `--session` namespace consistently. A namespace without a
manifest writes no trace; alternatively create a session with `--no-trace`.
`session start` otherwise enables tracing by default. Keep screenshot/debug and
cursor-overlay options off. Refmaps themselves still contain private UI metadata.
Bound their storage and clean only task-owned, inactive artifacts; do not run
global GC. See [sessions](https://agent-browser.dev/desktop/sessions) and
[configuration](https://agent-browser.dev/desktop/configuration).

### Identity and compatibility

Keep existing numeric `window_id` values as X11 client IDs. Add an internal
`WindowBinding` containing the XID, PID/start tick/boot identity, the opaque
agent-desktop window ID, process-instance evidence and current geometry.
agent-desktop's public
[`WindowInfo`](https://github.com/vercel-labs/agent-desktop/blob/v1.3.1/crates/core/src/system/window_info.rs)
does not export an XID; do not parse one from its opaque ID.

For a candidate binding, require a unique live match in both inventories using
process identity, exact window metadata and verified geometry. Titles alone are
insufficient. Chromium child processes, repeated titles or incomplete metadata
may prevent proof: leave that window on the legacy route. Preserve legacy
enumeration of apps without accessible windows. Binding ambiguity is a rollout
blocker for the affected operation, not permission to guess.

Retain v1 coordinate actions unchanged. Add bounded accessibility data to the
current observation: snapshot/session identity, completeness/truncation,
capabilities, and a filtered tree with source-window ownership. Initial budget:
256 nodes/24 KiB, followed by explicit drill-down when necessary. These are
proposed limits to validate. Keep old observations out of history; `compact()`
must remove previous trees/refmaps as well as previous image payloads.

Add negotiated tools only after observation works: `element_click`,
`element_type`, `scroll`, `drag`, and `pointer_move`. Semantic tools accept the
current observation ID and a qualified ref. Raw pointer tools use normalized
coordinates and existing window preflight. Keep ASCII/length limits initially;
Unicode is a separate extension. Update executable and published schemas
together. The broker validates new names/digests; new mutations receive no
automatic routine grant.

Do not silently reinterpret a coordinate click as an element click: their target
and effect semantics differ. Do not expose the upstream launch, shell, clipboard,
sandbox, force-close or unrestricted tool catalog directly to the model.

### Operation mapping

Commands below are translations inside the authorized adapter, not extra tools
for the model. IDs/refs come from current observations. Installed v1.3.1 help is
the authority for flags.

| Torque operation | agent-desktop route | Initial implementation |
| --- | --- | --- |
| `apps_list` | `list-apps` supplements running-app metadata only | Preserve XDG registry/shortcut inventory. |
| `windows_list` | `list-windows` | Merge verified bindings; legacy inventory remains available. |
| `app_open` | `launch APP --arg=VALUE --cwd PATH`; `--activate` explicitly waits for a foreground window | Translate only validated registry entries/recipes; preserve isolated paint launch and document manifest. Plain launch success proves a process, not a usable window. |
| `window_observe` | `snapshot --window-id ID -i --compact --include-bounds --timeout-ms 2000`; skeleton/drill when useful | Return structured state alongside existing screenshot and observation token. |
| `window_focus` | `focus-window --window-id ID` | Verify selected XID/focus afterward. |
| `window_fit` | `move-window`, `resize-window`, `maximize --window-id ID` | Preserve existing fit behavior until resulting geometry matches; multiple commands are not atomic. |
| `window_close` | No exact equivalent to one-window close in `close-app APP` | Keep selected-window WM close. Never substitute process-wide close. |
| `click {point}` | `--headed mouse-click --xy X,Y` | Keep legacy initially. Raw coordinates do not bind input to the authorized window. |
| New `element_click` | `click @snapshot:eN` | Prefer semantic/headless route under the outer Torque focus/scope checks. |
| `type_text` | `type REF --stdin` for a proven editable target | Keep existing typing when no qualified target; do not use replacement `set-value` as append typing. |
| New `element_type` | `type REF --stdin` | Preserve current printable-ASCII bounds and verify field value/effect. |
| `press_keys` | `press ctrl+s --window-id ID`, with a strict key-name translation | Preserve enum/global-shortcut restrictions; never add `--force` automatically. |
| `terminal_command` | No immediate replacement | Keep exact-command shell policy and clear/type/submit sequence. |
| `draw_path` | No equivalent continuous multipoint primitive | Retain X11 executor for native and WASM canvases. |
| New `drag` | `--headed drag --from-xy X,Y --to-xy X,Y --duration MS` | Straight-line gesture only; enable after input-guard/cancellation parity. |
| New `scroll` | `--headed mouse-wheel --x X --y Y --dy N`; `scroll-to REF` for semantic reveal | Validate direction/amount; observe content position, not just event delivery. |
| New `pointer_move` | `--headed mouse-move --xy X,Y` | Enable only after expected-pointer tracking supports subprocess gestures. |
| Screenshot | `screenshot --window-id ID PRIVATE_PATH` | Keep XComposite default until crop/isolation equivalence is accepted. |
| `paint_select`, `paint_save` | Scoped `press p` / `press ctrl+s` candidates | Keep managed-document ownership, checkpoint and independent file checks. |
| Task/conversation lifecycle | No upstream equivalent | Existing Torque lifecycle and cancellation remain authoritative. |

An important integration trap: `_human_guard()` tracks pointer motion produced
by the in-process X11 driver. A CLI child's pointer motion will not update that
tracker. Disabling the guard during a child gesture would weaken current
behavior. Retain legacy physical input until expected synthetic motion, foreign
input detection and owned-button cleanup work together and pass interruption
tests. Semantic headless actions avoid this particular pointer mismatch.

### Observe, act, verify and recovery

1. Acquire existing task authorization/input lease. Discover/bind the target and
   observe it. Accept a partial tree as partial; it cannot prove absence.
2. Validate a typed proposal against currently advertised capabilities. Recheck
   task revision, operation uniqueness, owner, focus and freshness before any
   mutation. Existing coordinate/image checks remain mandatory for visual input.
3. Deliver once through the selected backend. Consume the observation and record
   delivery separately from effects. A ref must belong to this task/window and
   current observation, not merely exist in a shared state directory.
4. Verify locally with a bounded predicate/readback or a fresh screenshot/file
   check. Return that new state in the same tool result. Only the next meaningful
   decision needs another Modular call.
5. On confirmed pre-dispatch stale/absent refs, refresh the tree and replan with
   a new operation ID. Resolve ambiguous targets explicitly. Poll readiness for
   loading/dialogs within the task deadline; do not repeatedly ask the model
   whether an app has finished loading.

Parse both stdout envelopes and exit codes. Supported JSON contract is pinned
separately from binary version. `ok:true` is not task verification. Preserve
`disposition.delivery`, `disposition.retry`, scope and evidence under Torque's
receipt; never promote upstream pointer delivery to `file_verified` or semantic
shape verification. See [JSON output](https://agent-browser.dev/desktop/json-output).

For timeout, malformed output, child crash, cancellation or interrupted delivery,
record an uncertain effect and do not replay through either backend. Send SIGTERM
to the owned child, allow bounded cleanup, then escalate termination only for that
child if required. Verify owned input release and retain the lease until cleanup
is settled. SIGKILL/connection loss cannot guarantee release; stop/handoff rather
than claiming clean recovery. Never release another person's held keys.

Fallback is chosen before dispatch for unsupported capabilities or failed reads.
A mutation may use a new backend only after delivery is proven absent, a fresh
observation and authorization succeed, and the new operation remains within the
task budget. Never automatically repeat a delivered/uncertain action. Focus or
human-input changes retain Torque's current stop/handoff behavior.

## 4. Proposed changes by file

These are future changes, not changes made by this proposal.

| File | Proposed change |
| --- | --- |
| New `projects/desktop-control/agent_desktop_backend.py` | Native subprocess adapter; envelope parser, bounded transport, namespace, timeouts/cancel and installed-help capability checks. |
| New `projects/desktop-control/desktop_backend.py` | Small router/protocol and verified window binding; independent read/capture/input capability flags. |
| New `projects/desktop-control/agent-desktop-lock.json` | Release/source SHA, ARM64 asset URL/hash/size, Apache-2.0 license and required helper identity. Preserve `backend-lock.json`. |
| `projects/desktop-control/prepare.py` | Optional private acquisition/verification of the new artifact, without apt/sudo/global installers or auto-activation. |
| `projects/desktop-control/desktop_tools.py` | Backend injection, merged metadata, bounded accessibility observations, semantic dispatch and conservative routing. Keep managed-paint verification. |
| `projects/desktop-control/desktop_runtime.py` | Introduce guarded backend action/capture seams; retain single-use frame, identity, image and lease invariants. |
| `projects/desktop-control/registry.py` | Register reviewed executable recipes, including Little Macintosh; freeze/verify entrypoint, release and cwd. Keep XDG fingerprints and shell restrictions. |
| `projects/desktop-control/desktop_plan.py` | Add bounded accessibility context and capability-dependent semantic tools; support tree-only observations after tests. Preserve Modular constants, credentials and provider options. |
| `projects/desktop-control/desktop_service.py` | Strip historic trees, collect adapter/wait timing and preserve disposition/uncertainty; no orchestration replacement. |
| `packages/session/src/torque/desktop_contract.py`, `projects/desktop-control/schemas/decision.schema.json`, `command.schema.json`, `result.schema.json`, `context.schema.json` | Negotiate additions; validate new actions and bounded observation/evidence fields; keep all existing v1 calls valid. |
| `packages/session/src/torque/desktop_authority.py` | Confirm new mutations use identical lease/revision/digest rules; preserve READS and routine policy semantics. |
| `projects/desktop-control/session_journal.py` | Add sanitized backend/version, delivery, wait and timing fields. |
| `projects/desktop-control/native-voice/main.py` | Explicit `--desktop-backend legacy|hybrid|agent-desktop` selector; initial default remains legacy, with no saved-setting change. |
| New `projects/desktop-control/agent-desktop-poc/` | Disposable GTK fixture, manifests, observation-only preflight and explicitly gated GUI experiments/benchmarks. Generated work stays under projects. |
| New `tests/test_agent_desktop_backend.py`, `tests/test_desktop_backend.py` | Transport/ref/identity/disposition tests, backend routing and cancellation; extend existing desktop integration tests for semantic proposals. |
| `projects/desktop-control/README.md`, `PHASE3.md`, later `ARCHITECTURE.md`/`docs/cli.md` | Document accepted capabilities and selector only after implementation/rollout. |

Keep `x11_executor.py`, `window_capture.py`, `scene.py`, `paint_documents.py`,
historical trials, current locks and outputs available. Do not change
`engines/fx/worker.mjs`, Modular discovery/settings, voice models, firmware,
service files or boot selection for this migration.

Little Macintosh's initial recipe needs no change to an existing immutable
release. If renderer-accessibility flags or test-profile/port options prove
necessary, change the source `projects/retro-mac-uno/serve.py`, build a new numbered
release and test it independently. Do not edit `releases/0.1.11` in place or switch
`latest` as part of an agent backend test.

## 5. Proof of concept and acceptance gates

First build a small GTK3 native fixture using already installed GTK/Python
components. Include an editable field, unique button/counter, scrollable list,
delayed widget, two identical controls, second window and drawing area. This tests
native Linux behavior deterministically without requiring a new desktop package.
Then repeat appropriate tasks in private rgbPaint. Mousepad is absent from the
standard board PATH, so do not assume it is available or install it implicitly.

GUI experiments must use fresh owned windows/profiles and the existing broker
and input lease, with a human handoff of that desktop. An Arduino app is not
required. If Torque is busy, wait/report the conflict rather than stopping it.

| Test | Procedure | Required evidence |
| --- | --- | --- |
| 1. Native launch | Open the GTK fixture using a validated absolute executable recipe and again through a temporary reviewed shortcut. Separately test delayed window appearance and two instances. | New process identity and exact intended window; launch receipt alone is insufficient. No existing app stopped. |
| 2. Accessibility | Map with a skeleton, inspect the field/button, drill a region; exercise a short timeout and incomplete tree. | Native roles/states/qualified refs match fixture properties; truncation is explicit, no false absence. |
| 3. Click/type/keys/scroll | Click unique counter once, append bounded ASCII to field, exercise one local shortcut, scroll to a known row. | Counter increments exactly once; exact field readback; observed shortcut/list effect. Test headless semantic input before headed input. |
| 4. Fullscreen WASM | Freeze the reviewed Little Macintosh recipe/release; launch owned Python server and fresh browser/profile. Exercise chooser and identify the resulting Chromium window separately. Test existing-instance/profile/port conflicts. | Kiosk window/process handoff, successful emulator boot observed in scoped pixels, host control versus guest-canvas boundary recorded. No existing browser restart, profile takeover or `latest` switch. |
| 5. Draw/drag | Draw a line with agent-desktop drag in fixture/rgbPaint; draw the same continuous polygon with retained `draw_path`. Test duration bounds, clipping, rotation and pointer intervention. Use a separate scratch WASM guest for a bounded stroke only after native tests pass. | Actual GUI-rendered pixels, continuity and correct region; no injected final drawing. Saved PNG checks for native paint. Guest scratch changes do not imply persistent file saving. |
| 6. Verify and isolate | Place a known marker in the app and the existing voice overlay over it; compare agent-desktop capture to current isolated capture. Save with normal app UI. | App marker retained, overlay/other windows absent, capture transform correct; saved dimensions/hash/pixels verified independently. Ink alone does not prove requested shape. |
| 7. Recover | Stale ref after rename/removal, duplicate controls, missing app, no window, slow loading, modal dialog, focus/human input change, busy lease, cancellation mid-input, child crash, invalid JSON and post-delivery wait timeout. | No wrong-window input or duplicate effect; ambiguous targets refuse; uncertain deliveries remain uncertain; owned input releases on graceful cancellation; broker/leases recover without cancelling unrelated work. |

Compare legacy and hybrid on identical fixtures and board state, separating cold
startup, warm metadata, tree traversal, capture/decode, delivery, wait/verification,
Modular HTTP time, model-call count, CPU/RSS and bytes/tokens. Use at least 30
local repetitions per operation for p50/p95; app-load and gesture durations must
be reported separately. Use paired complete tasks with unchanged Modular settings.
Do not draw an E2E latency conclusion from the five health-command samples.

The existing [timing record](../../projects/desktop-control/evidence/speed-followup-timings.summary.json)
has 10 model calls, 21.734 s total planner time and 5.930 s tool time across the
controlled three-request open/draw/save workflow. Its associated measured E2E
run was 31.537 s. These are historical individual runs, not current distribution
baselines. Local waits/post-action state and fewer unnecessary decisions are
more promising than assuming a language rewrite removes provider latency.

Initial acceptance targets, to confirm against paired measurements:

- No existing supported workflow loses capability; all relevant legacy tests
  pass, including scoped terminal input, save/checkpoint/reattach and cancellation.
- At least 20/20 repeated native fixture launch/click/type/verify tasks succeed;
  all negative scope/ref/replay tests refuse safely. All seven PoC rows have
  recorded results before changing the default.
- A complete focused fixture snapshot has p95 at most 1 s; action plus local
  verification at most 1 s excluding intentional gesture/loading time. Compare
  E2E paired tasks for at most 10% median regression and no extra model calls
  caused solely by polling. These are targets, not measured promises.
- Native drawing and a scratch WASM stroke pass their visual checks; multipoint
  drawing remains explicitly routed to legacy. A full backend replacement is
  not accepted while a required operation has no equivalent.
- Overlay/capture isolation, single-use authorization, no replay, focus/human
  handoff, storage bounds and restored leases pass. No raw trees, captions,
  images, typed text or credentials enter operational logs.
- Modular URLs/model/options and credential locations, libfx integrity, service
  configuration, MCU boot, boot default and saved user settings remain unchanged.

After future Python/setup changes run
`python3 -m unittest discover -s tests -v`; after shell changes run
`bash -n setup.sh scripts/doctor.sh`. Run focused tests on ARM64 and explicit GUI
experiments separately. Unit success and API success do not establish a person's
physical display/touch observation.

## 6. Phases, risks and rollback

| Phase | Deliverable | Exit gate |
| --- | --- | --- |
| A. Freeze and probe | Pin artifact/license, preserve legacy baseline, run observation-only health checks. | Binary compatibility is demonstrated; native-window coverage remains open in this assessment. |
| B. Read-only integration | Add adapter/binding, accessibility beside current pixels, narrow capability report. | Native fixture and rgbPaint trees, inaccessible app handling, scope and capture transforms pass. |
| C. Semantic actions | Add negotiated ref click/type and bounded waits behind hybrid opt-in. | Permission, stale/ambiguous refs, failure disposition and native verification pass. |
| D. Required application coverage | Reviewed WASM recipe; screenshots and retained drawing; guarded scroll/drag only when ready. | Seven PoC rows and performance/safety targets pass. |
| E. Opt-in rollout | Reviewed frozen source, focused ARM64 validation, explicit frontend backend selection. | Repeatable success and rollback rehearsal; user default change is a separate decision. |
| F. Selective retirement | Remove only proven-redundant observation/input code. | Each removed operation has accepted parity and retained rollback artifacts. Continuous paths may remain permanently. |

Primary risks are incomplete app accessibility, opaque window binding, capture
frame/crop differences, human-input guard mismatch, and loss of continuous drawing
if drag is substituted. Debian distribution support is conditional even though
native health checks passed. AX traversal can add latency to the existing image
path; limit/drill observations and measure. Low root space argues for a small
private native release, not an on-device build toolchain. Desktop control remains
cooperative same-user control, not an OS sandbox.

Rollback is a per-launch return to `legacy` for the next task. Keep its binary,
private X11 tools, source, manifests and document checkpoints. Do not switch
backends in the middle of a delivered/uncertain operation. Cancel and settle only
the owned child, record partial effects, end its namespace/lease, then begin any
new authorized task from a new observation. Preserve open drawings and owned
server/browser state for handoff; do not force-close or replay saves.

If an SDK update is later needed, use the normal external `arduino` unattended
update prepare/apply/status workflow from reviewed frozen source. Honor busy
fences and preserve service/boot/settings checks. An interrupted activation uses
`torque update recover UPDATE_ID`; rollback of application routing is distinct
from runtime recovery. This proposal authorizes no deployment or boot change.

| Dimension | Existing approach | Proposed hybrid |
| --- | --- | --- |
| Native widget understanding | Window metadata and image-based reasoning | Accessibility roles/values/refs plus existing pixels |
| Native and custom canvases | Working bounded X11 paths and scoped images | Same retained path/capture capability |
| Installed apps/shortcuts | XDG registry and validated launch | Same registry; selected launch execution can move upstream |
| Fullscreen WASM | Separate launcher; generic shell-shortcut restriction blocks current app_open | Reviewed executable recipe; native host/visual guest routing |
| Observation verification | Fresh post-action image, file checks/receipts | Adds semantic predicates without removing existing checks |
| Models and orchestration | Existing Modular planner and Torque lifecycle | Unchanged providers/models; small tool/context additions |
| Dependencies/maintenance | Custom X11 code plus computer-use-linux and private utilities | Adds pinned native CLI; retire old portions only after parity |
| Portability | X11-centered behavior | Wider widget backend support; required drawing still depends on X11 |
| Latency | Measured existing task/capture baselines | Potentially fewer visual/model decisions; currently unproven E2E benefit |

Proceed with the read-only adapter and disposable native PoC. Retain hybrid
execution as the expected architecture until continuous drawing, capture isolation
and safe identity/input handling have a proven replacement.
