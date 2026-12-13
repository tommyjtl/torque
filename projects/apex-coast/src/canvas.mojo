"""Flat polygons shared by the software rasterizer and SDL geometry backend."""

from std.math import ceil
from std.memory import MutPointer
from std.origin import MutUntrackedOrigin

comptime WIDTH = 640
comptime HEIGHT = 480
comptime Pixels = MutPointer[UInt32, MutUntrackedOrigin]


@fieldwise_init
struct Point(ImplicitlyCopyable):
    var x: Float32
    var y: Float32


def mix(a: UInt32, b: UInt32, fraction: Float32) -> UInt32:
    var result: UInt32 = 0
    comptime for shift in range(0, 24, 8):
        var first = Float32((a >> UInt32(shift)) & 255)
        var last = Float32((b >> UInt32(shift)) & 255)
        result |= UInt32(first + (last - first) * fraction) << UInt32(shift)
    return result


struct Canvas:
    # SDL owns the aligned storage for the lifetime of the game loop.
    var buffer: Pixels
    var capacity: Int
    var count: Int
    var gpu: Bool
    var overflow: Bool

    def __init__(out self, buffer: Pixels, words: Int, gpu: Bool):
        self.buffer = buffer
        self.capacity = words
        self.gpu = gpu
        self.count = 0
        self.overflow = False

    def vertex(mut self, p: Point, rgba: UInt32):
        var xy = self.buffer.unsafe_bitcast[Float32]()
        xy[unsafe_offset=self.count] = p.x
        xy[unsafe_offset=self.count + 1] = p.y
        self.buffer[unsafe_offset=self.count + 2] = rgba
        self.count += 3

    def span(self, y: Int, left: Int, right: Int, color: UInt32):
        var start = y * WIDTH + max(0, left)
        var stop = y * WIDTH + min(WIDTH, right)
        for pixel in range(start, stop):
            self.buffer[unsafe_offset=pixel] = color

    def triangle(
        mut self, var a: Point, var b: Point, var c: Point, color: UInt32
    ):
        if max(a.x, max(b.x, c.x)) <= 0 or min(a.x, min(b.x, c.x)) >= WIDTH:
            return
        if max(a.y, max(b.y, c.y)) <= 0 or min(a.y, min(b.y, c.y)) >= HEIGHT:
            return
        if self.gpu:
            if self.count + 9 > self.capacity:
                self.overflow = True
                return
            var rgba = (
                0xFF000000
                | ((color & 255) << 16)
                | (color & 0xFF00)
                | (color >> 16)
            )
            self.vertex(a, rgba)
            self.vertex(b, rgba)
            self.vertex(c, rgba)
            return

        if a.y > b.y:
            a, b = b, a
        if b.y > c.y:
            b, c = c, b
        if a.y > b.y:
            a, b = b, a
        # Pixel centers on half-open edges avoid cracks between adjacent faces.
        var top = max(0, Int(ceil(a.y - 0.5)))
        var bottom = min(HEIGHT, Int(ceil(c.y - 0.5)))
        if top >= bottom:
            return
        var slope = (c.x - a.x) / (c.y - a.y)
        comptime for part in range(2):
            var start = a if part == 0 else b
            var end = b if part == 0 else c
            var first = max(top, Int(ceil(start.y - 0.5)))
            var last = min(bottom, Int(ceil(end.y - 0.5)))
            if first < last:
                var short_slope = (end.x - start.x) / (end.y - start.y)
                for y in range(first, last):
                    var center = Float32(y) + 0.5
                    var x0 = a.x + slope * (center - a.y)
                    var x1 = start.x + short_slope * (center - start.y)
                    self.span(
                        y,
                        Int(ceil(min(x0, x1) - 0.5)),
                        Int(ceil(max(x0, x1) - 0.5)),
                        color,
                    )

    def quad(mut self, a: Point, b: Point, c: Point, d: Point, color: UInt32):
        self.triangle(a, b, c, color)
        self.triangle(c, d, a, color)

    def rect(mut self, x: Int, y: Int, w: Int, h: Int, color: UInt32):
        if w <= 0 or h <= 0:
            return
        if self.gpu:
            var left = Float32(x)
            var right = Float32(x + w)
            var top = Float32(y)
            var bottom = Float32(y + h)
            self.quad(
                Point(left, top),
                Point(right, top),
                Point(right, bottom),
                Point(left, bottom),
                color,
            )
            return
        for line in range(max(0, y), min(HEIGHT, y + h)):
            self.span(line, x, x + w, color)

    def panel(
        mut self, x: Int, y: Int, w: Int, h: Int, slant: Int, color: UInt32
    ):
        self.quad(
            Point(Float32(x + slant), Float32(y)),
            Point(Float32(x + w + slant), Float32(y)),
            Point(Float32(x + w), Float32(y + h)),
            Point(Float32(x), Float32(y + h)),
            color,
        )
