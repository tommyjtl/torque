"""Mono 48 kHz engine, tyre noise, countdown and finish arpeggio."""

from std.math import floor, sin
from std.memory import MutPointer
from race import Race, READY, DRIVE, FINISH, HZ, TAU


struct Synth:
    var phase: Float32
    var tone: Float32
    var seed: UInt32
    var finish_sample: Int

    def __init__(out self):
        self.phase = 0
        self.tone = 0
        self.seed = 17
        self.finish_sample = 0

    def mix(
        mut self,
        race: Race,
        muted: Bool,
        samples: MutPointer[Int16, _],
        count: Int,
    ):
        var revs = race.speed * 0.073
        var gear = floor(revs)
        var frequency = 55 + 16 * gear + 67 * (revs - gear)
        var buzz: Float32 = 0
        if race.mode == READY and (race.ticks + 3 * HZ) % HZ < 18:
            buzz = 660
        elif race.mode == DRIVE and race.ticks < 36:
            buzz = 990
        if race.mode != FINISH:
            self.finish_sample = 0
        var grit: Float32 = 0
        if abs(race.offset) > 5.8 or race.braking:
            grit = race.speed * 26
        if race.flash > 20:
            grit += Float32(race.flash - 20) * 270
        for i in range(count):
            var sample: Float32 = 0
            if race.mode == DRIVE or race.mode == READY:
                self.phase += frequency / 48000
                self.phase -= floor(self.phase)
                self.seed = self.seed * 1664525 + 1013904223
                var noise = Float32(self.seed >> 16) / 32768 - 1
                var wave = sin(self.phase * TAU)
                sample = (
                    2100 * wave
                    + 1200 * sin(self.phase * 2 * TAU)
                    + grit * noise
                )
            elif race.mode == FINISH and self.finish_sample < 42000:
                buzz = 523.25
                if self.finish_sample >= 24000:
                    buzz = 1046.5
                elif self.finish_sample >= 16000:
                    buzz = 784
                elif self.finish_sample >= 8000:
                    buzz = 659.25
                self.finish_sample += 1
            else:
                buzz = 0
            if buzz > 0:
                self.tone += buzz / 48000
                self.tone -= floor(self.tone)
                sample += 3600 * sin(self.tone * TAU)
            samples[unsafe_offset=i] = 0 if muted else Int16(sample)
