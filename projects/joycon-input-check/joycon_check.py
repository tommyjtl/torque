#!/usr/bin/env python3
"""Check original Switch controller input on the UNO Q's Linux side using SDL2."""

import argparse
import ctypes as c
import sys
import time


SDL_INIT_JOYSTICK = 0x00000200
SWITCH_PRODUCTS = {0x2006, 0x2007, 0x2009}
HAT_NAMES = {
    0: "center", 1: "up", 2: "right", 3: "up-right", 4: "down",
    6: "down-right", 8: "left", 9: "up-left", 12: "down-left",
}


def load_sdl():
    sdl = c.CDLL("libSDL2-2.0.so.0")
    signatures = (
        ("SDL_SetHint", c.c_int, c.c_char_p, c.c_char_p),
        ("SDL_Init", c.c_int, c.c_uint32),
        ("SDL_Quit", None),
        ("SDL_GetError", c.c_char_p),
        ("SDL_NumJoysticks", c.c_int),
        ("SDL_JoystickNameForIndex", c.c_char_p, c.c_int),
        ("SDL_JoystickPathForIndex", c.c_char_p, c.c_int),
        ("SDL_JoystickGetDeviceVendor", c.c_uint16, c.c_int),
        ("SDL_JoystickGetDeviceProduct", c.c_uint16, c.c_int),
        ("SDL_JoystickEventState", c.c_int, c.c_int),
        ("SDL_JoystickUpdate", None),
        ("SDL_JoystickOpen", c.c_void_p, c.c_int),
        ("SDL_JoystickClose", None, c.c_void_p),
        ("SDL_JoystickGetAttached", c.c_int, c.c_void_p),
        ("SDL_JoystickNumButtons", c.c_int, c.c_void_p),
        ("SDL_JoystickNumAxes", c.c_int, c.c_void_p),
        ("SDL_JoystickNumHats", c.c_int, c.c_void_p),
        ("SDL_JoystickGetButton", c.c_uint8, c.c_void_p, c.c_int),
        ("SDL_JoystickGetAxis", c.c_int16, c.c_void_p, c.c_int),
        ("SDL_JoystickGetHat", c.c_uint8, c.c_void_p, c.c_int),
    )
    for name, result, *args in signatures:
        function = getattr(sdl, name)
        function.restype = result
        function.argtypes = args
    return sdl


def controller_indexes(sdl):
    for index in range(sdl.SDL_NumJoysticks()):
        name = (sdl.SDL_JoystickNameForIndex(index) or b"").decode(errors="replace")
        vendor = sdl.SDL_JoystickGetDeviceVendor(index)
        product = sdl.SDL_JoystickGetDeviceProduct(index)
        if vendor == 0x057E and product in SWITCH_PRODUCTS:
            path = (sdl.SDL_JoystickPathForIndex(index) or b"").decode(errors="replace")
            yield index, f"{name} [{vendor:04x}:{product:04x}] {path}".rstrip()


class InputCheck:
    def __init__(self, sdl, handle, name):
        self.sdl = sdl
        self.handle = handle
        self.name = name
        self.buttons = self.read(sdl.SDL_JoystickGetButton, sdl.SDL_JoystickNumButtons(handle))
        self.axes = self.read(sdl.SDL_JoystickGetAxis, sdl.SDL_JoystickNumAxes(handle))
        self.hats = self.read(sdl.SDL_JoystickGetHat, sdl.SDL_JoystickNumHats(handle))
        self.pressed = set()
        self.released = set()
        self.moved = set()
        self.hat_moved = set()

    def read(self, getter, count):
        return [getter(self.handle, index) for index in range(count)]

    def poll(self):
        sdl = self.sdl
        for index, value in enumerate(self.read(sdl.SDL_JoystickGetButton, len(self.buttons))):
            if value != self.buttons[index]:
                print(f"{self.name} · button {index} {'down' if value else 'up'}", flush=True)
                (self.pressed if value else self.released).add(index)
                self.buttons[index] = value
        for index, value in enumerate(self.read(sdl.SDL_JoystickGetAxis, len(self.axes))):
            if abs(value - self.axes[index]) >= 4096:
                print(f"{self.name} · axis {index} {value:+d}", flush=True)
                self.axes[index] = value
                self.moved.add(index)
        for index, value in enumerate(self.read(sdl.SDL_JoystickGetHat, len(self.hats))):
            if value != self.hats[index]:
                print(f"{self.name} · D-pad {index} {HAT_NAMES.get(value, value)}", flush=True)
                self.hats[index] = value
                self.hat_moved.add(index)

    def summary(self):
        pairs = len(self.pressed & self.released)
        direction_controls = len(self.moved) + len(self.hat_moved)
        print(
            f"{self.name} · {pairs} buttons pressed and released, "
            f"{len(self.moved)} axes moved, {len(self.hat_moved)} D-pads moved"
        )
        return pairs > 0 and direction_controls > 0


def run(sdl, args):
    sdl.SDL_SetHint(b"SDL_JOYSTICK_HIDAPI", b"0" if args.evdev_only else b"1")
    sdl.SDL_SetHint(b"SDL_JOYSTICK_HIDAPI_JOY_CONS", b"1")
    sdl.SDL_SetHint(b"SDL_JOYSTICK_HIDAPI_SWITCH_COMBINE_JOY_CONS", b"0")
    if sdl.SDL_Init(SDL_INIT_JOYSTICK) != 0:
        raise RuntimeError(sdl.SDL_GetError().decode(errors="replace"))
    opened = []
    try:
        sdl.SDL_JoystickEventState(0)
        deadline = time.monotonic() + args.wait
        while True:
            sdl.SDL_JoystickUpdate()
            devices = list(controller_indexes(sdl))
            if devices or time.monotonic() >= deadline:
                break
            time.sleep(0.2)
        if not devices:
            print("SDL2 found no original Joy-Con or Switch Pro Controller.")
            return 1
        for index, name in devices:
            print(name, flush=True)
            if not args.list:
                handle = sdl.SDL_JoystickOpen(index)
                if not handle:
                    print(sdl.SDL_GetError().decode(errors="replace"), file=sys.stderr)
                    continue
                opened.append((handle, name))
        if args.list:
            return 0
        if not opened:
            return 1
        sdl.SDL_JoystickUpdate()
        checks = [InputCheck(sdl, handle, name.split(" [", 1)[0]) for handle, name in opened]
        print(f"For {args.seconds:g} seconds, tap a button and move the stick or D-pad.", flush=True)
        deadline = time.monotonic() + args.seconds
        try:
            while time.monotonic() < deadline:
                sdl.SDL_JoystickUpdate()
                attached = [check for check in checks if sdl.SDL_JoystickGetAttached(check.handle)]
                if not attached:
                    print("The controller disconnected.", flush=True)
                    break
                for check in attached:
                    check.poll()
                time.sleep(0.01)
        except KeyboardInterrupt:
            pass
        complete = [check.summary() for check in checks]
        return 0 if all(complete) and len(opened) == len(devices) else 1
    finally:
        for handle, _ in opened:
            sdl.SDL_JoystickClose(handle)
        sdl.SDL_Quit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="List matching SDL2 controllers and exit")
    parser.add_argument("--wait", type=int, default=0, help="Seconds to wait for a controller")
    parser.add_argument("--seconds", type=int, default=30, help="Seconds to monitor input")
    parser.add_argument("--evdev-only", action="store_true", help="Disable SDL2's direct HID backend")
    args = parser.parse_args()
    if args.wait < 0 or args.seconds < 1:
        parser.error("--wait must be nonnegative and --seconds must be positive")
    try:
        return run(load_sdl(), args)
    except (OSError, RuntimeError) as exc:
        print(f"SDL2 input check: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
