"""MCU-buffered session cues; the device coordinator owns priority decisions."""
from . import Frame
from .animations import heart_pulse, half_helix, error_pulse, echo_ring
from .media_status import MEDIA_HZ, standby_clip, standby_frame
from .speech.cues import rows as speech_rows,ANIMATED,animation


class StatusDisplay:
    def __init__(self, board, static_frames):
        self.board = board
        self.static_frames = static_frames
        self.cached = False
        self.voice_cached = False
        self.hearts = heart_pulse(5)
        self.last_media_frame = None

    def invalidate(self):
        # Foreground programs may replace any of the nine resident slots.
        self.cached = False
        self.voice_cached = False

    def show(self, state):
        self.last_media_frame = None
        matrix = self.board.matrix
        cue=state.removeprefix('voice-') if state.startswith('voice-') else None
        if state=='voice-ready' or cue in ANIMATED:
            if not self.voice_cached:
                matrix.load(echo_ring(4),durations=50)
                matrix.cache(4)
                for name,(slot,_) in ANIMATED.items():
                    frames,duration,_=animation(name)
                    matrix.load(frames,durations=duration)
                    matrix.cache(slot)
                self.voice_cached=True
            slot,repeat=(4,0) if state=='voice-ready' else (ANIMATED[cue][0],animation(cue)[2])
            matrix.play_cached(slot,repeat=repeat)
            return
        if state.startswith('voice-'):
            cue=state.removeprefix('voice-')
            if cue=='error':return self.show('error')
            matrix.draw(Frame.from_rows(speech_rows(cue)))
            return
        slots = {'standby': 1, 'working': 2, 'error': 3}
        if state not in slots:
            matrix.draw(Frame.from_rows(self.static_frames[state]))
            return
        if not self.cached:
            for slot, frames, duration in ((1, standby_clip(), 50), (2, half_helix(5), 40),
                                          (3, error_pulse(5), 50)):
                matrix.load(frames, durations=duration)
                matrix.cache(slot)
            self.cached = True
        matrix.play_cached(slots[state], repeat=0)

    def show_media(self, media, now, *, force=False):
        tick = int(now * MEDIA_HZ)
        heart = self.hearts[(tick // 2) % len(self.hearts)]
        frame = standby_frame(heart, tick, media)
        if force or frame != self.last_media_frame:
            self.board.matrix.draw(frame)
            self.last_media_frame = frame
