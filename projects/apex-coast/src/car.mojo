"""Rear chase view of the Kestrel single-seater. Local origin is the rear axle."""

from std.math import sin
from canvas import Canvas
from scenery import Model
from race import Race
from typeface import WHITE, RED, GOLD, INK, text


def tire(mut screen: Canvas, wheel: Model, roll: Int):
    var w = wheel
    screen.quad(
        w.p(-19, -4), w.p(-17, -34), w.p(17, -34), w.p(19, -4), 0x0C1325
    )
    screen.quad(
        w.p(-17, -34), w.p(-12, -44), w.p(12, -44), w.p(17, -34), 0x444960
    )
    screen.quad(w.p(-19, -4), w.p(19, -4), w.p(15, 1), w.p(-15, 1), 0x050917)
    w.box(screen, -15, -34, 30, 27, 0x21243B)
    for j in range(3):
        var x = Float32(j * 10 - 10)
        w.box(screen, x, -34, 2, 28, 0x0D132B)
        screen.quad(
            w.p(x, -34),
            w.p(x * 0.78, -44),
            w.p(x * 0.78 + 2, -44),
            w.p(x + 2, -34),
            0x1F2841,
        )
    w.box(screen, -15, Float32(-32 + roll), 30, 2, 0x313549)


def car(mut screen: Canvas, race: Race):
    var yaw = race.lateral * 0.014 + race.steering * 0.14
    var x = 320 + race.lateral * 1.8
    var bump = Float32(0)
    if abs(race.offset) > 5.8 and race.speed > 0:
        bump = 2.8 * sin(race.distance * 1.8)
    var c = Model(x, 387 + bump, 1, -yaw)
    var roll = Int(race.distance * 17) % 20
    screen.quad(c.p(-98, 2), c.p(-72, -49), c.p(76, -49), c.p(104, 2), 0x32394F)
    screen.quad(c.p(-96, 1), c.p(102, 1), c.p(79, 8), c.p(-70, 8), 0x414355)
    c.box(screen, -76, -59, 152, 7, WHITE)
    for i in range(2):
        var side = Float32(i * 2 - 1)
        var front = c.p(side * 59, -42)
        tire(screen, Model(front.x, front.y, 0.72, -yaw), roll)
        screen.quad(
            c.p(20 * side, -67),
            c.p(49 * side, -56),
            c.p(59 * side, -23),
            c.p(20 * side, -8),
            RED,
        )
        screen.quad(
            c.p(35 * side, -61),
            c.p(47 * side, -50),
            c.p(52 * side, -26),
            c.p(40 * side, -26),
            WHITE,
        )
        screen.quad(
            c.p(8 * side, -22),
            c.p(68 * side, -26),
            c.p(68 * side, -20),
            c.p(8 * side, -16),
            INK,
        )
        screen.quad(
            c.p(4 * side, -11),
            c.p(68 * side, -24),
            c.p(68 * side, -21),
            c.p(4 * side, -6),
            0xACB8C3,
        )
        var rear = c.p(side * 74, 0)
        tire(screen, Model(rear.x, rear.y, 1.12, -yaw), roll)
        c.box(screen, side * 37 - 3, -77, 6, 14, INK)
        c.box(screen, side * 37 - 7, -78, 14, 6, RED)
    # Cockpit, cowl and visor.
    screen.quad(
        c.p(-27, -38), c.p(-14, -75), c.p(14, -75), c.p(27, -38), 0xA51633
    )
    screen.quad(c.p(-16, -68), c.p(-10, -83), c.p(10, -83), c.p(16, -68), INK)
    screen.quad(
        c.p(-13, -71), c.p(-9, -82), c.p(8, -82), c.p(13, -71), 0x148DF4
    )
    c.box(screen, -8, -83, 12, 4, 0x98F7FF)
    c.box(screen, -13, -75, 26, 4, GOLD)
    screen.quad(
        c.p(-28, -27), c.p(-15, -69), c.p(15, -69), c.p(28, -27), 0xFF623C
    )
    screen.quad(c.p(-18, -30), c.p(-7, -69), c.p(7, -69), c.p(18, -30), WHITE)
    c.box(screen, -7, -67, 14, 6, INK)
    c.box(screen, -28, -35, 56, 30, 0x211C31)
    c.box(screen, -25, -21, 50, 14, 0x090F1F)
    for j in range(7):
        c.box(screen, Float32(j * 7 - 22), -16, 3, 12, 0x454358)
    for i in range(2):
        var side = Float32(i * 2 - 1)
        c.box(screen, side * 18 - 5, -26, 10, 8, 0xA7B4C7)
        c.box(screen, side * 18 - 4, -25, 8, 6, INK)
        c.box(screen, side * 14 - 2, -39, 4, 15, 0x111225)
    c.box(screen, -8, -27, 16, 11, 0x770527)
    c.box(screen, -6, -25, 12, 7, GOLD if race.braking else 0xFF2C39)
    # Two-plane rear wing.
    screen.quad(
        c.p(-72, -37), c.p(-64, -54), c.p(64, -54), c.p(72, -37), 0xFD5228
    )
    c.box(screen, -72, -38, 144, 7, 0x821638)
    c.box(screen, -70, -38, 140, 2, 0xFF9B59)
    c.box(screen, -65, -52, 130, 3, WHITE)
    for i in range(2):
        var side = Float32(i * 2 - 1)
        screen.quad(
            c.p(side * 74, -29),
            c.p(side * 64, -56),
            c.p(side * 57, -56),
            c.p(side * 65, -29),
            0xCE102C,
        )
        c.box(screen, side * 50 - 6, -48, 10, 8, WHITE)
    text(
        screen,
        "KESTREL",
        Int(c.x + 44 * yaw) - 26,
        Int(c.y) - 47,
        1,
        WHITE,
        1,
        0,
    )
    if race.flash > 22:
        for j in range(12):
            var side = Float32(1 if race.offset > 0 else -1)
            var sx = Int(
                c.x + side * Float32(92 + (j * 35 + race.flash * 13) % 113)
            )
            screen.rect(sx, 350 + (j * 37 + race.flash * 11) % 51, 9, 3, GOLD)
