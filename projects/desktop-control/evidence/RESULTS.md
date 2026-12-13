# UNO Q desktop control — measured results

## Phase 2 — screenshot-informed model loop, 2026-11-07

The final action-specific tool adapter completed three fresh-profile triangle
tasks using `MiniMaxAI/MiniMax-M3.1-Flash` through the existing Modular endpoint.
The planner ran on the Mac, with only owned paint-window screenshots sent to the
provider. Its credential stayed in the private file on the Mac and was not
forwarded in SSH arguments or environment. The normal-user worker executed
locally on the UNO Q through the Phase 1 runtime.

| Request variation | Whole workflow | Model calls | Saved pixel checks |
| --- | --- | --- | --- |
| Tall, narrow triangle, tip up | 19.944 s | 5 | Passed |
| Upside-down triangle in upper half | 24.531 s | 5 | Passed |
| Centered triangle | 21.160 s | 5 | Passed |

Each sequence was launch_app → select_paint → draw_path → save_document → finish.
The model chose different normalized vertices for each task. Screenshot canvas
bounds came from the known-fixture detector; no operator selected coordinates
between actions and no scripted triangle vertex template was supplied.
The saved [tall](phase2-tall.png), [inverted](phase2-inverted.png) and
[centered](phase2-centered.png) PNGs were copied unchanged from GUI saves.
Their images were visually reviewed. Independent geometry checks also confirmed
the tall aspect/tip direction, inverted tip/upper-half position and centered
bounding box. These task-specific checks do not constitute general language
understanding or UI-grounding evaluation.

All three had 100% proposed-path coverage and 100% ink precision within the
five-pixel verifier tolerance. The worker independently checked dimensions,
closed/non-degenerate triangle geometry, bounds and ink. It did not accept a
model success claim as proof. All owned input was released and all saved app
windows closed. Postflight showed no paint/Inkscape experiment windows, idle
Torque, no pending approvals, a ready device and unchanged daemon epoch/release.

Across the final 15 planner calls, request latency was 498.97–3,401.39 ms, with
median 1,112.52 ms. Whole-workflow median was 21.160 s, which includes launch,
captures, validation, GUI execution, verification, SSH transport and close.
These small samples are not production latency/accuracy guarantees.

Development evidence is retained in the [aggregate summary](phase2-planner.summary.json).
An earlier generic-tool adapter completed one centered run, then rejected two
variation attempts before app launch when unused path fields appeared on the
launch decision. The final adapter exposes a separate schema for each action;
the worker's policy was not relaxed. Two earlier read-only provider probes also
exercised image/tool requests. The final three clean runs do not erase those
earlier format failures. No interrupted GUI action was retried.

Fifteen new Phase 2 tests cover default denial, one-app/one-stroke ordering,
unknown tools/apps/fields, stale observation IDs, non-finite/outside/degenerate
paths, truncated/multiple/duplicate-field tool responses, image transport hashes,
provider failure without retry, credential file mode, child environment
separation and independent saved-ink precision/coverage. All **45 distinct desktop
tests passed locally and on ARM64**. The complete local suite passed **615 tests,
15 optional skips**.

The grant remains specific to this operator-invoked experiment. It is not wired
into production fx, normal Torque chat, `torque --desktop` or the voice orb.
Shell, arbitrary text, foreign file paths, other apps, MCU control and system
settings are unavailable to the planner. No protected-runtime update, OS package
installation, service configuration change or MCU command was issued. General
desktop permissions/integration and arbitrary-task recovery remain future work;
see [architecture and boundaries](../PHASE2.md).

## Phase 1 — rgbPaint, 2026-11-07

The user suggested a simpler native painter after Inkscape's small-screen
interface complicated repeatable automation. The benchmark moved to rgbPaint
0.8.7-7, privately extracted from its pinned Debian ARM64 archive. The existing
GTK2 libraries resolved all runtime dependencies. No OS package installation or
service/display configuration change was issued.

Three isolated-profile runs passed the complete open → observe → draw → save →
verify → close workflow. Canvas bounds came from the screenshot, with a check
that the whole 360×240 blank canvas was visible at 100%. No manual pixel selection
was needed within the runs. The expected normalized house trajectory is a known
fixture, not a model-generated plan. No model API or voice session was used.

| Run | Whole workflow | Result |
| --- | --- | --- |
| 5a1573f8635d43a9a21b1b57ea14a8f1 | 7.839 s | Passed; saved and closed |
| d01a8b62d8e049a381ee9237c9ea57d3 | 7.640 s | Passed; saved and closed |
| de2068ddb4ed4a95ada91dc73d94c2e8 | 7.407 s | Passed; saved and closed |

Median whole-workflow time was 7.640 s. The requested 1.8 s stroke took
1.804–1.809 s for its 109 scheduled motion updates. All three PNGs had identical
SHA256 `32e82eb512e585cad474f72ccda5063fb6fa1b69663d5a1759b003b3974289f2`,
616 ink pixels and 100% expected-path sample coverage within the verifier's
nine-pixel tolerance. The [controlled saved PNG](phase1-house.png) contains the
GUI-produced drawing, copied unchanged. Screenshots were visually inspected;
the app and canvas fit on the 640×480 desktop.

The runtime now has default-deny authorization callbacks, a cooperative exclusive
lease, PID/start/boot identity checks, expiring single-use observation IDs,
pre-dispatch image/geometry validation, bounded typed input and owned-input
release. Outside pointer/key state and focus changes produce sticky handoff.
Polling can miss brief events; this is not an OS security boundary. The ASCII
typing adapter is unit-tested but not accepted through a live text-entry test.

The private app catalog contains 52 metadata entries from XDG desktop files,
shortcuts and two explicit private bundles. Names/IDs/categories and launcher
fingerprints are indexed without raw Exec commands. Generic registered-app
launching remains future work; the benchmark uses its trusted project launcher.

Thirty distinct desktop tests passed on the Mac and ARM64. The ARM run also
repeated seven legacy tests under their old copied filename (37 executions).
The full Mac repository suite passed **600 tests, 15 optional skips**. Checks
include stale frames, PID reuse, expired/reused tokens, default denial, input
release, cancellation, lease exclusivity, human handoff, clipped/ambiguous canvas,
registry precedence/fingerprints, blank fixture contents and saved-pixel checks.

The [summary](phase1-paint.summary.json) records no remaining paint/Inkscape
experiment windows, no installed rgbPaint system package, a ready device,
idle Torque, zero pending approvals and the same daemon epoch/release observed
before these rgbPaint runs. No MCU, runtime-update or service-control command
was issued. The protected production runtime and `torque --desktop` integration
are outside this experiment.

Inkscape Phase 1 attempts stopped before drawing when geometry or a safe paper
region could not be verified. Their repeatable workflow is not accepted; the
earlier manually guided Phase 0 result below remains valid.

## Phase 0 — operator-guided baseline

Measured on 2026-11-07 Pacific time. This is an operator-guided execution spike,
not autonomous desktop-task completion. Codex used screenshots during development
to choose controls and coordinates; the prototype itself made zero model API
calls and opened no microphone or voice session.

## Verified result

- The pinned ARM64 `computer-use-linux` v0.7.47 binary runs on the UNO Q.
- Xfce/X11 `:0` and the 640×480 root display were verified. Project-local
  `wmctrl`, `xdotool` and `libxdo3` resolved the initial window/input dependency
  gaps. No OS packages were installed.
- Window enumeration and scoped PNG/JPEG capture worked through the backend's
  local STDIO MCP interface. Actual screenshot calls verified capture; the
  metadata-only doctor report alone did not establish it.
- Real XTEST double-clicks opened the Little Macintosh desktop shortcut and GTK
  chooser, then Mac OS 8.0 in Chromium. Guest menus responded. The user closed
  it, the disappearing-window guard stopped input, and it was not reopened.
  **A MacPaint drawing was not completed.** The user chose Inkscape next.
- Inkscape 1.4, Debian package 1.4-6, ran from a privately extracted ARM64 bundle
  with its own profile/config/data/cache. The blank input SVG contained no shapes.
- A bounded XTEST path drew a house outline with the GUI pencil tool. UI palette
  actions set no fill and a black stroke. Ctrl-S saved the document, and parsing
  the GUI-saved SVG confirmed one path. The saved document was copied unchanged
  to [phase0-house.svg](phase0-house.svg).
- All owned mouse/key state was released after the probes. The application is
  closed at handoff. A preserved SVG and private screenshots retain the result.

## Measurements

These small samples are an execution baseline, not general performance claims.
Window queries used five warm-backend calls; each image format used three calls.

| Operation / resource | Observation |
| --- | --- |
| Warm window query | 65.82 ms median; 64.11–77.77 ms |
| Scoped PNG capture | 193.99 ms median; 137.27–198.80 ms; 45,546 bytes |
| Scoped JPEG, quality 70 | 229.55 ms median; 187.25–233.70 ms; 35,819 bytes |
| House outline trajectory | 1,800 ms requested, 1,801.70 ms execution; 109 scheduled motion updates |
| Whole stroke call, including preparation | 1,990.79 ms |
| Inkscape CPU during that stroke | 47.7% of one CPU core, sampled from the application process |
| Backend proportional memory | 21.8 MiB PSS before capture, 48.8 MiB after capture |
| Inkscape proportional memory | 145.5 MiB PSS; 177.9 MiB RSS |
| Inkscape idle CPU sample | 0.0% over two seconds |
| Prototype inference / voice calls | 0 / 0 |

PSS accounts proportionally for shared mappings; RSS is also recorded in the
[measurement JSON](inkscape-benchmark.summary.json). These are sampled values,
not continuously measured peak-memory bounds. JPEG reduced bytes in this scene
but did not reduce capture latency.

## Findings and limits

1. **The local executor can drive a continuous path without inference per point.**
   A future planner/decision model supplies the action and path; validation and
   interpolation remain local. This experiment does not benchmark Jev, Gemma,
   image grounding or end-to-end decision latency.
2. **Accessibility is currently blocked by the existing setting.** AT-SPI bus
   discovery worked, but tree extraction reported accessibility disabled. No
   setup command or desktop-setting change was performed. Pixel-based operation
   worked without claiming semantic understanding of the app.
3. **Small-screen geometry matters.** Inkscape's default controls require a
   window around 1,190–1,285 pixels wide on the 640-pixel display. The experiment
   used the visible canvas. Tool changes altered viewport placement, and a Save
   As dialog was too large for the display. The final save used Ctrl-S to the
   known experiment document. Future action plans must re-observe after layout
   transitions and use explicit capture/canvas coordinate frames.
4. **Input timing is application-dependent.** The classic emulator's menus were
   less reliable with short click pulses. The conservative probe includes small
   settle/press intervals. Native Inkscape accepted continuous XTEST strokes;
   this is not a smoothness or compatibility guarantee for every application.
5. **Human handoff remains explicit.** Focus/window changes stop a gesture and
   release owned input. Universal detection of simultaneous human input is not
   implemented. This prototype is not a permission broker or an OS sandbox.

## Checks and preservation

Seven focused bounds/input-release tests passed on ARM64. The complete repository
suite passed **576 tests, 15 optional skips** on the Mac. Coverage includes path
bounds, invalid paths/durations, refusal while user input is held, focus loss,
interrupted motion, reverse-order key release, and the observation probe refusing
input/shell tools. The preparation refusal was also checked with a simulated
live owner identity. Full private dependency preparation completed successfully.

The [preservation check](preservation.summary.json) found no protected-file hash
changes, no installed Inkscape OS package, and a ready/idle Torque daemon.
No service, boot-selection, display-resolution, MCU firmware or protected runtime
update was issued. Inkscape's own window/profile changes were confined to the
experiment. Captures and logs are private evidence; only aggregate summaries and
the controlled SVG are intended for version control.

The accepted future `torque --desktop` mode, production permission checks, model
image transport, planner/decision-model experiments and OpenAI voice handoff are
not implemented by Phase 0. The existing voice orb remains conversation-only.
