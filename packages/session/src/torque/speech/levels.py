"""Small raw S16_LE level windows for local microphone feedback."""
import math
import struct


class LevelWindow:
    def __init__(self):
        self.samples=0;self.energy=0;self.peak=0

    def add(self,pcm):
        if len(pcm)%2:raise ValueError('Expected complete 16-bit microphone samples')
        for (sample,) in struct.iter_unpack('<h',pcm):
            self.samples+=1;self.energy+=sample*sample;self.peak=max(self.peak,abs(sample))

    def take(self):
        rms=math.sqrt(self.energy/self.samples)/32768 if self.samples else 0.
        dbfs=20*math.log10(rms) if rms else -120.
        result={'fraction':min(1.,max(0.,(dbfs+54.)/48.)), 'clipped':self.peak>=32760}
        self.samples=0;self.energy=0;self.peak=0
        return result
