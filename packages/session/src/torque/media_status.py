"""Read-only MPU activity sensing for the UNO Q Media Carrier standby display."""
from array import array
from dataclasses import dataclass
import math
import os
from pathlib import Path
import subprocess

from . import Frame
from .animations import heart_pulse


@dataclass(frozen=True)
class MediaState:
    # A direct ALSA writer has no sample meter. Its route gets the activity animation.
    speaker: str = 'idle'
    bars: tuple = (0, 0, 0)
    mic: bool = False
    camera: bool = False

    @property
    def active(self):
        return self.speaker != 'idle' or self.mic or self.camera


QUIET = MediaState()
# Two media ticks per 50 ms heartbeat frame, three cue cycles per heartbeat loop.
MEDIA_HZ = 40
PROBE_INTERVAL = .1


def standby_frame(heart, tick, media):
    """Mounted (column, row) maps to native (12-row, column)."""
    pixels = list(heart.pixels)
    phase = math.tau * ((3 * tick) % 56) / 56
    for column, steps in enumerate(media.bars):
        if media.speaker == 'activity':
            envelope = .55 + .45 * math.sin(phase * (1 + column % 2) + column * 1.6)
            steps = math.ceil(2 * (1 + 2 * envelope))
        for height in range(3):
            fill = steps - 2 * height
            pixels[13 * column + 10 + height] = 7 if fill >= 2 else 4 if fill == 1 else 0
    if media.mic:
        pulse = 2 + int(2 * (1 - math.cos(phase)) + .5)
        for column in (4, 5):
            pixels[13 * column + 12] = pulse
            pixels[13 * column + 11] = 7
        pixels[13 * 4 + 10] = 4
    pixels[101:104] = [7 if media.camera else 1] * 3
    return Frame(pixels, bits=3)


def standby_clip():
    return [standby_frame(heart, i * 2, QUIET) for i, heart in enumerate(heart_pulse(5))]


def read_status(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ''


class SpeakerMeter:
    """Meter the explicit LineOut sink monitor only. Never open an audio source."""
    sink = 'alsa_output.platform-sound.HiFi__LineOut__sink'

    def __init__(self):
        self.process = None
        self.retry_at = 0.
        self.received = None
        self.bars = (0, 0, 0)

    def close(self):
        if self.process is not None:
            self.process.terminate()
            try:
                self.process.wait(timeout=.3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()
            self.process = None
        self.received = None
        self.bars = (0, 0, 0)

    def sample(self, now):
        if self.process is None:
            if now < self.retry_at:
                return None
            env = dict(os.environ)
            env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
            try:
                self.process = subprocess.Popen(
                    ['stdbuf', '-o0', 'pw-record', '--raw', '--target', self.sink, '--rate', '8000',
                     '--channels', '1', '--format', 's16', '--latency', '20ms',
                     '-P', '{ stream.capture.sink=true node.passive=true node.dont-fallback=true node.dont-reconnect=true }', '-'],
                    env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                os.set_blocking(self.process.stdout.fileno(), False)
            except OSError:
                self.close()
                self.retry_at = now + 5
                return None
        if self.process.poll() is not None:
            self.close()
            self.retry_at = now + 5
            return None
        try:
            data = os.read(self.process.stdout.fileno(), 65536)
        except BlockingIOError:
            data = b''
        except OSError:
            self.close()
            self.retry_at = now + 5
            return None
        if len(data) >= 2:
            pcm = array('h', data[:len(data) // 2 * 2])
            peak = max(map(abs, pcm))
            # Six 8 dB bands with a -48 dBFS floor. Digital silence is dark.
            steps = max(0, min(6, math.ceil(6 + 20 * math.log10(peak / 32768) / 8))) if peak else 0
            self.bars = (*self.bars[1:], steps)
            self.received = now
        # A passive monitor stops receiving when the player disconnects. ALSA
        # may remain RUNNING until suspend, so clear the meter during that tail.
        if self.received is None or now - self.received > .125:
            self.bars = (0, 0, 0)
        return self.bars


class MediaInputs:
    def __init__(self, proc=Path('/proc'), sensors=Path('/sys/bus/i2c/drivers/imx219'), meter=None):
        self.proc, self.sensors = proc, sensors
        self.card = proc / 'asound/ArduinoImolaHPH'
        self.meter = SpeakerMeter() if meter is None else meter
        self.next_probe = 0.
        self.route = 'idle'
        self.mic = self.camera = False

    def close(self):
        self.meter.close()
        self.next_probe = 0.
        self.route = 'idle'
        self.mic = self.camera = False

    def sample(self, now):
        if now >= self.next_probe:
            self.next_probe = now + PROBE_INTERVAL
            playback = read_status(self.card / 'pcm1p/sub0/status').splitlines()
            fields = {}
            for line in playback:
                key, _, value = line.partition(':')
                fields[key.strip()] = value.strip()
            self.route = 'idle'
            if fields.get('state') == 'RUNNING':
                pid = fields.get('owner_pid', '')
                in_graph = pid.isdecimal() and read_status(self.proc / pid / 'comm') == 'pipewire'
                self.route = 'monitor' if in_graph else 'activity'
            self.mic = any('state: RUNNING' in read_status(p).splitlines()
                           for p in self.card.glob('pcm*c/sub*/status'))
            self.camera = any(read_status(p) == 'active'
                              for p in self.sensors.glob('*-*/power/runtime_status'))
        if self.route == 'monitor':
            bars = self.meter.sample(now)
            if bars is not None:
                return MediaState('signal', bars, self.mic, self.camera)
        else:
            self.meter.close()
        return MediaState('idle' if self.route == 'idle' else 'activity', mic=self.mic, camera=self.camera)
