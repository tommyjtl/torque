"""Coastal skyline and trackside objects in local coordinates."""

from std.math import sin, cos
from canvas import Canvas, Point, mix, WIDTH, HEIGHT
from typeface import INK, WHITE, GOLD, RED


@fieldwise_init
struct Model(ImplicitlyCopyable):
    var x: Float32
    var y: Float32
    var scale: Float32
    var skew: Float32

    def p(self, x: Float32, y: Float32) -> Point:
        return Point(
            self.x + (x + self.skew * y) * self.scale, self.y + y * self.scale
        )

    def box(
        self,
        mut screen: Canvas,
        x: Float32,
        y: Float32,
        w: Float32,
        h: Float32,
        color: UInt32,
    ):
        screen.quad(
            self.p(x, y),
            self.p(x + w, y),
            self.p(x + w, y + h),
            self.p(x, y + h),
            color,
        )


def cloud(mut screen: Canvas, c: Model):
    screen.quad(c.p(-85, 0), c.p(-42, -12), c.p(50, -8), c.p(103, 0), 0xC8E8FF)
    screen.quad(
        c.p(-69, -4), c.p(-46, -17), c.p(29, -18), c.p(82, -4), 0xF3F9FF
    )
    screen.quad(c.p(-36, -10), c.p(-17, -36), c.p(9, -38), c.p(42, -9), WHITE)
    screen.triangle(c.p(-6, -7), c.p(9, -38), c.p(35, -12), 0xD5EFFF)
    c.box(screen, 87, -9, 28, 3, WHITE)


def horizon(mut screen: Canvas, heading: Float32, level: Int, tick: Int):
    for i in range(0, level, 4):
        screen.rect(
            0, i, WIDTH, 4, mix(0x1061DA, 0x82EDFF, Float32(i) / Float32(level))
        )
    var base = Float32(level)
    for i in range(16):
        var x = (i * 233 + 3800 - Int(heading * 588)) % 3728 - 140
        if x > 790:
            continue
        cloud(
            screen,
            Model(
                Float32(x),
                base - Float32(63 + (i * 39) % 70),
                0.55 + Float32(i % 4) * 0.25,
                0,
            ),
        )
    for i in range(36):
        var x = (i * 121 + 4600 - Int(heading * 683)) % 4356 - 150
        if x > 810:
            continue
        var height = 18 + Float32((i * 113) % 57)
        var peak = Point(Float32(x + 6), base - height)
        var left = Point(Float32(x - 132), base)
        var right = Point(Float32(x + 110), base)
        var middle = Point(Float32(x + 33), base)
        screen.triangle(left, peak, right, 0x699FD1)
        screen.triangle(middle, peak, right, 0x477CC0)
        screen.triangle(
            left, Point(Float32(x - 35), base - height * 0.76), middle, 0x548AC5
        )
        screen.triangle(
            middle,
            Point(Float32(x + 57), base - height * 0.62),
            right,
            0x357CB0,
        )
    screen.rect(0, level, WIDTH, HEIGHT - level, 0x0A96DA)
    screen.rect(0, level + 9, WIDTH, 14, 0x00B6E0)
    screen.rect(0, level + 23, WIDTH, 40, 0x0BCEE1)
    screen.rect(0, level + 63, WIDTH, 140, 0x35E5DB)
    for i in range(105):
        var x = (i * 179 + tick // 6 + 4800 - Int(heading * 700)) % 698 - 40
        screen.rect(x, level + (i * 67) % 61, i % 19 + 3, 1 + i % 2, 0x8DEFFD)
    for i in range(9):
        var x = (i * 475 + 4750 - Int(heading * 680)) % 4275 - 62
        if x > 690:
            continue
        var boat = Model(
            Float32(x),
            base + Float32(14 + (i * 13) % 34),
            0.5 + Float32(i % 3) * 0.17,
            0,
        )
        screen.triangle(boat.p(-20, -5), boat.p(-2, -45), boat.p(-2, -5), WHITE)
        screen.triangle(boat.p(1, -5), boat.p(1, -36), boat.p(14, -5), GOLD)
        boat.box(screen, -18, -3, 33, 3, INK)


def palm(mut screen: Canvas, tree: Model, direction: Float32):
    var t = Model(tree.x, tree.y, tree.scale, direction * 0.12)
    screen.quad(
        t.p(-0.26, 0), t.p(-0.1, -6.3), t.p(0.14, -6.3), t.p(0.29, 0), 0x843E37
    )
    screen.triangle(t.p(-0.26, 0), t.p(0.09, -6.3), t.p(-0.09, 0), 0xF1A149)
    var root = t.p(0, -6)
    for i in range(8):
        var side: Float32 = Float32(i % 2 * 2 - 1)
        var n = Float32(i // 2)
        var x = side * (0.65 + n * 0.69)
        var y = -8.3 + n * 0.89 + side * 0.3
        var mid = t.p(x, y)
        var edge = t.p(x * 0.76, y + 0.59)
        var tip = t.p(1.47 * x, y + 0.25 + n * 0.46)
        screen.triangle(root, mid, edge, 0x00644C)
        screen.triangle(edge, mid, tip, 0x00894F)
        screen.triangle(
            root,
            t.p(x * 0.76, y - 0.19),
            mid,
            UInt32(0x7ACF26 if i < 4 else 0x20A93C),
        )


def beacon(mut screen: Canvas, t: Model):
    for i in range(5):
        var half = 2.6 - Float32(i) * 0.22
        var y = Float32(-4 * i)
        screen.quad(
            t.p(-half, y),
            t.p(-half + 0.22, y - 4),
            t.p(half - 0.22, y - 4),
            t.p(half, y),
            WHITE if i % 2 == 0 else RED,
        )
        screen.quad(
            t.p(0.5, y),
            t.p(0.5, y - 4),
            t.p(half - 0.22, y - 4),
            t.p(half, y),
            UInt32(0xA3B5CF if i % 2 == 0 else 0xA02A43),
        )
    t.box(screen, -2.3, -20, 4.6, 0.7, INK)
    t.box(screen, -1.3, -22.6, 2.6, 2.6, GOLD)
    screen.triangle(t.p(-2.3, -22.6), t.p(0, -25), t.p(2.3, -22.6), RED)


def chevron(mut screen: Canvas, sign: Model, direction: Float32):
    sign.box(screen, -0.11, -2, 0.22, 2, INK)
    sign.box(screen, -1.06, -3.0, 2.12, 1.64, INK)
    sign.box(screen, -1, -2.94, 2, 1.52, GOLD)
    for side in range(2):
        var x = Float32(side) * 0.83 - 0.43
        var d = direction * 0.43
        for half in range(2):
            var y = -2.18 + Float32(half * 2 - 1) * 0.68
            screen.quad(
                sign.p(x - 0.22 - d / 2, y),
                sign.p(x + 0.22 - d / 2, y),
                sign.p(x + 0.22 + d / 2, -2.18),
                sign.p(x - 0.22 + d / 2, -2.18),
                INK,
            )


def gate(mut screen: Canvas, arch: Model, finish: Bool):
    for i in range(2):
        var x = Float32(i * 2 - 1) * 7.8
        arch.box(screen, x - 0.34, -6.9, 0.68, 6.9, INK)
        arch.box(screen, x - 0.34, -6.9, 0.24, 6.9, WHITE)
    arch.box(screen, -8.45, -7.1, 16.9, 2.0, INK)
    arch.box(screen, -8.45, -7.1, 16.9, 0.16, RED if finish else AQUA_GATE)
    for i in range(34):
        var x = Float32(i) * 0.48 - 8.14
        arch.box(
            screen,
            x,
            -6.6 + Float32(i % 2) * 0.48,
            0.48,
            0.48,
            WHITE if finish else GOLD,
        )


comptime AQUA_GATE = UInt32(0x49FAF8)


def bridge(mut screen: Canvas, tower: Model):
    for i in range(2):
        var side = Float32(i * 2 - 1)
        var x = side * 10
        tower.box(screen, x - 1, -34, 2, 34, 0xD73B39)
        tower.box(screen, x - 1, -34, 0.6, 34, 0xFF9460)
        for j in range(1, 5):
            var end = x + Float32(j) * 6 * side
            var y = -34 + Float32(j) * 4
            screen.quad(
                tower.p(x, y),
                tower.p(x, y + 0.5),
                tower.p(end, 1),
                tower.p(end + side * 0.4, 1),
                WHITE,
            )
    tower.box(screen, -9.5, -32, 19, 2.4, 0xEC483C)
    tower.box(screen, -9.5, -30, 19, 0.7, 0x942F40)
    tower.box(screen, -9.5, -18, 19, 1.6, 0xFF633B)
    tower.box(screen, -9.5, -17, 19, 0.6, 0x972538)
