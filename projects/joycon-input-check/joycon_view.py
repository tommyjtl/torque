#!/usr/bin/env python3
"""Touchscreen monitor for original Bluetooth Joy-Cons on the UNO Q."""

import fcntl
import math
import os
from pathlib import Path
import struct
import sys
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk


ROOT = Path(__file__).resolve().parent
SIDES = {0x2006: "Left", 0x2007: "Right"}
SHELL = {"Left": "#39cbe4", "Right": "#ff7164"}
INK = "#f4f6fb"
MUTED = "#adb5c3"
BACKGROUND = "#15181f"
EVENT = struct.Struct("@llHHi")

# The generic HID 0x3f report uses sideways controls. These labels and the
# hat rotation in Pad.direction show both halves upright, rails facing in.
# See https://github.com/norech/joycons-experiments for the evdev layout.
SIMPLE = {
    "Left": {0: "Left", 1: "Down", 2: "Up", 3: "Right", 4: "SL", 5: "SR",
             8: "Minus", 10: "Stick", 13: "Capture", 14: "L", 15: "ZL"},
    "Right": {0: "A", 1: "X", 2: "B", 3: "Y", 4: "SL", 5: "SR",
              9: "Plus", 11: "Stick", 12: "Home", 14: "R", 15: "ZR"},
}
# The optional hid-nintendo driver assigns Linux button codes directly.
NATIVE = {
    "Left": {310: "L", 312: "ZL", 314: "Minus", 317: "Stick", 309: "Capture",
             544: "Up", 545: "Down", 546: "Left", 547: "Right", 311: "SL", 313: "SR"},
    "Right": {305: "A", 304: "B", 307: "X", 308: "Y", 311: "R", 313: "ZR",
              315: "Plus", 318: "Stick", 316: "Home", 310: "SL", 312: "SR"},
}


class Pad:
    def __init__(self, side):
        self.side = side
        self.connected = False
        self.native = False
        self.axes = [0, 0]
        self.held = {}
        self.flash = {}
        self.reset()

    def reset(self):
        self.presses = 0
        self.last = None
        self.flash.clear()

    def disconnect(self):
        self.connected = False
        self.held.clear()
        self.flash.clear()
        self.axes = [0, 0]

    def button(self, code, value):
        if value == 2:
            return
        if not value:
            self.held.pop(code, None)
        elif code not in self.held:
            number = code if self.native else code - 304
            labels = NATIVE if self.native else SIMPLE
            label = labels[self.side].get(number, f"Button {number}")
            self.held[code] = label
            self.last = (number, label)
            self.presses += 1
            self.flash[label] = time.monotonic() + 0.15

    @property
    def direction(self):
        x, y = self.axes
        if self.native:
            return x, y
        return (-y, x) if self.side == "Left" else (y, -x)

    @property
    def direction_name(self):
        x, y = self.direction
        vertical = "up" if y < 0 else "down" if y > 0 else ""
        horizontal = "left" if x < 0 else "right" if x > 0 else ""
        return "-".join(filter(None, (vertical, horizontal))).capitalize() or "Centered"

    def highlight(self, label):
        return label in self.held.values() or self.flash.get(label, 0) > time.monotonic()


class Reader:
    """Watch only the two gamepad event nodes. Never grab the input devices."""

    def __init__(self, pad, file, node, redraw):
        self.pad = pad
        self.file = file
        self.redraw = redraw
        self.dropped = False
        pad.native = (node / "device/driver").resolve().name == "nintendo"
        self.axis_codes = (16, 17)
        if pad.native:
            self.axis_codes = (0, 1) if pad.side == "Left" else (3, 4)
        self.sync()
        pad.connected = True
        self.watch = GLib.io_add_watch(file, GLib.PRIORITY_DEFAULT,
                                       GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.read)

    def sync(self):
        # EVIOCGKEY and EVIOCGABS give the actual state on open and after SYN_DROPPED.
        keys = fcntl.ioctl(self.file, 0x80604518, bytes(96))
        labels = NATIVE[self.pad.side] if self.pad.native else SIMPLE[self.pad.side]
        self.pad.held = {}
        for number, label in labels.items():
            code = number if self.pad.native else 304 + number
            if keys[code // 8] & (1 << (code % 8)):
                self.pad.held[code] = label
        for code in self.axis_codes:
            current = struct.unpack("6i", fcntl.ioctl(self.file, 0x80184540 + code, bytes(24)))[0]
            self.axis(code, current)

    def axis(self, code, value):
        if self.pad.native:
            value = (value > 8000) - (value < -8000)
        self.pad.axes[self.axis_codes.index(code)] = value

    def read(self, file, flags):
        try:
            data = os.read(file.fileno(), EVENT.size * 64)
            if not data or flags & (GLib.IO_HUP | GLib.IO_ERR):
                self.close()
                return GLib.SOURCE_REMOVE
            for _, _, kind, code, value in EVENT.iter_unpack(data):
                if kind == 0 and code == 3:
                    self.dropped = True
                elif self.dropped:
                    if kind == code == 0:
                        self.sync()
                        self.dropped = False
                elif kind == 1:
                    self.pad.button(code, value)
                    if value == 1:
                        GLib.timeout_add(165, self.redraw)
                elif kind == 3 and code in self.axis_codes:
                    self.axis(code, value)
            self.redraw()
        except BlockingIOError:
            pass
        except OSError:
            self.close()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def close(self):
        self.file.close()
        self.pad.disconnect()
        self.redraw()


def rgb(color):
    return tuple(int(color[i:i+2], 16) / 255 for i in (1, 3, 5))


def paint(ctx, color):
    ctx.set_source_rgb(*rgb(color))


def box(ctx, x, y, w, h, radius, fill):
    ctx.new_sub_path()
    for cx, cy, angle in ((x+w-radius, y+radius, -90), (x+w-radius, y+h-radius, 0),
                          (x+radius, y+h-radius, 90), (x+radius, y+radius, 180)):
        ctx.arc(cx, cy, radius, math.radians(angle), math.radians(angle+90))
    ctx.close_path()
    paint(ctx, fill)
    ctx.fill()


def disk(ctx, x, y, radius, fill):
    ctx.arc(x, y, radius, 0, math.tau)
    paint(ctx, fill)
    ctx.fill()


def text(ctx, x, y, message, size, color=INK, bold=False, align="left", limit=None):
    ctx.select_font_face("Instrument Sans", cairo.FONT_SLANT_NORMAL,
                         cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)
    bounds = ctx.text_extents(message)
    if limit and bounds.width > limit:
        ctx.set_font_size(size * limit / bounds.width)
        bounds = ctx.text_extents(message)
    x -= bounds.width * {"left": 0, "center": .5, "right": 1}[align] + bounds.x_bearing
    ctx.move_to(x, y)
    paint(ctx, color)
    ctx.show_text(message)


def face_key(ctx, x, y, label, lit):
    disk(ctx, x, y+1, 17, "#10141a")
    disk(ctx, x, y-1, 15.5, "#ffffff" if lit else "#4b5059")
    disk(ctx, x, y, 14.5, "#ffffff" if lit else "#2a2e37")
    ink = "#131822" if lit else INK
    if len(label) == 1:
        text(ctx, x, y+6, label, 17, ink, True, "center")
    else:
        ctx.save()
        ctx.translate(x, y)
        ctx.rotate(math.pi / 2 * ("Up", "Right", "Down", "Left").index(label))
        ctx.move_to(0, -7)
        ctx.line_to(7, 5)
        ctx.line_to(-7, 5)
        paint(ctx, ink)
        ctx.fill()
        ctx.restore()


def draw_stick(ctx, x, y, pad):
    dx, dy = pad.direction
    pressed = pad.highlight("Stick")
    disk(ctx, x, y, 39, "#10151c")
    disk(ctx, x, y, 36, "#343943")
    disk(ctx, x, y, 34, "#181c23")
    if dx or dy:
        a = math.atan2(dy, dx)
        ctx.arc(x, y, 36, a-.47, a+.47)
        ctx.set_line_width(5)
        paint(ctx, INK)
        ctx.stroke()
        x += 10 * math.cos(a)
        y += 10 * math.sin(a)
    disk(ctx, x, y+2, 29, "#10151a")
    disk(ctx, x, y-1, 29, "#ffffff" if pressed else "#525862")
    disk(ctx, x, y, 28, "#ffffff" if pressed else "#303540")
    disk(ctx, x, y, 22, "#20242c")
    disk(ctx, x, y, 20, "#ffffff" if pressed else "#383e49")


def draw_pad(ctx, pad):
    """Draw one upright half in a 174 by 358 coordinate system."""
    left = pad.side == "Left"
    color = SHELL[pad.side] if pad.connected else "#575f6b"
    ctx.save()
    if not left:
        ctx.translate(174, 0)
        ctx.scale(-1, 1)
    box(ctx, 135, 66, 35, 256, 9, "#363c47")
    ctx.move_to(73, 37)
    ctx.line_to(138, 37)
    ctx.arc(138, 45, 8, -math.pi/2, 0)
    ctx.line_to(146, 347)
    ctx.arc(138, 347, 8, 0, math.pi/2)
    ctx.line_to(73, 355)
    ctx.arc(73, 286, 69, math.pi/2, math.pi)
    ctx.line_to(4, 106)
    ctx.arc(73, 106, 69, math.pi, math.pi*1.5)
    ctx.close_path()
    paint(ctx, color)
    ctx.fill()
    ctx.restore()

    shoulder = "L" if left else "R"
    for i, label in enumerate((shoulder, "Z"+shoulder)):
        x = 15+i*65 if left else 100-i*65
        lit = pad.highlight(label)
        box(ctx, x, 0, 59, 30, 10, "#ffffff" if lit else "#383e49")
        text(ctx, x+29.5, 21, label, 16, BACKGROUND if lit else INK, True, "center")
    rail = 158 if left else 16
    for label, y in zip(("SL", "SR") if left else ("SR", "SL"), (118, 267)):
        lit = pad.highlight(label)
        box(ctx, rail-9, y-23, 18, 46, 6, "#ffffff" if lit else "#555e6e")
        text(ctx, rail, y+4, label, 12, BACKGROUND if lit else INK, True, "center")
    for i in range(4):
        disk(ctx, rail, 177+10*i, 2.4, "#96f5ba" if i==0 and pad.connected else "#1c2027")

    aux = 117 if left else 57
    symbol = "Minus" if left else "Plus"
    fill = "#ffffff" if pad.highlight(symbol) else "#1d232d"
    box(ctx, aux-12, 58, 24, 7, 1.5, fill)
    if not left:
        box(ctx, aux-3.5, 49.5, 7, 24, 1.5, fill)
    center = 75 if left else 99
    draw_stick(ctx, center, 121 if left else 238, pad)
    y = 235 if left else 125
    faces = ("Up", "Right", "Down", "Left") if left else ("X", "A", "B", "Y")
    for label, (dx, dy) in zip(faces, ((0,-31), (31,0), (0,31), (-31,0))):
        face_key(ctx, center+dx, y+dy, label, pad.highlight(label))
    x, y = (106, 313) if left else (68, 313)
    if left:
        box(ctx, x-13, y-13, 26, 26, 4, INK if pad.highlight("Capture") else "#282e37")
        disk(ctx, x, y, 8, "#121720")
    else:
        disk(ctx, x, y, 16, "#eceef3" if pad.highlight("Home") else "#676d75")
        disk(ctx, x, y, 13, "#262d36")
        ctx.move_to(x-7, y)
        for dx, dy in ((0,-6), (7,0), (5,0), (5,6), (-5,6), (-5,0)):
            ctx.line_to(x+dx, y+dy)
        paint(ctx, INK)
        ctx.fill()


def readout(ctx, pad, x, y, width):
    accent = SHELL[pad.side] if pad.connected else MUTED
    text(ctx, x, y+17, pad.side, 20, accent, True)
    status = "Connected" if pad.connected else "Offline"
    text(ctx, x+width, y+16, status, 15, MUTED, align="right")
    if not pad.connected:
        text(ctx, x, y+62, "Waiting for input", 22, INK, True, limit=width)
        text(ctx, x, y+89, "Connect this Joy-Con", 16, MUTED, limit=width)
        text(ctx, x, y+110, "over Bluetooth.", 16, MUTED)
    else:
        held = list(pad.held.values())
        if held:
            title = " + ".join(held[:3])
            if len(held) > 3:
                title += f" + {len(held)-3}"
            detail = "Held" if len(held) == 1 else f"{len(held)} held"
        elif pad.last:
            title = pad.last[1]
            detail = "Released"
        else:
            title, detail = "Press a button", ""
        text(ctx, x, y+58, title, 28 if detail else 21, INK, True, limit=width)
        if detail and pad.last:
            number = f"Button {pad.last[0]}" if not pad.native else f"Code {pad.last[0]}"
            if held and (len(held) > 1 or pad.last[1] != held[0]):
                number = "Buttons"
            text(ctx, x, y+81, f"{number} · {detail}", 15, accent if held else MUTED, limit=width)
        text(ctx, x, y+114, "Stick", 17, MUTED)
        text(ctx, x+width, y+114, pad.direction_name, 17,
             accent if any(pad.axes) else INK, True, "right", width-48)
    text(ctx, x, y+142, "Presses", 17, MUTED)
    text(ctx, x+width, y+142, str(pad.presses), 17, INK, True, "right")


def draw_monitor(ctx, width, height, pads):
    paint(ctx, BACKGROUND)
    ctx.paint()
    portrait = width < height
    w, h = (480, 570) if portrait else (640, 414)
    scale = min(width/w, height/h)
    ctx.save()
    ctx.translate((width-w*scale)/2, (height-h*scale)/2)
    ctx.scale(scale, scale)
    for i, pad in enumerate(pads):
        ctx.save()
        if portrait:
            ctx.translate(33+240*i, 18)
        else:
            ctx.translate(20+426*i, 28)
        draw_pad(ctx, pad)
        ctx.restore()
        if portrait:
            readout(ctx, pad, 27+240*i, 402, 186)
        else:
            readout(ctx, pad, 222, 39+194*i, 196)
    if portrait:
        box(ctx, 239, 402, 1, 146, 0, "#353b46")
    else:
        box(ctx, 222, 207, 196, 1, 0, "#353b46")
    ctx.restore()


class Monitor(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Joy-Con Test")
        self.set_default_size(640, 480)
        self.set_icon_from_file(str(ROOT / "joycon.png"))
        self.pads = {side: Pad(side) for side in SIDES.values()}
        self.readers = {}
        css = Gtk.CssProvider()
        css.load_from_data(b"""
            window {background:#15181f; color:#f4f6fb; font-family:'Instrument Sans',sans-serif;}
            .header {border-bottom:1px solid #333944; padding:10px 16px 10px 22px;}
            .title {font-weight:700; font-size:24px;}
            button {background:#292e38; border:none; color:#f4f6fb; border-radius:10px;
                    box-shadow:none; text-shadow:none; min-height:44px; min-width:44px;
                    padding:0; font-weight:600; font-size:16px;}
            button.reset {padding:0 15px;}
            button:hover {background:#3b4351;}
            button:active {background:#505c70;}
            button:focus {outline:2px solid #a4def4; outline-offset:-3px;}
        """)
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(content)
        header = Gtk.Box(spacing=10)
        header.get_style_context().add_class("header")
        title = Gtk.Label(label="Joy-Con Test", xalign=0)
        title.get_style_context().add_class("title")
        header.pack_start(title, True, True, 0)
        reset = Gtk.Button(label="Reset")
        reset.get_style_context().add_class("reset")
        reset.connect("clicked", self.reset)
        header.pack_start(reset, False, False, 0)
        close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.LARGE_TOOLBAR)
        close.get_accessible().set_name("Close")
        close.connect("clicked", lambda *_: self.close())
        header.pack_start(close, False, False, 0)
        content.pack_start(header, False, False, 0)
        self.canvas = Gtk.DrawingArea()
        self.canvas.connect("draw", self.draw)
        content.pack_start(self.canvas, True, True, 0)
        self.connect("key-press-event", self.key)
        self.connect("destroy", self.shutdown)
        self.scan()
        self.search = GLib.timeout_add(750, self.scan)
        self.fullscreen()
        self.show_all()

    def scan(self):
        if all(pad.connected for pad in self.pads.values()):
            return True
        for path in Path("/sys/class/input").glob("event*"):
            node = path / "device"
            try:
                if (node / "id/vendor").read_text().strip() != "057e":
                    continue
                product = int((node / "id/product").read_text(), 16)
                if product not in SIDES or "IMU" in (node / "name").read_text():
                    continue
                pad = self.pads[SIDES[product]]
                if pad.connected:
                    continue
                file = open("/dev/input/" + path.name, "rb", buffering=0)
                try:
                    os.set_blocking(file.fileno(), False)
                    ids = struct.unpack("4H", fcntl.ioctl(file, 0x80084502, bytes(8)))
                    if ids[:3] != (5, 0x057e, product):
                        file.close()
                        continue
                    self.readers[pad.side] = Reader(pad, file, node, self.canvas.queue_draw)
                except OSError:
                    file.close()
                    raise
                self.canvas.queue_draw()
            except (OSError, ValueError):
                continue
        return True

    def draw(self, canvas, ctx):
        draw_monitor(ctx, canvas.get_allocated_width(), canvas.get_allocated_height(), self.pads.values())

    def reset(self, *_):
        for pad in self.pads.values():
            pad.reset()
        self.canvas.queue_draw()

    def key(self, window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def shutdown(self, *_):
        GLib.source_remove(self.search)
        for reader in self.readers.values():
            if not reader.file.closed:
                GLib.source_remove(reader.watch)
                reader.file.close()


def activate(app):
    window = app.get_active_window() or Monitor(app)
    window.present()


if __name__ == "__main__":
    GLib.set_prgname("joycon-test")
    app = Gtk.Application(application_id="cc.torque.JoyconTest", flags=Gio.ApplicationFlags.FLAGS_NONE)
    app.connect("activate", activate)
    sys.exit(app.run(sys.argv))
