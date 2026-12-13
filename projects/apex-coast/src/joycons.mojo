"""The two upright Linux joystick devices drive one Kestrel."""

from race import Controls, START, HOLD, RETRY, QUIT, MUTE, TITLE, PAUSE, FINISH

comptime LEFT = 1
comptime RIGHT = 2
comptime BOTH = LEFT | RIGHT
comptime A = UInt32(1 << 0)
comptime X = UInt32(1 << 1)
comptime B = UInt32(1 << 2)
comptime Y = UInt32(1 << 3)
comptime PLUS = UInt32(1 << 9)
comptime MINUS = UInt32(1 << 8)
comptime TRIGGER = UInt32(1 << 15)  # ZL or ZR in the respective half's mask


@fieldwise_init
struct JoyInput:
    # Matches the fixed-width C record from sample_joycons.
    var lx: Int32
    var ly: Int32
    var rx: Int32
    var ry: Int32
    var left: UInt32
    var right: UInt32
    var left_pressed: UInt32
    var right_pressed: UInt32

    def apply(self, mut input: Controls, mode: Int, connected: Int) -> Int:
        var steer = self.lx if connected & LEFT else self.rx
        if steer:
            input.steer = Float32(steer)
        if self.right & (A | TRIGGER) or self.ry < 0:
            input.gas = 1
        if self.left & TRIGGER or self.right & B or self.ry > 0:
            input.brake = 1

        var actions = 0
        if self.right_pressed & A:
            actions |= START
        if self.right_pressed & PLUS or self.left_pressed & MINUS:
            actions |= HOLD | START
        if self.right_pressed & X:
            actions |= RETRY
        if self.right_pressed & Y:
            actions |= MUTE
        if self.right_pressed & B and (
            mode == PAUSE or mode == TITLE or mode == FINISH
        ):
            actions |= QUIT
        return actions
