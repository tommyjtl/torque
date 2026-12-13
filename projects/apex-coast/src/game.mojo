"""Native entry point, fixed-step clock, input replay and integration checks."""

from std.ffi import external_call
from canvas import Canvas, Pixels, WIDTH, HEIGHT
from race import (
    Race,
    Controls,
    HZ,
    LAP,
    START,
    HOLD,
    LOST_INPUT,
    RETRY,
    QUIT,
    MUTE,
    READY,
    DRIVE,
    PAUSE,
    FINISH,
)
from car import car
from road import road
from hud import hud
from sound import Synth
from joycons import JoyInput, A, B, PLUS, BOTH, TRIGGER


def draw(
    mut screen: Canvas, race: Race, demo: Bool, muted: Bool, connected: Int = 0
) -> Int32:
    screen.count = 0
    road(screen, race)
    car(screen, race)
    hud(screen, race, demo, muted, connected)
    if screen.overflow:
        _ = external_call["puts", Int32]("Geometry buffer exhausted".ptr())
        return 2
    return external_call["present", Int32](Int32(screen.count // 3))


def announce(race: Race):
    _ = external_call["printf", Int32, num_fixed_args=1](
        "finish_ticks=%d contacts=%d\n".ptr(),
        Int32(race.ticks),
        Int32(race.collisions),
    )


def check_game() -> Int32:
    # Simultaneous halves, tap-to-pause and a fresh B press to leave pause.
    var joy = JoyInput(-1, -1, 0, 0, 0, A, 0, A)
    var motion = Controls(0, 0, 0)
    if (
        joy.apply(motion, DRIVE, BOTH) != START
        or motion.steer != -1
        or motion.gas != 1
    ):
        return 21
    joy = JoyInput(0, 0, 0, 0, TRIGGER, 0, 0, PLUS)
    motion = Controls(0, 0, 0)
    if joy.apply(motion, DRIVE, BOTH) != (HOLD | START) or motion.brake != 1:
        return 22
    joy = JoyInput(0, 0, 0, 0, 0, B, 0, B)
    if joy.apply(motion, DRIVE, BOTH) & QUIT or not (
        joy.apply(motion, PAUSE, BOTH) & QUIT
    ):
        return 23
    var trial = Race()
    trial.action(START)
    for _ in range(2 * HZ):
        trial.step(Controls(0, 0, 0))
    var frozen = trial.distance
    trial.action(LOST_INPUT)
    for _ in range(2 * HZ):
        trial.step(Controls(1, 1, 0))
    if trial.ticks != -HZ or trial.distance != frozen:
        return 20
    trial.action(HOLD)
    for _ in range(HZ):
        trial.step(Controls(0, 0, 0))
    if trial.mode != DRIVE or trial.distance != 0 or trial.ticks != 0:
        return 10
    trial.action(HOLD)
    trial.step(Controls(1, 1, 0))
    if trial.ticks != 0:
        return 11
    trial.action(HOLD)
    for _ in range(60):
        trial.step(Controls(-1, 1, 0))
    if trial.offset >= -0.25 or trial.speed <= 24:
        return 12
    for _ in range(240):
        trial.step(Controls(1, 1, 0))
    if trial.offset < 0 or trial.collisions == 0:
        return 13
    for _ in range(HZ * 2):
        trial.step(Controls(0, 0, 1))
    if trial.speed != 0:
        return 14
    trial.action(RETRY)
    if trial.mode != READY or trial.collisions or trial.offset != 0:
        return 15
    # Record the pilot's choices, then drive a fresh race using only the log.
    comptime LIMIT = HZ * 80
    var log = Array[Controls, LIMIT](uninitialized=True)
    var commands = log.unsafe_ptr()
    var replay = Race()
    replay.action(START)
    var steps = 0
    while trial.mode != FINISH and steps < LIMIT:
        var input = trial.pilot()
        commands[unsafe_offset=steps] = input
        trial.step(input)
        steps += 1
    for i in range(steps):
        replay.step(commands[unsafe_offset=i])
    if replay.mode != FINISH or replay.distance != LAP or replay.collisions:
        return 16
    if (
        replay.offset != trial.offset
        or replay.ticks != trial.ticks
        or replay.best != trial.ticks
    ):
        return 17
    announce(replay)
    replay.action(START)
    if replay.mode != READY or replay.best != trial.ticks:
        return 18
    var synth = Synth()
    var pcm = Array[Int16, 512](uninitialized=True)
    synth.mix(replay, False, pcm.unsafe_ptr(), 512)
    var peak: Int = 0
    for i in range(512):
        peak = max(peak, abs(Int(pcm[i])))
    if peak == 0:
        return 19
    _ = external_call["puts", Int32](
        "Controls, collision, restart, audio and lap replay passed".ptr()
    )
    return 0


def now() -> Float64:
    return external_call["seconds", Float64]()


@export("play")
def play(
    buffer: Pixels,
    words: Int32,
    geometry: Int32,
    autoplay: Int32,
    snapshot: Int32,
    check: Int32,
) abi("C") -> Int32:
    if check:
        return check_game()
    if words < WIDTH * HEIGHT:
        return 2
    var screen = Canvas(buffer, Int(words), geometry != 0)
    var race = Race()
    var demo = autoplay != 0
    race.distance = 8
    if demo or snapshot > 0:
        race.restart()
    if snapshot >= 0:
        for _ in range(Int(snapshot)):
            var driver = race.pilot()
            race.step(driver)
        return draw(screen, race, False, False)

    var muted = False
    var connected = 0
    var buttons = 0
    var joy = JoyInput(0, 0, 0, 0, 0, 0, 0, 0)
    var axes = Array[Float32, 3](fill=0)
    var samples = Array[Int16, 2400](uninitialized=True)
    var synth = Synth()
    var last = now()
    var deadline = last
    var pending: Float64 = 0
    while True:
        var events = Int(
            external_call["poll_controls", Int32](axes.unsafe_ptr())
        )
        if events & QUIT:
            return 3 if demo else 0
        if events & LOST_INPUT:
            buttons = LOST_INPUT
        elif not (buttons & LOST_INPUT):
            buttons |= events
        var start = now()
        pending += min(start - last, Float64(0.25)) * HZ
        last = start
        while pending >= 1:
            connected = Int(
                external_call["sample_joycons", Int32](Pointer(to=joy))
            )
            var input = Controls(axes[0], axes[1], axes[2])
            if demo:
                if joy.right_pressed & B:
                    return 3
                input = race.pilot()
            else:
                if not (buttons & LOST_INPUT):
                    buttons |= joy.apply(input, race.mode, connected)
                if buttons & QUIT:
                    return 0
                race.action(buttons)
            if buttons & MUTE:
                muted = not muted
            buttons = 0
            race.step(input)
            pending -= 1
        var needed = Int(external_call["audio_needed", Int32]())
        if needed > 0:
            synth.mix(race, muted, samples.unsafe_ptr(), needed)
            if external_call["queue_audio", Int32](
                samples.unsafe_ptr(), Int32(needed)
            ):
                return -1
        var result = draw(screen, race, demo, muted, connected)
        if result:
            return result
        if race.mode == FINISH and demo:
            announce(race)
            return 0
        if demo and race.ticks > 80 * HZ:
            return 4
        # Carry sleep jitter into the next frame. Reset after long stalls.
        var end = now()
        deadline = max(deadline + 1.0 / 60, end - 1.0 / 60)
        var delay = (deadline - end) * 1000
        if delay >= 1:
            external_call["SDL_Delay", NoneType](UInt32(delay))
