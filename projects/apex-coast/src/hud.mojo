"""Digital instruments and arcade title lettering."""

from std.math import sin, cos
from canvas import Canvas
from typeface import text, number, clock_text, INK, WHITE, GOLD, RED, AQUA
from race import Race, HZ, LAP, TITLE, READY, DRIVE, FINISH, PAUSE, bend
from joycons import LEFT, RIGHT, BOTH


def logo(mut screen: Canvas):
    for i in range(3):
        var stripe = GOLD
        if i == 0:
            stripe = RED
        elif i == 2:
            stripe = WHITE
        screen.panel(74 - i * 13, 76 + i * 16, 153, 10, 5, stripe)
        screen.panel(455 - i * 7, 128 + i * 16, 108 - i * 13, 10, 5, stripe)
    screen.panel(118, 53, 341, 84, 32, 0x1161AE)
    screen.panel(123, 57, 333, 80, 31, INK)
    screen.panel(135, 123, 354, 73, 28, RED)
    screen.panel(139, 121, 346, 70, 27, INK)
    for row in range(4):
        for col in range(4):
            if (row + col) % 2 == 0:
                screen.panel(
                    423 + col * 12 - row * 5, 68 + row * 12, 12, 12, 5, WHITE
                )
    text(screen, "APEX", 152, 71, 9, 0x1978C9, 10, 3)
    text(screen, "APEX", 152, 66, 9, WHITE, 10, 3)
    text(screen, "COAST", 179, 138, 7, 0xCF4529, 8, 3)
    text(screen, "COAST", 179, 133, 7, GOLD, 8, 3)
    screen.panel(187, 201, 260, 25, 10, INK)
    text(screen, "COBALT BAY  /  2.4 KM", 202, 207, 2, WHITE)


def track_map(mut screen: Canvas, distance: Float32):
    var marker_x = 0
    var marker_y = 0
    for layer in range(2):
        var x: Float32 = 572
        var y: Float32 = 105
        var angle: Float32 = -0.95
        for i in range(LAP // 12):
            var s = Float32(i * 12)
            angle += bend(s + 6) * 12
            x += sin(angle) * 1.28
            y -= cos(angle) * 1.28
            if layer == 0:
                screen.rect(Int(x) - 3, Int(y) - 3, 7, 7, INK)
            else:
                screen.rect(
                    Int(x) - 1,
                    Int(y) - 1,
                    3,
                    3,
                    GOLD if s <= distance else WHITE,
                )
            if s <= max(distance, 0):
                marker_x = Int(x)
                marker_y = Int(y)
    screen.rect(marker_x - 5, marker_y - 5, 11, 11, INK)
    screen.rect(marker_x - 3, marker_y - 3, 7, 7, RED)


def instruments(mut screen: Canvas, race: Race):
    screen.panel(-18, 20, 195, 55, 21, INK)
    screen.panel(179, 20, 6, 55, 21, RED)
    screen.panel(190, 20, 6, 55, 21, GOLD)
    text(screen, "LAP TIME", 18, 26, 2, GOLD, 0, 1)
    clock_text(screen, max(0, race.ticks), 18, 43, 4, WHITE)
    if race.best:
        screen.panel(-10, 78, 165, 23, 9, INK)
        text(screen, "BEST", 16, 83, 2, AQUA)
        clock_text(screen, race.best, 72, 83, 2, WHITE)
    track_map(screen, race.distance)
    screen.panel(426, 408, 229, 58, 21, INK)
    screen.panel(415, 408, 7, 58, 21, RED)
    var speed = Int(race.speed * 3.6)
    number(screen, speed, 3, 458, 423, 5, WHITE, 3, 2)
    text(screen, "KM/H", 566, 444, 2, AQUA)
    for i in range(22):
        var color: UInt32 = 0x354761
        if speed > i * 12:
            color = RED if i >= 18 else GOLD
        screen.panel(457 + i * 8, 412, 6, 6, 2, color)
    screen.panel(-12, 433, 191, 30, 11, INK)
    text(screen, "SECTOR", 15, 441, 2, WHITE, 0, 1)
    number(
        screen,
        min(3, max(0, Int(race.distance)) // 800 + 1),
        1,
        105,
        441,
        2,
        GOLD,
    )
    text(screen, "/ 3", 121, 441, 2, WHITE)
    screen.rect(0, 475, 640, 5, INK)
    screen.rect(0, 475, max(0, Int(race.distance * (640 / LAP))), 5, GOLD)


def connection(mut screen: Canvas, connected: Int):
    if connected == LEFT or connected == RIGHT:
        screen.panel(175, 365, 280, 29, 10, INK)
        if connected == LEFT:
            text(screen, "RIGHT JOY-CON OFFLINE", 195, 372, 2, GOLD)
        else:
            text(screen, "LEFT JOY-CON OFFLINE", 201, 372, 2, GOLD)


def hud(
    mut screen: Canvas, race: Race, demo: Bool, muted: Bool, connected: Int
):
    if race.mode == TITLE:
        logo(screen)
        screen.panel(186, 240, 255, 39, 14, INK)
        connection(screen, connected)
        screen.rect(0, 407, 640, 73, INK)
        if connected & RIGHT:
            text(screen, "A TO START", 213, 249, 3, GOLD, 3, 1)
            if connected == BOTH:
                text(
                    screen,
                    "L STICK  STEER    A/ZR  GAS    B/ZL  BRAKE",
                    69,
                    419,
                    2,
                    WHITE,
                )
            else:
                text(
                    screen,
                    "R STICK  STEER     A  GAS     B  BRAKE",
                    93,
                    419,
                    2,
                    WHITE,
                )
            text(
                screen,
                "+  PAUSE    X  RETRY    Y  AUDIO    B/0  EXIT",
                51,
                447,
                2,
                AQUA,
            )
            return
        text(screen, "PRESS START", 201, 249, 3, GOLD, 3, 1)
        text(
            screen,
            "ENTER  START    ARROWS  DRIVE    SPACE  BRAKE",
            52,
            419,
            2,
            WHITE,
        )
        text(
            screen,
            "P  PAUSE     R  RETRY     M  AUDIO     0  EXIT",
            46,
            447,
            2,
            AQUA,
        )
        return
    instruments(screen, race)
    if demo:
        screen.panel(254, 18, 120, 26, 9, INK)
        text(screen, "AUTOPILOT", 264, 24, 2, AQUA)
    if muted:
        screen.panel(2, 407, 80, 21, 8, INK)
        text(screen, "MUTED", 14, 410, 2, WHITE)
    if race.mode == READY:
        screen.panel(274, 95, 72, 72, 20, INK)
        number(screen, (HZ - 1 - race.ticks) // HZ, 1, 296, 103, 8, GOLD, 3, 2)
    elif race.mode == DRIVE:
        if race.ticks < 80:
            screen.panel(238, 98, 147, 58, 18, INK)
            text(screen, "GO!", 254, 106, 6, AQUA, 4, 2)
        elif race.split and race.ticks - race.split < 220:
            screen.panel(200, 112, 230, 37, 12, INK)
            text(screen, "SPLIT", 218, 124, 2, GOLD)
            clock_text(screen, race.split, 296, 120, 3, WHITE)
    elif race.mode == FINISH:
        screen.panel(109, 116, 379, 155, 56, INK)
        screen.panel(106, 271, 380, 5, 2, RED)
        if race.record:
            text(screen, "NEW BEST", 225, 135, 4, GOLD, 1, 1)
        else:
            text(screen, "FINISH", 246, 135, 4, GOLD, 1, 1)
        clock_text(screen, race.ticks, 211, 176, 6, WHITE)
        if connected & RIGHT:
            text(screen, "A  RETRY    B/0  EXIT", 194, 237, 2, AQUA)
        else:
            text(screen, "ENTER  RETRY     0  EXIT", 176, 237, 2, AQUA)
    elif race.mode == PAUSE:
        connection(screen, connected)
        screen.panel(99, 138, 407, 94, 34, INK)
        text(screen, "PAUSED", 229, 154, 5, GOLD, 1, 2)
        if connected & RIGHT:
            text(screen, "+ RESUME   X RETRY   B/0 EXIT", 146, 202, 2, WHITE)
        else:
            text(screen, "P RESUME   R RETRY   0 EXIT", 158, 202, 2, WHITE)
