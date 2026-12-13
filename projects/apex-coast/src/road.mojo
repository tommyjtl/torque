"""Project a rolling strip of road, from the camera out to the next headland."""

from std.math import floor
from canvas import Canvas, Point
from race import Race, altitude, bend, LAP
from scenery import Model, horizon, palm, beacon, bridge, chevron, gate
from typeface import WHITE, INK, GOLD, RED

comptime VIEW = 86


@fieldwise_init
struct Section(ImplicitlyCopyable):
    var center: Float32
    var y: Float32
    var scale: Float32
    var segment: Int

    def at(self, side: Float32, height: Float32 = 0) -> Point:
        return Point(
            self.center + side * self.scale, self.y - height * self.scale
        )

    def model(self, side: Float32) -> Model:
        return Model(self.center + side * self.scale, self.y, self.scale, 0)


def strip(
    mut screen: Canvas,
    near: Section,
    far: Section,
    start: Float32,
    end: Float32,
    color: UInt32,
):
    screen.quad(near.at(start), near.at(end), far.at(end), far.at(start), color)


def roadside(mut screen: Canvas, near: Section, far: Section):
    var i = near.segment
    var on_bridge = i >= 278 and i <= 351
    var turn = bend(Float32(i * 4 + 8))
    for bank in range(2):
        var side = Float32(bank * 2 - 1)
        var edge = side * 8.6
        screen.quad(
            near.at(edge),
            near.at(edge, 0.47),
            far.at(edge, 0.47),
            far.at(edge),
            0x415570,
        )
        screen.quad(
            near.at(edge, 0.48),
            near.at(edge, 0.66),
            far.at(edge, 0.66),
            far.at(edge, 0.48),
            WHITE if i % 5 != 0 else RED,
        )
        if i % 2 == 0:
            near.model(edge).box(screen, -0.09, -0.79, 0.18, 0.8, INK)
        if turn * side < -0.004 and i % 5 == 0:
            chevron(screen, near.model(9.2 * side), -side)
        elif not on_bridge and bank == 0 and i % 8 == 0:
            palm(screen, near.model((12 + Float32(i % 5)) * side), side)
    if i % 150 == 22 and not on_bridge:
        var island = near.model(29)
        screen.quad(
            island.p(-11, 1),
            island.p(-5, -1),
            island.p(5, -1),
            island.p(11, 1),
            0x327462,
        )
        screen.triangle(
            island.p(-9, 0), island.p(-5, -3), island.p(3, 0), 0x60A941
        )
        beacon(screen, island)
    if i == 300 or i == 337:
        bridge(screen, near.model(0))
    if i % 200 == 0:
        gate(screen, near.model(0), i == 0)


def surface(mut screen: Canvas, near: Section, far: Section):
    var i = near.segment
    if near.y <= far.y:
        return
    var light = i % 4 < 2
    var left = Float32(-1200)
    if i < 278 or i > 351:
        strip(
            screen,
            near,
            far,
            left,
            -8.5,
            UInt32(0x62C536 if light else 0x73D437),
        )
        strip(
            screen,
            near,
            far,
            -17,
            -8.5,
            UInt32(0x2DAB46 if light else 0x37BA49),
        )
    strip(screen, near, far, 8.5, 9.2, 0xDEEFD1)
    strip(screen, near, far, -8.6, 8.6, UInt32(0xC6C4BD if light else 0xC9CAC3))
    strip(screen, near, far, -6.8, 6.8, RED if i % 2 else WHITE)
    strip(screen, near, far, -6.18, 6.18, WHITE)
    strip(screen, near, far, -6, 6, UInt32(0x62687C if light else 0x666B80))
    for side in range(2):
        var lane = Float32(side * 2 - 1)
        strip(screen, near, far, lane * 5.97, lane * 5.45, 0x555D74)
        if i % 3 == 0:
            strip(screen, near, far, lane * 2, lane * 2.13, WHITE)
        if i % 9 == 0 and abs(bend(Float32(i * 4 + 80))) > 0.007:
            strip(screen, near, far, lane * 5.12, lane * 5.42, GOLD)
    if i == 0:
        for j in range(16):
            var start = Float32(j) * 0.75 - 6
            strip(
                screen, near, far, start, start + 0.75, WHITE if j % 2 else INK
            )


def road(mut screen: Canvas, race: Race):
    var camera = race.distance - 5.8
    var base = Int(floor(camera / 4))
    var ground = altitude(camera)
    var grade = (altitude(camera + 24) - ground) / 24
    var sky = 170 + grade * 367
    horizon(screen, race.heading, Int(sky), race.ticks)
    var sections = Array[Section, VIEW](uninitialized=True)
    var slices = sections.unsafe_ptr()
    var center = -race.offset
    var slope = -race.lateral * 0.006
    var prev_z: Float32 = 0
    # The first invisible slice is clipped behind the bottom of the viewport.
    for j in range(VIEW):
        var index = base + j + 1
        var s = Float32(index * 4)
        var z = max(Float32(0.8), s - camera)
        var scale = 367 / z
        var delta = z - prev_z
        var turn = bend(s - 2)
        center += delta * (slope + turn * delta * 0.5)
        slope += turn * delta
        var y = sky + (3.47 + ground - altitude(s)) * scale
        slices[unsafe_offset=j] = Section(
            320 + center * scale, y, scale, (index + LAP // 4) % (LAP // 4)
        )
        prev_z = z

    for j in range(VIEW - 1):
        var index = VIEW - j - 2
        var near = slices[unsafe_offset=index]
        var far = slices[unsafe_offset=index + 1]
        surface(screen, near, far)
        roadside(screen, near, far)
