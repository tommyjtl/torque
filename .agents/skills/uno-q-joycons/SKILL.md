---
name: uno-q-joycons
description: Use for new manual Mojo games on Arduino UNO Q, or when adding, testing or diagnosing original Switch Joy-Con input on its Linux desktop. Covers BlueZ pairing, SDL2 controls and the Mojo game loop.
---

# Joy-Con controls for UNO Q games

For a new manual Mojo screen game, check for the two original Joy-Cons on
the **UNO Q Linux side**. When present, offer them as one player's controls.
Respect explicit input choices, including autoplay. Preserve existing keyboard,
touch and keypad controls. `input_capabilities` and `torque.input.Keypad` cover
the Keychron keypad. Check Joy-Cons separately.

## Check the board

On the validation UNO Q, open **Joy-Con Test** from the desktop, or run the
following as the normal desktop user when authorized. The first command lists
SDL2 devices. The second checks for physical input from every detected half.

```sh
cd "$HOME/.local/share/torque/joycon-input-check"
python3 joycon_check.py --evdev-only --list
python3 joycon_check.py --evdev-only --seconds 45
```

Tap and release a button and circle the stick on each half in the same window.
The desktop display and terminal tester are diagnostics. The game reads controls
directly. On another board, check that the tools exist first. Their sources in
the Torque checkout are under `projects/joycon-input-check/`.

## Integrate a Mojo game

Use a local SDL2 joystick event loop in the C platform layer. Pass both halves'
directions and button masks to Mojo once per simulation tick. This path runs
on the board independently of the Mac, model calls and MCU firmware.

Copy [joycon_state.h](assets/joycon_state.h) into the new project's platform
sources. It handles the tested `hid-generic` layout. See
[the mapping and Mojo example](references/mojo-input.md) for initialization,
button numbers, event handling, focus loss, hotplug and cleanup. The existing
Mojo game platform files illustrate the C boundary. Adding this skill does not
enable controllers in existing games.

Start with left stick for movement, right stick for camera direction or a
second game-specific action, A for primary/confirm, B for back and Plus for
pause. Adapt to the game. Give controller-only players a visible way to quit
from pause. Preserve `0` / keypad `KP0` for exit, show `0 exit` in the legend,
and keep Escape and window close working.

## If pairing drops

Pairing is a separate setup action. A game should never remove a bond, take an
exclusive device grab or change Bluetooth services. If the user requests pairing,
check the existing connection first. For a new or broken bond, disconnect the
chosen half from other hosts, get its own address from BlueZ discovery, then
stop discovery. In the helper directory on the board run:

```sh
python3 -u pair_hid.py --wait 150 "$JOYCON_ADDRESS"
```

Set `JOYCON_ADDRESS` to the selected half's address locally. For an existing
failed bond use `--fresh` only when replacing that pairing is authorized. It
removes the entry **before** scanning. Hold the rail SYNC button until the
LEDs sweep as the helper starts scanning. Repeat separately for the other half.

The successful sequence was BlueZ `Pair()` immediately followed in its success
callback by `ConnectProfile("00001124-0000-1000-8000-00805f9b34fb")` before
stopping discovery or setting trust. Check for a sustained connection, a
Linux input node and physical events. A saved bond alone was insufficient.
Both halves worked simultaneously on onboard Bluetooth with `hid-generic`;
`driver seen=False` in the helper refers to the optional `hid_nintendo` module.
Automatic reconnection after sleep or reboot remains unverified.
