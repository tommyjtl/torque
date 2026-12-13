# Phase 2: model-driven native drawing

This experiment connects a cloud vision planner to the bounded local desktop
runtime. The operator authorizes a small triangle-drawing task with `--execute`.
The model receives app metadata, then a screenshot after each action, chooses its
own triangle vertices and proposes one typed action at a time. Local checks
decide whether that action can run and whether the saved result is acceptable.

It runs on the UNO Q's Linux processor. It does not flash the MCU, replace an
Arduino sketch, install an OS package or modify Torque's protected runtime.

## Data and control flow

1. `model_trial.py` runs on the Mac. It reads the existing private credential
   `~/.config/torque/local-preview.env.local`, owned by the user with mode 600.
   The file contains one `MODULAR_API_KEY` assignment. It is outside Git and is
   never copied to the board, placed in command arguments or passed to SSH's
   environment.
2. An SSH STDIO transport starts `model_worker.py --execute` as `arduino`.
   The worker checks Torque is idle, takes the exclusive project input lease and
   exposes only the registered private rgbPaint bundle. The initial observation
   contains metadata, without a desktop screenshot.
3. `planner.py` requests one tool call from `MiniMaxAI/MiniMax-M3.1-Flash` at
   the existing configured Modular endpoint. Its current image-input example is
   documented by [Modular](https://www.modular.com/models/minimax-m3-1-flash-public).
   Each request contains the current app-window PNG and bounded recent action
   results. Old screenshot images are not accumulated in the model context.
4. The worker validates the exact observation ID and `PaintTaskPolicy` grant.
   The model can launch the private app, select paint, draw one path, save the
   known fresh document, finish or abort. Each action has its own tool schema.
   No arbitrary keyboard chords, text entry, file paths, shell commands, other
   applications or system settings are exposed to this planner.
5. `DesktopSession` revalidates focus, process identity, geometry, input state,
   image freshness and the one-use observation before actual input. The worker
   monitors focus/pointer/keyboard state while waiting for the next decision.
6. Save verification independently checks three distinct non-collinear corners,
   a closed triangle, canvas bounds, minimum area and side length, saved image
   dimensions, path coverage and the fraction of ink close to the proposed path.
   Finish requires a verified save. It then closes the owned saved window and
   confirms process exit. The model's success claim alone is insufficient.

The initial all-white PNG is generated in code. All triangle drawing pixels are
made through GUI input; the final PNG is copied unchanged from the app's save.
The planner chooses the vertices. No triangle vertex template is supplied in the
prompt or injected by the executor.

## Run from the Mac

The Phase 1 private bundle and reviewed worker files must already be present in
`/home/arduino/torque/projects/desktop-control` on the validation board. No new
Python dependencies are required on the Mac.

```bash
python3 projects/desktop-control/model_trial.py --execute \
  --task 'Open rgbPaint, draw a centered triangle, and save it.'
```

This takes input control of its own new paint window. Hand over pointer/keyboard
input for the test. Success closes that window. A failure stops input and leaves
an opened window for handoff. It does not force-close a modified document.

The terminal prints action names and model request latency. Private screenshots,
decisions, timings, token counts and the saved PNG are under
`evidence/planner-TRIAL_ID/` on the Mac; the worker audit is under
`evidence/model-RUN_ID/` on the board. Provider reasoning content and headers are
not logged. Screenshots contain only the owned experiment window; credentials
and arbitrary workspace files are not available to the planner.

## Bounds and failure behavior

- Eight model calls and eight accepted actions per trial, one new app, one
  generated stroke, 2,048 maximum output tokens per model call.
- 25-second provider timeout, 30-second observation expiry, 35-second transport
  idle limit and a 180-second local task deadline. The Mac stops requesting new
  decisions after 165 seconds. These are cooperative bounds, not a hard-kill
  input-release guarantee.
- Provider/network errors do not trigger automatic API retries. A rejected or
  malformed decision does not send input. A stale pre-dispatch frame can be
  observed again and replanned within the same call budget. An interrupted
  action that may have affected the app is never replayed automatically.
- Connection EOF, SIGINT/SIGTERM/SIGHUP, detected human input or focus loss stops
  control and releases owned input. State polling can miss brief human events.
  This is a normal-user experiment, not an OS sandbox.
- Provider tool arguments are untrusted. Unknown tools, extra fields, duplicate
  JSON keys, non-finite/outside coordinates, other app IDs and out-of-order
  actions are refused. Only completed single-tool responses are accepted.

## Permission integration boundary

The explicit operator grant is local to this side project. `task_policy.py` is
not a replacement for fx or production Torque permission decisions. Existing fx
checks and code are unmodified. This experiment is not callable from normal
Torque chat, and `torque --desktop` remains unimplemented. Before exposing these
tools there, production Torque must create and enforce an equivalent scoped
grant through its existing permission flow. Voice integration is also deferred.

This measures a narrow screenshot-informed planning loop with fixture-specific
canvas detection and semantic paint actions. It does not establish general UI
grounding, arbitrary app control, Jev/Gemma performance, unrestricted recovery,
or production desktop-agent reliability. See the aggregate evidence in
[RESULTS.md](evidence/RESULTS.md).
