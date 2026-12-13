# Screen-game skill rollout and first 3D experiment

**Date:** 2026-10-31, America/Los_Angeles; board timestamps are November 1 UTC.

**Status:** Skill installed in Torque release `0.2.0-cfa36b49555b`; finite 2D/3D
starters and an actual agent-launched 3D window passed. Physical 3D controls
remain unverified because no control actions arrived in the manual trial.

This follows the [framework and skill decision](2026-10-31-screen-game-frameworks-and-skills.md).
The user explicitly requested adding the skills, updating the board and trying
3D, and asked whether an NPU could help.

## Packaged guidance and templates

Added [uno-q-screen-games](../../agent/skills/uno-q-screen-games/SKILL.md), with
separate desktop-runtime, 2D and 3D references. It chooses pygame-ce for ordinary
2D, Pyxel as an optional retro alternative, and Raylib through `pyray` for simple
3D with a finite compatibility/performance trial. Existing input discovery and
`torque.input.Keypad` are reused; screen-game routing was added to agent guidance.

The skill includes a finite 2D paddle starter, a textured 3D scene and a shared
setup/metrics helper. Preview imports no game framework and opens no display or
input. Explicit live arguments select the current desktop, normal-user display
authentication path, duration and manual/autoplay behavior. A reviewed project
venv can be selected by `--python`; the same process re-execs that interpreter
and carries the installed Torque SDK location, preserving inherited process
leases. Missing frameworks are reported, not installed into the active release.
No new dependencies were added to Torque's application bundle.

Both live starters close their windows and release input/resources. Artifacts are
aggregate timing/action summaries and screenshots, not raw keyboard streams.
Neither starter opens a Board connection or replaces an MCU sketch. The 3D
template exposes orbit, zoom, pause and Escape controls; its existence does not
claim those controls were physically exercised in this run.

## On-device trials

Raylib rendered perspective/depth-tested colored cubes over a checker-textured
ground mesh in a 440×320 window. The existing desktop remained 480×640 portrait;
no rotation or display configuration was changed. Logs identified freedreno
FD702, OpenGL 3.1 and Mesa 25.2.6. Raylib's Python distribution was 6.2.0.0, while
the bundled native engine identified itself as 6.5-dev.

| Cubes | Updates/sec | p95 interval | Process CPU (one core %) | Peak RSS |
|---|---:|---:|---:|---:|
| 25 | 59.98 | 16.77 ms | 26.5% | 96.7 MiB |
| 100 | 59.97 | 16.78 ms | 33.9% | 96.6 MiB |
| 400 | 59.97 | 16.76 ms | 51.4% | 97.0 MiB |

These were 12-second autoplay trials with approximately two seconds of warm-up.
They measure loop timing, not independently measured presentation/optical FPS.
CPU excludes Xorg, compositor and VNC. A simple unlit scene at this resolution
does not establish complex-game, shader, physics, thermal or long-duration limits.
Saved screenshots show geometry and the textured ground; they do not establish
a person's observation of the physical panel.

A 30-second `torque run` trial opened the keypad successfully but received zero
movement/pause actions. The existing 2D input result remains one left action;
no broader physical-control acceptance is claimed. A six-second autoplay run of
the new 2D paddle starter also passed at approximately 62.1 updates/sec.

After activation, a real Torque model turn loaded the skill/references, copied
the starter and helper with matching hashes, and used `run_program` to run preview
and a five-second live 3D trial. The live run exited successfully after 5.067 s,
at 59.99 updates/sec, 16.81 ms p95, 21.74% one-core CPU and 96.44 MiB peak RSS.
This establishes the daemon-to-X11 launch path with explicit desktop arguments
and the reviewed venv for this board. It does not establish other desktop
sessions, fullscreen/touch behavior or cancellation during every failure mode.
The XDG runtime-directory warning was nonfatal; no service changes were made.

See [experiment and acceptance evidence](../../projects/raylib-3d-trial-2026-11-01/README.md).

## NPU/DSP question

Graphics here use the Adreno GPU; simulation/input use the CPU. A neural
accelerator does not replace geometry rendering, depth testing or the camera.
Qualcomm's [QRB2210 product brief](https://docs.qualcomm.com/doc/87-61720-1/87-61720-1_REV_D_Qualcomm_Dragonwing_QRB2210_Processor_Product_Brief.pdf)
identifies a Hexagon audio DSP with lightweight-inference capability. Inspection
found `/dev/fastrpc-adsp`, but no `/dev/accel` endpoint or `libQnn*` libraries in
the inspected standard library locations. This bounded check does not prove
another runtime cannot exist; it establishes no working NPU inference path.

Learned NPC decisions or camera-driven input could justify a separate inference
experiment later. No DSP service, model runtime or OS package was installed,
and the closed GPU speech experiment was not reopened for this graphics work.

## Reviewed update and verification

The local working tree contained unrelated changes. Deployment source was frozen
under `/home/arduino/torque-update-sources/screen-games-20261101-01` by copying the
active release's application inputs, adding the new skill directory and inserting
only the screen-game routing paragraph. An input-hash comparison admitted exactly
eight changed/added paths: `agent/AGENTS.md` and seven new skill files. Dependencies,
other source and user workspace instructions were preserved.

The external normal-account updater performed:

- Transaction `1e9f4692924b4ca3b49e3cf18b43371f`, application scope.
- Base `0.2.0-2e67ba11bcd4`; target `0.2.0-cfa36b49555b`.
- Prepared validation passed; apply reached `committed`.
- Daemon PID changed from 1000 to 3351; epoch changed from
  `5f9d74d15c944c5ab77211a47f49065b` to `e4c8716b0add4dbd8cb8dffb77f2e8c7`.
- Updater verification preserved MCU boot identity, boot default, service and
  settings hashes, model/session/default permission state, and readiness.
  `NoNewPrivileges=yes` remained in effect. No firmware upload occurred.
- The engine reported `uno-q-screen-games` in its discovered skills; the actual
  model/program acceptance turn then completed and returned to `end_turn`.
- Re-preparing identical source returned `unchanged` and `no_restart: true`,
  retaining the same new epoch/PID.

No sudo activation script, administrator bootstrap, live-release edit, OS package
installation or service-permission change was used. All finite trials ended;
no MCU program was flashed or Arduino app started/stopped.

The skill validator passed, local relative references resolved, both previews
passed, and all **452 Python tests passed with two skips**. The earlier framework
experiment's process-permission test failure was not reproduced in this run.
Rollout summary and reviewed path hashes are retained with the experiment.

## Follow-up: persist experiment context in the installed skill

The user asked that future Torque sessions pick up the findings directly. The
3D reference now records the 25/100/400-cube results and their measurement limits,
the successful actual agent launch, and the absence of physical 3D-control
acceptance. The desktop reference now identifies the existing reviewed project
interpreter and its package versions, with the validated X11 arguments and a
requirement to recheck availability/authorization. GPU/CPU responsibilities and
the unverified NPU inference path remain explicit.

A second frozen source was based on the then-current release and changed only
`references/3d.md` and `references/desktop-runtime.md` inside the skill. The skill
validator and local reference checks passed; no Python/setup/shell code changed.
Transaction `9a56258c08844d45add6405b8a34abfc` committed release
`0.2.0-bcc6234fe2c9`, with daemon epoch `a6e113e5fc6e449487cf153b48850919`
and PID 3744. The updater again verified preserved MCU boot, boot default,
settings and service configuration. Engine discovery includes the screen-game
skill. A read-only model turn correctly recovered the framework choices, existing
project interpreter, measured cube range, and the unverified NPU/physical-control
boundaries from the installed references, without running new demos.
