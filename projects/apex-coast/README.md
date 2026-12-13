# Apex Coast for Torque

Open **Apex Coast** on the UNO Q desktop or in Games. The default launch
uses the current desktop in fullscreen with SDL2 accelerated geometry.
The launcher also offers **Watch one lap** and **Play with the Mojo
software renderer**. The demo exits when it crosses the line.

Drive one timed lap of Cobalt Bay. Hold the throttle during the three-second
rolling start. Gold markings signal tight bends. Brake before the chevrons
and use short steering inputs to stay on the road. The best time lasts
until you exit the game.

## Controls

Hold the two original Joy-Cons upright, rails inward. They act as one player.

| Action | Joy-Cons | Keyboard | Keypad |
| --- | --- | --- | --- |
| Start / confirm | A or Plus | Enter | Enter |
| Steer | Left stick | Left / right or A / D | 4 / 6 |
| Accelerate | A or ZR | Up or W | 8 |
| Brake | B or ZL | Down, S or Space | 2 |
| Pause / resume | Plus or Minus | P | 5 |
| Retry | X | R | + |
| Mute | Y | M | |
| Exit | B on title, pause or finish | 0 or Escape | 0 |

The right stick also controls throttle up and brake down. With just the
right half, its horizontal direction steers. Linux reports eight directions
and center on this board. Steering is smoothed in the simulation. Losing
a half or window focus pauses a manual run, including the countdown.
Reconnect, then resume explicitly. Keyboard and standard SDL gamepad input
remain available. Open **Joy-Con Test** separately for hardware diagnostics.

## Implementation

This Torque project carries its own source snapshot of the original
[Mojo Games](https://github.com/tommyjtl/mojo-games) Apex Coast experiment
under [its license](LICENSE). It builds independently of that checkout.
The UNO Q Linux processor runs the native game. The Arduino controller and
Torque service are separate processes.

The [Joy-Con skill](../../.agents/skills/uno-q-joycons/SKILL.md) supplies
[the copied SDL2 state helper](src/joycon_state.h). The [platform adapter](src/sdl.c)
selects Linux's evdev path, handles hotplug by instance ID, and latches button
edges between ticks. [Mojo](src/joycons.mojo) maps both halves on each 120 Hz
simulation step. [The loop](src/game.mojo) uses a deterministic driver only
when requested. The keyboard, gamepad and driver use the same race simulation.

## Build and install

From this directory on the development Mac, use the local Mojo 1.2.0
toolchain and Zig 0.17.1 in the sibling `mojo-exploration` lab, SDL2 headers
from `sdl2-config`, and the ARM64 link library from the Mojo Quake SDK.
Alternatively set `MOJO`, `ZIG` and `SDL2_LIB_DIR` to the tools and
directory containing the board's SDL2 library named `libSDL2.so`.

```sh
bash build.sh host
build/host/apex-coast --check
bash build.sh unoq
```

Transfer this project with `build/unoq/apex-coast`, the license, icon and
installer into the normal user's `~/torque/projects/apex-coast/`. Check the
binary checksum, then run these commands in that directory on the board.

```sh
build/unoq/apex-coast --check
python3 -B install_desktop.py
```

The installer uses the desktop user's GLib settings, validates both launchers,
and places the executable, icon and license in the user data directory under
`torque/apex-coast`. It supports repeat installation. To run directly in a
graphical terminal, use `build/unoq/apex-coast --gpu`. Add `--windowed` for
a smaller window, `--silent` for silent play or `--demo` for one automated lap.
The display-free `--check` covers controls, race state, replay and sound.
`--snapshot 2770 build/bridge.bmp` captures the bridge without a display
when using the default CPU renderer.
