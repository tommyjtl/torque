"""Pure frame generators shared by reference projects and session status."""
import math
from . import Frame


def half_helix(peak):
    """An original single traveling strand, sampled on a 5x5 region at (4,1)."""
    frames = []
    for step in range(24):
        pixels = [0] * 104
        phase = math.tau * step / 24
        for y in range(5):
            center = 2 + 1.8 * math.sin(phase - math.tau * y / 5)
            for x in range(5):
                coverage = min(1.0, max(0.0, 1.2 - abs(x - center)))
                pixels[(y + 1) * 13 + x + 4] = int(peak * coverage + 0.5)
        frames.append(Frame(pixels, bits=3))
    return frames


def heart_pulse(peak):
    """An original double beat across a circular 5x5 glow at (4,1)."""
    def beat(step, start, apex, end):
        if not start < step < end:
            return 0
        progress = ((step - start) / (apex - start) if step <= apex else
                    (end - step) / (end - apex))
        return (1 - math.cos(math.pi * progress)) / 2

    frames = []
    for step in range(28):
        strength = max(beat(step, 0, 5, 14), 0.55 * beat(step, 14, 18, 21))
        pixels = [0] * 104
        for y in range(5):
            for x in range(5):
                distance = (x - 2)**2 + (y - 2)**2
                if distance == 8:  # Circular mask: leave the four corners dark.
                    continue
                base, crest = ((1/3, 1) if distance == 0 else
                               (1/6, 3/4) if distance <= 2 else (1/12, 1/5))
                level = int(peak * (base + (crest - base) * strength) + 0.5)
                pixels[(y + 1) * 13 + x + 4] = max(1, level)
        frames.append(Frame(pixels, bits=3))
    return frames


def error_pulse(peak):
    """Uniform 3x3 block sharing Heart Pulse's center and double-beat envelope."""
    frames = []
    for heart in heart_pulse(peak):
        level = heart.pixels[3 * 13 + 6]
        pixels = [0] * 104
        for y in range(2, 5):
            for x in range(5, 8):
                pixels[y * 13 + x] = level
        frames.append(Frame(pixels, bits=3))
    return frames


def echo_ring(peak):
    """The gallery's outward diamond pulse with a weaker echo, in 32 frames."""
    frames=[]
    for step in range(32):
        pixels=[0]*104
        radius=7*step/32
        for y in range(5):
            for x in range(5):
                distance=abs(x-2)+abs(y-2)
                lead=max(0,1-abs(distance-radius))
                echo=.45*max(0,1-abs(distance-(radius-1.75))) if radius>=1.75 else 0
                level=max(lead,echo)*(1-.06*distance)
                pixels[(y+1)*13+x+4]=int(peak*min(1,max(0,level))+.5)
        frames.append(Frame(pixels,bits=3))
    return frames


def column_sweep(peak=5,*,reverse=False):
    """One full-height column travels across all 13 columns with a fading wake."""
    frames=[]
    for step in range(32):
        head=-1+17*step/31
        columns=[]
        for x in range(13):
            behind=head-x
            strength=max(0,1+behind) if behind<0 else max(0,1-behind/3)
            columns.append(int(peak*strength+.5))
        if reverse:columns.reverse()
        frames.append(Frame(columns*8,bits=3))
    return frames


def recognition_dots(peak=5):
    """Three dots brighten in sequence while a recorded utterance is decoded."""
    frames=[]
    for step in range(24):
        pixels=[0]*104
        for dot in range(3):
            level=1+int((peak-1)*(1+math.cos(math.tau*(step/24-dot/3)))/2+.5)
            pixels[3*13+4+2*dot]=level
        frames.append(Frame(pixels,bits=3))
    return frames
