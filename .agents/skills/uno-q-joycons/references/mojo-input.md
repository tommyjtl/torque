# SDL2 to Mojo on the UNO Q

The verified hardware path is two original Switch controllers over Bluetooth
to BlueZ, then Linux `hid-generic` and evdev. SDL2 sees two separate joystick
devices. A game can combine them in memory. Each supplies one directional hat,
16 button slots and four advertised axes that stayed centered in the hardware
trial. Use eight directions and center. Camera speed must come from the game
clock until an analog path has been verified.

## Upright mapping

Hold both halves vertically with the rails facing inward. Select by Nintendo
vendor `057e` and product `2006` (left) or `2007` (right). Linux event numbers
and SDL device indexes can change. After opening, route by SDL instance ID.
The numbers below are zero-based SDL2 joystick button indexes for the generic
layout. Use bit `1u << index` in each half's separate mask.

| Input | Left | Right |
| --- | --- | --- |
| Face buttons | 0 Left, 1 Down, 2 Up, 3 Right | 0 A, 1 X, 2 B, 3 Y |
| Rail | 4 SL, 5 SR | 4 SL, 5 SR |
| Menu | 8 Minus | 9 Plus |
| Stick click | 10 | 11 |
| System | 13 Capture | 12 Home |
| Shoulder | 14 L, 15 ZL | 14 R, 15 ZR |
| Hat 0, raw right/down positive | `(-raw_y, raw_x)` | `(raw_y, -raw_x)` |

The helper already rotates hat 0 into screen coordinates. Apply a vertical
sign change once if the game's world uses positive Y up. Normalize diagonals
if movement speed should be constant. Check physical labels with **Joy-Con
Test** before finalizing a legend. The original test saw button IDs 10 and
14 on the left and 2, 11 and 14 on the right. The full table follows the
upright mapping in the visualizer. Other drivers or a combined gamepad can
use different layouts. [Generic Joy-Con layout](https://github.com/norech/joycons-experiments)

## Native platform loop

The header uses the SDL2 C API. In a game that loads SDL2 dynamically, resolve
the additional joystick functions through its existing loader. For an example
of the platform boundary, see `projects/mojo-doom-switchyard/src/platform.c`
and `src/engine.mojo` in the Torque checkout.

1. Before SDL initialization set `SDL_SetHint(SDL_HINT_JOYSTICK_HIDAPI, "0")`
   for the tested Linux backend. Enable `SDL_INIT_JOYSTICK` alongside the game's
   other flags and check the result. Keep joystick events enabled. Create
   `JoyCons pads = {0};` once and call `joycon_add(&pads, i)` for each index
   from zero through `SDL_NumJoysticks() - 1`. The helper also handles devices
   added later. Check each half's `handle` for availability.
2. In the existing `SDL_PollEvent` loop pass each event to
   `joycon_event(&pads, &event, focused)`. Track focus using window events.
   A return value of 1 clears both halves. Pause manual play when a required
   half goes away or focus is lost. Clear other input sources as well.
   Continue handling window close, exit keys and any existing controls.
3. At each simulation step sample the latest directions and held buttons.
   Deliver latched press edges once, including quick taps that ended between
   ticks. Consume them after the step or menu that handled them. A render
   frame with no simulation step must retain pending edges. Clear pending
   state on transitions so the same press cannot start and confirm a menu.
4. Call `joycon_close(&pads.left)` and `joycon_close(&pads.right)` before
   `SDL_Quit()`. Show missing-controller status if manual play needs an
   unavailable half. Preserve an explicitly chosen keyboard or autoplay mode.

This example passes a snapshot through the C ABI. The example Mojo function
returns flags so the bridge can be tested without a window. Replace the body
with the game's own input handling.

```c
#include "joycon_state.h"

extern int32_t game_input(int32_t lx, int32_t ly, int32_t rx, int32_t ry,
                          uint32_t left_held, uint32_t right_held,
                          uint32_t left_pressed, uint32_t right_pressed);

int32_t sample_input(JoyCons *pads) {
    int32_t actions = game_input(pads->left.x, pads->left.y, pads->right.x, pads->right.y,
                                 pads->left.held, pads->right.held,
                                 pads->left.pressed, pads->right.pressed);
    pads->left.pressed = pads->right.pressed = 0;
    return actions;
}
```

```mojo
@export("game_input")
def game_input(
    lx: Int32, ly: Int32, rx: Int32, ry: Int32,
    left_held: UInt32, right_held: UInt32,
    left_pressed: UInt32, right_pressed: UInt32,
) abi("C") -> Int32:
    var actions = Int32(0)
    if lx != 0 or ly != 0:
        actions |= 1  # Move
    if rx != 0 or ry != 0:
        actions |= 2  # Look
    if right_pressed & 1:
        actions |= 4  # A, once per press
    if right_pressed & (1 << 9):
        actions |= 8  # Plus, once per press
    if left_held & (1 << 14):
        actions |= 16  # L, continuous
    return actions
```

Verify neutral, simultaneous halves, quick taps, diagonal movement, release,
focus loss and removal with scripted events. For authorized hardware play,
check that a physical input changes simulation state and the displayed frame.
Report those separately from compilation and synthetic tests. Torque's
`run_program` accepts Python entry points. Use the project's approved native
build and launch path for compiled Mojo executables.
