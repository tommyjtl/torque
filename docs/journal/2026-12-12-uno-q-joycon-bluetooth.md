# Original Switch Joy-Cons on the Arduino UNO Q

**December 11–12, 2026 · America/Los_Angeles**

**Both original Switch Joy-Cons delivered physical input to the UNO Q at the
same time.** The successful sequence requested the Bluetooth HID profile
immediately after BlueZ completed pairing. Linux used `hid-generic` for both
halves on the onboard adapter. The sticks reported eight-way directions and
center. Analog tilt and reconnection after sleep or reboot remain unverified.

The goal was to validate controller input on the Linux processor before mapping
buttons and sticks to Mojo Quake. Hardware addresses in this record are replaced
with placeholders. The Nintendo vendor and product IDs are public device IDs.

## Test setup

| Component | Observed configuration |
| --- | --- |
| Board | Arduino UNO Q, ARM64, onboard Qualcomm WCN399x Bluetooth |
| Linux | Debian 13.1, kernel `7.0.0-g122c2c22d838` |
| Input software | BlueZ `5.82`, SDL2 `2.32.4`, evtest `1.35` |
| Left Joy-Con | Original Switch, Bluetooth HID, Nintendo `057e:2006` |
| Right Joy-Con | Original Switch, Bluetooth HID, Nintendo `057e:2007` |
| Kernel configuration | `HID_GENERIC`, `HIDRAW`, and `UHID` enabled. `HID_NINTENDO` disabled in both installed kernels, `6.16.7` and `7.0.0`. |

BlueZ reported modaliases `usb:v057Ep2006d0001` and `usb:v057Ep2007d0001` for
these Bluetooth devices. The `usb:` prefix is part of the reported device
identity. [Arduino UNO Q hardware guide](https://docs.arduino.cc/hardware/uno-q/)

## Working sequence and results

The [pairing helper](../../projects/joycon-input-check/pair_hid.py) runs on the
board using Python and Gio. It calls BlueZ's `Pair()` over the system bus. In
the success callback, it sends `ConnectProfile()` for HID
(`00001124-0000-1000-8000-00805f9b34fb`) before stopping discovery or setting
trust. The helper checks for a matching Linux input device and observes the
link for six seconds after the profile response. The temporary Nintendo module
was unloaded during this trial. [BlueZ device API](https://manpages.debian.org/trixie/bluez/org.bluez.Device.5.en.html)

| Measurement | Left | Right |
| --- | ---: | ---: |
| Time to queue the HID request inside the pairing callback | 4.684 ms | 1.618 ms |
| Time from the logged pairing success to the first observed Linux input device | 308 ms | 410 ms |
| Input node in this run | `event4` | `event5` |
| Distinct SDL button numbers pressed and released in the same 45-second test | 10, 14 | 2, 11, 14 |
| SDL directional hats moved | 1 | 1 |
| Continuous axes observed moving | 0 | 0 |

The first timing measures local dispatch. The second includes the Bluetooth
handshake and up to one 50 ms polling interval. Neither measures button latency.
The left controller stayed connected throughout right-controller pairing.
Both devices reported paired, bonded, trusted, and connected. A second
18-second sample captured directional movement and return to center on both
halves, with no fresh button cycles during that shorter window. On the left,
`evtest` independently recorded `EV_KEY` press/release events and
`ABS_HAT0X`/`ABS_HAT0Y` values of −1, 0 and 1.

The result establishes a working sequence on this board. These trials do not
isolate timing from the other differences between attempts, including the
driver in use and discovery mode.

## Earlier experiments

| Test | Observed result |
| --- | --- |
| Left Joy-Con on the stock UNO Q | Discovery found the controller. Pairing and bonding succeeded. BlueZ briefly reported `Connected: yes`, then dropped to `Connected: no`, including after marking the bond trusted. |
| Reconnect after moving closer | The initial scans showed roughly −76 dBm. A close retry reached roughly −30 to −35 dBm and still dropped. The user also reported holding the controller about 20 cm from the board during a later attempt. |
| Reboot and fresh pairing | The board came back over SSH. A fresh bond again succeeded and the input connection dropped. Stopping discovery before reconnecting did not resolve it. |
| Fresh pairing with the Switch fully off | The left controller again bonded successfully and disconnected. SDL2 found no controller and recorded no physical input. |
| Right Joy-Con on the same UNO Q | The separate right-controller bond also succeeded, then the connection dropped. The reconnect logged `Connection refused (111)`. SDL2 found no controller. |
| Mac comparison | macOS Bluetooth showed both halves connected. The browser exposed a standard `Joy-Con L/R` gamepad and showed left-stick movement. The screenshot did not establish a right-stick or button test. |
| Left Joy-Con with the Nintendo driver loaded | A fresh pairing succeeded and dropped. The driver registered under `/sys/bus/hid/drivers/nintendo`, but no left Joy-Con bound to it. The Linux-only tester found no gamepad. A reconnect with discovery off reproduced the drop. |

## Earlier Bluetooth failure

The left Joy-Con's reconnect produced `org.bluez.Error.Failed
br-connection-create-socket`. BlueZ logged `Invalid exchange (52)` in
`profiles/input/device.c:control_connect_cb()`. During the user-run filtered
`btmon` trace, the reconnect produced:

```text
Status: PIN or Key Missing (0x06)
Status: Authentication Failed (0x05)
Reason: Connection terminated due to authentication failure (0x04)
```

A saved bond and a brief connected status established that discovery and pairing
completed. The trace placed the failed reconnect in Bluetooth authentication,
before the Linux HID driver received a device. The tests did not identify which
side lost or rejected the saved key. The low-level result came from the filtered
trace taken before loading the experimental module. The later test with the
module reproduced the brief connection and socket error, with no driver binding.
[Bluetooth controller error codes](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core-60/out/en/architecture%2C-change-history%2C-and-conventions/controller-error-codes.html) · [BlueZ trace guide](https://github.com/bluez/bluez/blob/master/doc/btmon.rst)

## Input tester and driver build

The [input tester](../../projects/joycon-input-check/joycon_check.py) runs on the
UNO Q through SDL2. A virtual SDL controller on the board produced a button
press, release, axis movement, and D-pad direction. This verified the tester's
event reporting before the successful physical test.
[SDL2 Joy-Con HID support](https://wiki.libsdl.org/SDL2/SDL_HINT_JOYSTICK_HIDAPI_JOY_CONS)

The driver build used unmodified `hid-nintendo.c` and `hid-ids.h` from Arduino
kernel commit `122c2c22d838ca826e7f4e7360df96fb4e8f7ad2` and headers
`7.0.0-g122c2c22d838-1`. Matching headers, GCC 14.2.0, GNU binutils 2.44 and
make were prepared in a scratch directory from extracted Debian and Arduino
packages. The module built as AArch64 and its `vermagic` matched the running
kernel. Bluetooth aliases covered both Joy-Con product IDs. The verified
153,000-byte file had SHA-256
`95f211e4f81f94f21c73b3dd2e459fef573782de821a9b7c2f2e8bd38bf11049`.
[Pinned Arduino source](https://github.com/arduino/linux-qcom/commit/122c2c22d838ca826e7f4e7360df96fb4e8f7ad2) · [Linux external module build guide](https://docs.kernel.org/kbuild/modules.html)

The built file was staged under
`~/.local/share/torque/joycon-input-check/modules/7.0.0-g122c2c22d838/hid-nintendo.ko`
on the UNO Q. The user loaded it temporarily with `insmod`. That trial ended
with the module loaded, both bonds saved, and both Joy-Cons disconnected.

## Repeat the input check

For a connected pair, skip directly to the tester below. For a new pairing,
disconnect that Joy-Con from other hosts. Find its address with
`bluetoothctl devices` on the board or use `scan on`, hold **SYNC** until the
LEDs sweep, then enter `scan off` and `quit`. Replace the address placeholder
in the following command and run it from the Mac, once per half. The
`--fresh` option clears the selected controller's saved bond before scanning.
Omit it for a new controller with no saved bond.
[Nintendo pairing instructions](https://en-americas-support.nintendo.com/app/answers/detail/a_id/22416/~/how-to-pair-joy-con-controllers) · [BlueZ commands](https://manpages.debian.org/trixie/bluez/bluetoothctl.1.en.html)

```bash
ssh arduino@tommy-uno-q.local \
  'python3 -u ~/.local/share/torque/joycon-input-check/pair_hid.py --fresh --wait 150 <JOYCON_ADDRESS>'
```

When the helper starts scanning, hold the selected controller's **SYNC**
button until the LEDs sweep and release it. Look for `ConnectProfile succeeded`,
`Linux input device appeared`, and `connected=True`. The helper's
`driver seen` field refers specifically to `hid_nintendo`. It reads `False`
when `hid-generic` is handling the input.

Run the tester from the Mac and tap and release a button and circle the
stick on each half during the same window.

```bash
ssh arduino@tommy-uno-q.local \
  'python3 ~/.local/share/torque/joycon-input-check/joycon_check.py --evdev-only --seconds 45'
```

This mode disables SDL2's direct HID backend for a Linux input check. The
tester reports a pass when it records both a physical button press and release
and directional movement. Pairing success alone is an intermediate result.

## Desktop visualizer

Open **Joy-Con Test** on the UNO Q desktop or in the applications menu. The
[Python monitor](../../projects/joycon-input-check/joycon_view.py) follows each
half separately and shows held buttons, the last release, press counts, and
stick direction. Hold the controllers upright with the rails facing in.
**Reset** clears the readouts. Tap **×** or press **Esc** to close.

The monitor read physical events from both controllers at 640 × 480. The
upright button mapping was also checked with replayed events. Individual
physical labels still need a complete hands-on check. The
[desktop installer](../../projects/joycon-input-check/install_desktop.py)
runs as the normal desktop user with the monitor source beside it.

For new native games, the [Joy-Con skill](../../.agents/skills/uno-q-joycons/SKILL.md)
includes an [SDL2-to-Mojo integration example](../../.agents/skills/uno-q-joycons/references/mojo-input.md).
Mojo Quake control mapping remains a separate integration step.
