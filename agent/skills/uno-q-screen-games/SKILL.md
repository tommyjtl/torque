---
name: uno-q-screen-games
description: Build and validate UNO Q Linux screen games, including Python 2D and simple 3D starters and input guidance for manual Mojo games.
---

# Linux screen games

For a requested native Mojo game, keep the project's Mojo toolchain and
platform layer. Read the `uno-q-joycons` workspace skill when available for
the dual Joy-Con SDL2 mapping and C-to-Mojo input example. Use the common
display, exit and validation conventions below. The Python starter and
interpreter instructions apply to Python projects.

Use **pygame-ce** for ordinary 2D games. Use **Raylib's `pyray` binding** for
simple 3D, starting with a finite compatibility trial. Pyxel is an optional
choice for an explicitly retro brief. Preserve a user's requested framework.
These choices come from finite UNO Q trials, not promises for arbitrary scenes.

Open games fullscreen by default on the current display, fitting its actual
dimensions and orientation. Keep an explicit `--windowed` option for debugging
or a user's windowed request. Use desktop-sized fullscreen without changing
display resolution, rotation, services or boot configuration. Reserve **0 for
exit** in generated games (`KP0` through the keypad API; support ordinary `0`
where the window receives it). Show `0 exit` in the legend and close/clean up on
a press edge. Keep Escape as an additional exit, not the only one. Do not remap
keyboard firmware or bind 0 globally. Fullscreen is not permission to start a game.

Read [desktop-runtime.md](references/desktop-runtime.md) for environment and
launch requirements, then [2d.md](references/2d.md) or [3d.md](references/3d.md).
Copy the relevant starter **and `screen_common.py`** from `assets/` into
`projects/<name>/`, then adapt that project. Packaged assets are references.

The screen belongs to Linux. A screen game does not need an MCU upload, another
Arduino app, a Board connection or a matrix lease. If the requested game also
uses MCU output, use `from torque import Board, Frame` for that part.

For manual play, check `input_capabilities` and read the available `uno-q-input`
skill. Use `torque.input.Keypad` for Python keypad controls. Discover Joy-Cons
separately. Avoid hardcoded event nodes and device addresses. Keep input and
simulation local, use held state for
movement, press edges for pause/confirm, and exit or pause on disconnect. The
passive reader does not stop desktop shortcuts from receiving the same keys.

Build/preview without opening a display. Execute only when authorized; preserve
explicit autoplay and duration. Before a live run, establish the actual desktop
endpoint, authentication path, usable dimensions and a project environment with
the selected framework. If unavailable, report the specific missing piece.
Do not install OS packages, change services/permissions/rotation/boot or modify
the active release to make a game run. Runtime dependencies are not supplied by
this skill update. Use the managed interpreter for the project entrypoint; the
starter's explicit `--python` can select an already-reviewed project venv.

Use a bounded trial first, a visible control legend, clean window exit and input
cleanup. Keep simulation testable with scripted controls and deterministic seeds.
Verify input changes game state and that state reaches a drawn frame. Save useful
screenshots and frame-time/resource summaries, not raw keystrokes. Distinguish
software captures from a person observing the physical screen. Use appropriate
frame/scene budgets measured on the board; GPU support is not a frame-rate promise.
