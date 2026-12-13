# Desktop and project runtime

The validation board's Xfce/X11 session was reachable as the normal `arduino`
account at display `:0` with `$HOME/.Xauthority`. These are observed values,
not universal defaults. Check the current desktop before selecting arguments;
do not print X11 cookies, credential files or the environment. Keep screenshots
inside the project. A missing/inactive desktop is a reported prerequisite.

The managed interpreter contains Torque but does not necessarily contain pygame
or Raylib. Do not pip-install into `/opt/torque/current`. A separately reviewed
project venv can contain game dependencies. Both the external operator and agent
must respect normal permission checks; changing interpreter does not expand
authorization. If no usable environment exists, report it and prepare a concrete
dependency plan under the applicable policy.

The validation board already has a reviewed Python 3.13 project environment at
`/home/arduino/torque/projects/framework-lab-2026-11-01/venv/bin/python`, containing
pygame-ce 2.5.8, Raylib Python 6.2.0.0, Pyxel 2.9.9 and Kivy 2.3.1. Prefer this
existing environment for compatible trial projects after checking that the path
still exists; do not reinstall libraries or assume every board has it. Its
presence does not mean those packages are in the managed Torque interpreter.

Copy `screen_common.py` alongside the chosen game starter. Run it first with
`--preview`; this imports no game framework and opens no screen/input. For a
finite live trial, use `--play --seconds 15 --input none` for explicit autoplay,
or `--input keypad` for manual play. Pass the discovered `--display` and
`--xauthority` if they are not already in the launching desktop environment.

If the supplied interpreter lacks the framework, `--python /absolute/project/venv/bin/python`
explicitly re-execs that reviewed interpreter. The starter carries the installed
Torque SDK location into this same process and retains inherited process leases.
The venv must use a compatible Python version. No dependency installation,
service edits or privilege elevation happens in the starter. Use only known
project environments, not a guessed executable or a path outside authorization.

Run through normal `run_program`/`torque run` workflows when authorized. A managed
agent run does not inherit the interactive desktop's DISPLAY/XAUTHORITY; explicit
validated arguments are necessary there. Both launch paths remain subject to
existing authorization, timeout and cancellation behavior. Do not bypass a denial
using a shell, an alternative launcher or a second process. Finite starters cap
duration at 90 seconds to fit the existing 120-second program-tool limit.

An actual agent `run_program` trial passed on this board using the copied 3D
starter/helper, that project interpreter, `--display :0`, and
`--xauthority /home/arduino/.Xauthority`. The trial copied templates into its own
`projects/screen-skill-acceptance/` directory and saved an image and timing JSON.
Recheck desktop/input availability and preserve execution authorization on a new
request; the previous successful trial is compatibility evidence, not standing
permission to start windows. An XDG runtime-directory warning was nonfatal for
this X11 run and did not require changing the service environment.

`--input keypad` fails if no usable keypad exists; it never silently becomes an
autoplay demo. `--input none` opens no keypad. A busy reader is not a reason to
kill another project. The starter does not grab the OS input device or record
keys, and the game window must still pump its own UI events.

The initial 2D experiment ran portrait at 480×640 despite an earlier rotation
selection. Inspect rather than assuming landscape. The starters now default to
fullscreen at the current desktop size and never change desktop resolution or
rotation. Use `--windowed` for a debugging window; only then do `--width`/`--height`
select its size (default 440×320). Raylib creates a hidden window, calls
`toggle_borderless_windowed()`, then shows it; setting the borderless config flag
alone did not enable fullscreen in the installed build. Pygame-ce uses
`display.set_mode((0, 0), FULLSCREEN)`.
Update layout/camera sizing from the actual created surface dimensions instead
of retaining the initial debugging size.
