"""Cobalt Bay. Distances in metres, speeds in metres per second."""

from std.math import sin, cos

comptime LAP = 2400
comptime HZ = 120
comptime STEP = Float32(1.0 / HZ)
comptime TAU = Float32(6.283185307179586)
comptime TITLE = 0
comptime READY = 1
comptime DRIVE = 2
comptime FINISH = 3
comptime PAUSE = 4
comptime START = 1
comptime RETRY = 2
comptime HOLD = 4
comptime QUIT = 8
comptime MUTE = 16
comptime LOST_INPUT = 32


def corner(
    s: Float32, start: Float32, length: Float32, angle: Float32
) -> Float32:
    if s < start or s >= start + length:
        return 0
    # Linear easing at turn-in and exit. The area under each curve is its angle.
    var ramp = min(s - start, start + length - s)
    return angle * min(Float32(1), ramp / 36) / (length - 36)


def bend(distance: Float32) -> Float32:
    # Opposed half circuits close at the line, with 180 degrees of turn each.
    var s = distance
    if s >= LAP:
        s -= LAP
    if s >= LAP / 2:
        s -= LAP / 2
    return (
        corner(s, 68, 260, 1.18)
        + corner(s, 358, 202, -0.97)
        + corner(s, 620, 228, 1.62)
        + corner(s, 906, 185, TAU / 2 - 1.83)
    )


def altitude(s: Float32) -> Float32:
    var angle = s * (TAU / LAP)
    return (
        10 * sin(angle * 2 - 0.8)
        + 4 * sin(angle * 5 + 0.7)
        + 2 * cos(angle * 7)
    )


@fieldwise_init
struct Controls(ImplicitlyCopyable):
    var steer: Float32
    var gas: Float32
    var brake: Float32


struct Race(Copyable):
    var mode: Int
    var ticks: Int
    var distance: Float32
    var speed: Float32
    var offset: Float32
    var lateral: Float32
    var steering: Float32
    var heading: Float32
    var flash: Int
    var split: Int
    var collisions: Int
    var braking: Bool
    var best: Int
    var record: Bool

    def __init__(out self):
        self.mode = TITLE
        self.ticks = 0
        self.distance = 0
        self.speed = 0
        self.offset = 0
        self.lateral = 0
        self.steering = 0
        self.heading = 0
        self.flash = 0
        self.split = 0
        self.collisions = 0
        self.braking = False
        self.best = 0
        self.record = False

    def restart(mut self):
        var previous = self.best
        self = Race()
        self.best = previous
        self.mode = READY
        self.ticks = -3 * HZ
        self.distance = -72
        self.speed = 24

    def action(mut self, buttons: Int):
        if buttons & LOST_INPUT:
            if self.mode == READY or self.mode == DRIVE:
                self.mode = PAUSE
            return
        if buttons & RETRY or (
            (buttons & START) and (self.mode == TITLE or self.mode == FINISH)
        ):
            self.restart()
        elif buttons & HOLD or (buttons & START and self.mode == PAUSE):
            if self.mode == DRIVE or self.mode == READY:
                self.mode = PAUSE
            elif self.mode == PAUSE:
                self.mode = READY if self.ticks < 0 else DRIVE

    def pilot(self) -> Controls:
        # A feedback controller drives the very same inputs as the player.
        var turn = bend(self.distance + self.speed * 0.23)
        var slow = abs(bend(self.distance + 65)) > 0.007
        var target = Float32(57 if slow else 73)
        var correction = self.offset * 0.19 + self.lateral * 0.074
        var steer = (turn * self.speed * self.speed / 32 - correction).clamp(
            -1, 1
        )
        return Controls(
            steer,
            Float32(Int(self.speed < target)),
            Float32(Int(self.speed > target + 2)),
        )

    def step(mut self, input: Controls):
        if self.mode == READY:
            self.ticks += 1
            self.distance = Float32(self.ticks) * 24 * STEP
            if self.ticks == 0:
                self.mode = DRIVE
            return
        if self.mode != DRIVE:
            return
        self.ticks += 1
        self.flash = max(0, self.flash - 1)
        self.braking = input.brake > 0.1
        var turn = bend(self.distance)
        var on_grass = abs(self.offset) > 5.8
        var drag = 1.6 + 0.00162 * self.speed * self.speed
        if on_grass:
            drag += self.speed * 0.50
        self.speed = (
            self.speed + STEP * (10.5 * input.gas - 24 * input.brake - drag)
        ).clamp(0, 75)
        self.steering += (input.steer - self.steering) * (8 * STEP)
        var grip = min(Float32(1), self.speed / 18)
        var force = 32 * self.steering * grip - self.speed * self.speed * turn
        self.lateral += (force - self.lateral * 2.5) * STEP
        self.offset += self.lateral * grip * STEP
        if abs(self.offset) >= 7.3:
            self.offset = self.offset.clamp(-7.29, 7.29)
            self.lateral = -self.lateral * 0.32
            if self.flash == 0:
                self.collisions += 1
                self.speed *= 0.62
                self.flash = 35
        var before = self.distance
        self.distance += self.speed * STEP
        self.heading += turn * (self.distance - before)
        if Int(self.distance) // 800 != Int(before) // 800:
            self.split = self.ticks
        if self.distance >= LAP:
            self.mode = FINISH
            self.distance = LAP
            self.record = self.best == 0 or self.ticks < self.best
            if self.record:
                self.best = self.ticks
