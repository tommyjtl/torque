# Torque desktop control

**Current status:** the [standalone integration](PHASE3.md) connects the native
GPT-Live 1 voice overlay to Modular MiniMax planning, registered app discovery,
scoped GUI tools and Torque's permission broker on the UNO Q. The SDK and native
launcher are installed. Real GPT-Live voice → Modular planning → GUI drawing/
save → spoken reply checks passed using synthesized speech and the physical
audio helper, along with isolated capture and native allow/deny/cancel fixtures.
Real-person microphone accuracy and acoustic audibility still need a person to
check. The historical Phase 0–2 experiments below remain separate.

## Hybrid accessibility backend

The opt-in `--desktop-backend hybrid` adds pinned agent-desktop 1.3.1 observations
and `element_click`/`element_type` to the existing planner and Torque broker.
Numeric X11 window IDs, scoped captures, paint ownership/saving, continuous drawing
and terminal policy retain their existing implementations. No Modular model or
endpoint changes are part of this migration. Torque Desktop and Torque Voice now
default to Hybrid at the user's request; `legacy` remains an explicit rollback.

Prepare the native CLI and matching helper privately on the UNO Q:

```bash
python3 prepare.py --download --agent-desktop
```

This does not activate a frontend, install OS packages or change services. The
native frontend defaults to Hybrid; an explicit `--desktop-backend hybrid` also
works. See [native usage](native-voice/README.md#hybrid-backend). Choose
`--desktop-backend legacy` for rollback. Keep the old backend and vendor tools.

Each task uses a private, untraced ref namespace. Current accessibility context is
bounded to 256 nodes/24 KiB, and old trees are excluded from planning history.
Only unique process-generation/title/geometry bindings can expose semantic
actions. Incomplete/unavailable trees retain the visual route. A mutation is
never replayed after uncertain delivery. Owned recipe window handoffs return
fresh metadata without refocusing; foreign focus and human input still stop control.

Little Macintosh has a reviewed Python launch recipe for release 0.1.11, including
its known desktop shortcut. Its entrypoints and manifest are checked, a changed
`latest` refuses, and an occupied server port/browser profile is not taken over.
Generic shell launchers remain blocked. Chromium guest canvases use visual input
when no accessibility binding can be proven.

Validation and rollout details are in the [migration journal](../../docs/journal/2026-11-14-agent-desktop-hybrid.md).
The live checks include 20/20 native-widget runs, fullscreen WASM launch/handoff,
and a saved rgbPaint house. These were local controller checks, not new autonomous
model/voice accuracy tests. Combined semantic input plus fresh image/tree
verification currently takes about 1.6–1.7 seconds on the fixture.

Status: the isolated **model-driven rgbPaint trial** is working on the UNO Q.
Three final-adapter trials drew tall, upside-down and centered triangles from
natural-language requests, verified the saved pixels and closed the app. The
model chose the vertices from app metadata and screenshots. No manual coordinate
selection or scripted triangle vertices were used.

Phase 1's deterministic house workflow remains the execution baseline. See
[measured results](evidence/RESULTS.md), the [model trial summary](evidence/phase2-planner.summary.json)
and [the deterministic baseline](evidence/phase1-paint.summary.json).

Inkscape's small-screen automation remains unaccepted. Little Macintosh's new
owned launch/handoff trials close the scratch browser afterward; its MacPaint
stroke remains deferred at the user's request.

This project runs on the UNO Q's Linux processor. The connected version uses a
reviewed SDK update through the unattended updater. It does not modify MCU
firmware, boot selection, desktop settings or service configuration.

The original UI-consolidation work is retained in the
[desktop voice overlay spec](../../docs/design-spec/2026-11-07-desktop-voice-overlay.md)
for layout, parallel voice/task states, controls, lifecycle events and required
focus/capture isolation checks. The [interactive HTML prototype](ui-preview/README.md)
is retained as design evidence; its Mac preview servers remain stopped. The
native implementation and current integration boundaries are documented in
[PHASE3.md](PHASE3.md).

The [minimal browser voice adapter](web-voice/README.md) is also available at
`http://127.0.0.1:8875/` when its local server is running. The user verified the
GPT-Live 1 greeting, both live caption rows and microphone release after ending.
It is conversation-only; the canvas remains manually operated.

The [native UNO Q voice overlay](native-voice/README.md) is installed separately
as **Torque Desktop** / **Torque Voice**, with automatic startup,
Bluetooth/headphone output and a microphone-reactive miniature orb.
Synthetic rendering/control checks passed; the user deferred native live-audio
acceptance initially, then confirmed back-and-forth native conversation. Physical
touch and heard wired-fallback output remain separate checks. The original
full-screen orb remains available.

Source: [Agentic Desktop Control — Linux Computer-Use Runtime](https://app.notion.com/p/4129c894c7998180be2ad97f7e3593af).

## Phase 2: model-driven triangle trial

From this repository on the Mac:

```bash
python3 projects/desktop-control/model_trial.py --execute \
  --task 'Open rgbPaint, draw a centered triangle, and save it.'
```

The existing private Modular credential stays on the Mac. Only scoped app-window
captures go to the planner; the worker executes locally on the UNO Q over SSH
STDIO. The current task grant exposes six semantic paint operations and one
bounded triangle stroke. Saving and finishing require independent pixel checks.
The terminal shows actual action names and model latency.

The final three trials took 19.944–24.531 seconds, each with five model calls.
Their saved drawings show [tall](evidence/phase2-tall.png),
[upside-down](evidence/phase2-inverted.png) and [centered](evidence/phase2-centered.png)
triangles. Forty-five desktop tests passed locally and on ARM64; the full local
suite passed 615 tests with 15 optional skips.

See [Phase 2 usage, bounds and architecture](PHASE2.md). This is an explicit
operator-granted side-project experiment. Production fx permission checks are
unmodified; normal Torque chat, `torque --desktop` and voice do not expose it yet.

## Phase 1: small native paint app

[rgbPaint](https://packages.debian.org/en/trixie/rgbpaint) is the simpler mtPaint
spin-off, with brushes, colors, fill and selection. Its private ARM64 package is
pinned in `dependency-lock.json`. Installed GTK2 dependencies were sufficient;
the package manager, desktop defaults and services were not changed.

From this directory on the UNO Q, as `arduino`:

```bash
python3 prepare.py --download --rgbpaint
python3 paint_workflow.py --execute
```

The second command takes control of its own fresh paint window. Hand over input
while it runs. It refuses a busy Torque agent, acquires the project input lease,
opens an isolated profile with a blank 360×240 PNG and locates the complete white
canvas in the screenshot. It selects the documented paint shortcut, sends a
bounded house path through XTEST and saves with Ctrl-S. Pixel checks require
ink along the expected outline, reject empty/overfilled/wrong-position results,
and verify the image dimensions. It closes the saved window and verifies the
owned process exited. `--keep-open` instead leaves the saved result visible.

Only the initial all-white PNG is generated in code. Drawing pixels are produced
by GUI input and copied unchanged after the app saves. Every run has a new task
directory under `runtime/rgbpaint-tasks/`; private reports and screenshots are
under `evidence/paint-RUN_ID/`. A failed/interrupted action is not replayed, and a
failed window is left for handoff rather than force-killed.

## Scoped runtime and application registry

`DesktopSession` in `desktop_runtime.py` is an experiment API, not yet a Torque
tool. Input is denied unless the caller supplies an explicit authorization
callback for the operation/window. `observe()` returns an expiring, single-use
frame ID, process identity (PID/start tick/boot), window/screen geometry, capture
origin, pixel hash and optional fixture canvas region. Typed actions are click,
bounded path, key chord, bounded ASCII text, fit window and close window.

Before dispatch the runtime rechecks identity, focus, geometry, input state and
the rendered image. Geometry/image changes require a fresh observation. Focus
loss, cancellation or detected outside pointer/keyboard state stops control and
releases owned input. The project-wide lease is cooperative. State polling can
miss brief human events; it is not universal concurrent-input detection or an
OS sandbox. SIGINT/SIGTERM/SIGHUP request cancellation; SIGKILL cannot run cleanup.
Window-manager requests report dispatch separately from verified outcome.

The ASCII adapter has policy/bounds tests, but live text-entry/readback is **not
accepted** in this phase. It is limited to one US keyboard group, printable ASCII
and 160 characters without Enter. General Unicode typing, semantic app discovery,
production permissions and arbitrary-application workflows remain future work.

`registry.py` builds a refreshable JSON index from XDG `.desktop` entries,
desktop shortcuts and explicit project-bundle aliases. The board currently has
52 indexed entries. It records stable IDs, names, categories, launcher references,
window class hints and source fingerprints; it does not cache raw `Exec` text.
User hidden overrides take precedence. Ambiguous names are rejected, and OS
launcher fingerprints can be rechecked before future authorized launch adapters.

`runtime/app-registry.json` is private metadata, not a permission grant or a cache
of live windows. Only the project rgbPaint/Inkscape launchers are implemented;
general registered-app launching is not integrated. Refresh inventory when apps
change, and observe the actual window after launch. A database server is not
needed for this first catalog.

At Phase 1 completion, thirty distinct desktop tests passed locally and on ARM64;
the full repository suite passed 600 tests with 15 optional skips. These checks
and the three deterministic GUI runs did not measure model grounding or general
desktop-agent accuracy.

## Agreed direction

- Desktop access will be an explicit future `torque --desktop` mode. Ordinary
  Torque will keep desktop tools disabled by default. The flag is not implemented
  by this experiment.
- A planner or fast decision model may choose typed actions and their parameters.
  The local executor owns validation, timing, interpolation, cancellation and
  release of held input. A model call is not required for every pointer update.
- Jev/Gemma and deterministic checks are candidates to benchmark; no decision
  model or latency advantage has been accepted yet.
- Permission decisions remain in Torque. Desktop typing into a terminal must not
  silently bypass the existing shell policy.
- The existing OpenAI voice session can become the conversational front end.
  Commands will be delegated as structured tasks through Torque's authorization,
  rather than executed from caption text. Voice integration is later work; the
  current orb remains conversation-only.

## Phase 0 acceptance

1. Verify the actual graphical session, architecture and available interfaces.
2. Evaluate a pinned `computer-use-linux` ARM64 binary using its own help/doctor.
3. Enumerate windows, capture the relevant window and inspect available AT-SPI
   information without changing accessibility/service settings.
4. Use an authorized fresh Little Macintosh session and draw a bounded path
   through actual X11 input. Leave an existing user session untouched.
5. Measure capture/action latency and process CPU/RSS. Record failures and missing
   dependencies as results, not as automatic OS setup requests.
6. Cancel safely and release only input/processes owned by the experiment.

The model-free execution test establishes a baseline for later planner/decision
benchmarks. No OpenAI, Modular or Jev inference, voice capture, root installation
or network-exposed control endpoint is part of Phase 0.

## Candidate backend

`backend-lock.json` pins the upstream release, asset SHA-256 and MIT license.
The binary is project-local under `vendor/`; no global installer or setup command
is run. X11 libraries are present, while `xdotool` and `wmctrl` are absent on the
validation board. A small native XTEST probe can test deterministic input using
the installed libraries if the candidate's CLI requires those utilities.

Desktop/window captures remain private project evidence. Selected screenshots
are copied to the development workspace for inspection. The prototype itself
makes no Modular, Jev or OpenAI API calls and opens no voice session. This is a
scripted/operator-guided execution baseline, not autonomous task completion.

## Reproduce on the UNO Q

From this project directory, as the normal user, without sudo:

```bash
python3 prepare.py --download --inkscape
python3 probe.py inspect
python3 launch_inkscape.py --open
```

`prepare.py` verifies pinned hashes and extracts archives under `vendor/`; it
does not install packages into the OS. Running it without `--download` only
reports availability. The launcher uses project-local data, preferences and
caches, and refuses to start a second owned instance. It starts with an empty
SVG; all measured drawing geometry was produced through GUI input.

Use a fresh window ID from `inspect` for a capture:

```bash
python3 probe.py capture --window WINDOW_ID --output evidence/window.png
```

`click`/`draw` probes require `--execute`, the focused target window, and explicit
coordinate pairs. A path is limited to five seconds and 256 control points.
Focus/geometry changes and exceptions release owned input. Ctrl-C stops the
local probe. Universal detection of concurrent human input is not implemented;
run an input experiment while the user has handed over that window. These are
developer probes, not model tools or a security sandbox.

Inkscape's default controls are wider than the 640×480 display; only part of the
window is visible. Alt+F4 closes the experiment. The saved SVG remains in
`evidence/phase0-house.svg`. No `torque --desktop` flag is installed yet.
