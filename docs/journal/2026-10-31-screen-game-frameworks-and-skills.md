# Screen games: framework experiments and Torque skill direction

**Date:** 2026-10-31, America/Los_Angeles; device experiment timestamps are
November 1 UTC.

**Status:** On-device 2D rendering experiments complete. pygame-ce is the selected
starting point for a screen-game prototype. Raylib is the first candidate for a
separate 3D trial. Game skills and daemon-to-desktop launch integration are
proposed, not implemented or deployed by this journal entry.

**Follow-up:** The [skill rollout and first 3D trial](2026-10-31-screen-game-skill-rollout-and-3d.md)
records the subsequently installed skill, successful agent-launched window and
measured 3D scene results.

## Decision

Torque should have a focused screen-game skill so an ordinary request such as
“build a keypad-controlled Breakout game” can select a known framework, discover
input, create the project and validate it without repeatedly exploring libraries
or changing system configuration.

| Requested project | Framework direction | Evidence boundary |
|---|---|---|
| General 2D screen game | **pygame-ce** | Rendered correctly, retained about 62 loop updates/sec in the tested 1,000-object workload, and worked with Torque keypad input |
| Explicitly retro/pixel-art game | **Pyxel**, optional alternative | Rendered correctly and retained about 60 updates/sec at 1,000 objects; higher measured memory use; Torque keypad integration not separately exercised |
| Simple 3D screen game | **Raylib through `pyray`**, experimental candidate | Installed and rendered 2D correctly using the FD702 GPU; no 3D scene was tested |
| Widget-heavy interface with game elements | Consider **Kivy** | Rendered correctly; slower in this moving-rectangle workload, which does not assess its UI strengths |
| Arcade project | Defer as a default | Current release's required Pymunk binary was unavailable for the tested ARM64/Python 3.13 combination; rendering was not tested |

Respect an explicitly requested framework. If its requirements cannot be met,
report the actual conflict and explain an alternative rather than silently
switching dependencies or accepting an obsolete package version.

These are practical engineering choices for this board, not measured rankings of
agent coding success. GPU acceleration alone did not predict performance, and
the 2D results do not rank 3D engines.

## Experiment and retained evidence

The user authorized finite experiments on the running UNO Q. Tests used Linux
ARM64, Python 3.13.5, Xfce/X11, Mesa 25.2.6 and the freedreno FD702 renderer with
desktop OpenGL 3.1. The desktop was 480×640 portrait at inspection; the earlier
landscape selection had not persisted through that boot. Rotation was left alone.

Each runnable framework displayed a 440×320 window with moving 10×10 rectangles.
Two 200-object passes and one 1,000-object pass requested approximately 60 updates
per second, with a two-second warm-up and eight-second measurement interval.

| Framework | 200 objects, two passes (updates/sec) | 1,000 objects (updates/sec) | CPU at 1,000 (one core %) | Peak process RSS at 1,000 |
|---|---:|---:|---:|---:|
| pygame-ce 2.5.8 | 61.8 / 61.8 | 61.9 | 68.5% | 102.5 MiB |
| Raylib Python 6.2.0.0 | 59.6 / 59.6 | 31.2 | 98.2% | 95.8 MiB |
| Pyxel 2.9.9 | 60.0 / 60.0 | 59.9 | 62.0% | 174.6 MiB |
| Kivy 2.3.1 | 50.4 / 50.7 | 26.6 | 119.2% | 115.4 MiB |

These count loop/draw callbacks, not optical frames or independently measured
display presentation. Pygame's frame limiter allowed approximately 62 updates/sec
on the approximately 60 Hz display. Implementations used each framework's usual
simple drawing style, not equivalent optimized batching. Process CPU excludes
Xorg, the compositor and VNC. Short rectangle trials do not establish complex
game, physics, audio, thermal or long-duration performance.

Independent X11 screenshots confirmed drawing in all four windows. After the
user woke the keypad, a separate 35-second pygame-ce trial imported the installed
`torque.input.Keypad`, received one left-action press and four held-input frames,
and saved a screenshot with the paddle displaced left. Right and pause were not
exercised. Aggregate actions were retained; no raw keystroke stream was saved.
Software captures do not establish a person's observation of the physical panel.

The separate test venv stayed under the user's project storage. No runtime update,
OS package installation, MCU command, firmware upload, Arduino app start/stop,
service change, boot change or input permission change was performed. Torque
remained ready and idle on release `0.2.0-2e67ba11bcd4`, with the same service PID
and activation time; UNO Q Base Controller remained the running Arduino app.
Trials exited and the keypad lease was available and released afterward.

See the [experiment report](../../projects/framework-lab-2026-11-01/README.md),
[structured results](../../projects/framework-lab-2026-11-01/evidence/results.json),
and [keypad result](../../projects/framework-lab-2026-11-01/evidence/keypad-result.json).
That project retains scripts, exact installed versions, raw trial logs and screen
captures, including the Arcade installation failure and measurement limitations.

## Proposed skill structure

Start with one packaged **`uno-q-screen-games`** skill, with a short selection and
lifecycle guide, a pygame-ce 2D reference and a finite starter project. Reuse the
existing [input skill](../../agent/skills/uno-q-input/SKILL.md) and shared keypad
API. Add a Raylib 3D reference and starter only after its device trial passes;
there is no need to create a separate skill for every library initially.

The skill should teach the agent to:

- Identify the requested output: Linux screen versus MCU 8×13 matrix. A screen
  game does not require a new sketch or a Board connection unless MCU output is
  actually part of the requested behavior.
- Choose pygame-ce for ordinary 2D requests; select Pyxel deliberately for a
  retro brief. Treat Raylib 3D as experimental until its acceptance evidence exists.
- Discover the current display dimensions, orientation and session access.
  Support the observed size instead of assuming landscape or forcing rotation.
- Use the supplied Python environment and pinned, validated dependencies. Report
  missing packages or desktop access; do not mutate the active release, install
  OS dependencies, broaden permissions or change services as a routine fallback.
- Discover keypad capabilities and use `torque.input.Keypad`, with held state for
  motion, press edges for pause/confirm, bounded polling and disconnect cleanup.
  Report selected controls; preserve explicit autoplay requests.
- Keep game simulation separate from rendering and input so finite scripted runs,
  reproducible random seeds and game-state checks can validate actual behavior.
  Capture screenshots for layout checks and report frame-time/resource evidence.
- Put generated games under `projects/`; preserve reference templates. Provide
  clean close/Escape/cancellation behavior, release input ownership and close
  windows. A request to build a game alone does not authorize running it.

Agent instructions should route screen-game requests to this skill once packaged
and validated. The current input routing already handles interactive projects;
its successful keypad discovery should be reused rather than replaced.

## 3D acceptance and desktop launch work

Raylib is a reasonable first 3D candidate because its Python binding is already
installed and its graphics context worked on the board. The upstream project
documents [Python bindings](https://github.com/electronstudio/raylib-python-cffi)
and Raylib supplies a [3D geometric-shapes example](https://www.raylib.com/examples/models/loader.html?name=models_geometric_shapes).
This is a candidate selection, not a claim of validated UNO Q 3D performance.

A separate authorized finite trial should exercise depth-tested geometry, a
camera, keypad movement and a small textured scene, with increasing scene
complexity. Record actual context/renderer, frame times, CPU/RSS and screenshots;
check both movement directions, disconnect and cleanup. Establish a useful scene
budget from results before teaching the agent a performance target. Do not
generalize the 1,000 individual 2D draw-call result to mesh rendering or promise
60 FPS for arbitrary 3D games.

Both 2D and 3D need a supported launch path from Torque's daemon to the user's
desktop session. External SSH with explicit display access worked in these
experiments; it does not establish that managed agent execution works. Validate
display discovery/authentication without exposing cookies, permission-policy
handling, cancellation and process ownership. The keypad's passive reader does
not grab the device, so desktop shortcuts/focus conflicts also need attention.
Do not solve launch access by changing the service's protection or boot defaults.

The next implementation milestone is the pygame-ce starter and its managed
launch/input lifecycle; the 3D trial is a separate follow-up. This entry records
the direction and evidence without deploying new skills or starting more demos.

## Checks

This turn changes documentation only. Journal links were checked against the
retained files. The preceding experiment's required Python suite ran 452 tests;
its permitted rerun had one existing process-control `PermissionError` and two
skips, as documented in the experiment report. It was not a clean suite pass.
