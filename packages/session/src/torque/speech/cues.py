"""One cue definition drives terminal labels and the 8 by 13 MCU matrix."""
import time
from ..animations import column_sweep,recognition_dots
from ..terminal import cue

SWEEP_FRAMES=32
SWEEP_FRAME_MS=20
SWEEP_SECONDS=SWEEP_FRAMES*SWEEP_FRAME_MS/1000
ANIMATED={'opening':(5,False),'closing':(6,True),'processing':(7,None)}


def animation(name):
    if name=='processing':return recognition_dots(5),50,0
    return column_sweep(5,reverse=name=='closing'),SWEEP_FRAME_MS,1


PATTERNS = {
    'loading': ('.....','.....','#.#.#','.....','.....'),
    'ready': ('.....','.....','..#..','.....','.....'),
    'preparing': ('.....','.....','..#..','.....','.....'),
    '3': ('#####','....#','....#','.####','....#','....#','#####'),
    '2': ('#####','....#','....#','#####','#....','#....','#####'),
    '1': ('..#..','.##..','..#..','..#..','..#..','..#..','.###.'),
    'listening': ('.###.','#...#','#...#','#...#','.###.'),
    'processing': ('.....','.....','#.#.#','.....','.....'),
    'done': ('.....','....#','#..#.','.##..','.....'),
    'empty': ('.....','.....','.###.','.....','.....'),
    'error': ('.....','.###.','.###.','.###.','.....'),
}
LABELS = {'loading':'Loading local speech model', 'ready':'Ready',
          'preparing':'Get ready · keep quiet while the microphone prepares',
          'opening':'Opening sweep →', 'closing':'Recording ended ←',
          '3':'Keep quiet · 3', '2':'Keep quiet · 2', '1':'Keep quiet · 1',
          'listening':'Listening · speak now', 'processing':'Recognizing speech',
          'done':'Transcription complete', 'empty':'No clear speech signal detected', 'error':'Speech example error'}


def rows(name):
    pattern=PATTERNS[name]
    top=0 if len(pattern)==7 else 1
    result=['.'*13 for _ in range(8)]
    for y,line in enumerate(pattern):result[top+y]='.'*4+line+'.'*4
    return result


class Cues:
    def __init__(self,board=None):
        self.board=board;self.cached=False;self.transition_until=0.

    def render(self,name):
        if self.board is not None:
            from torque import Frame
            # Preload before opening capture, never block the audio drain with
            # animation uploads at the start/end of a recording.
            if not self.cached:
                for cue,(slot,_) in ANIMATED.items():
                    frames,duration,_=animation(cue)
                    self.board.matrix.load(frames,durations=duration)
                    self.board.matrix.cache(slot)
                self.cached=True
            if name in ANIMATED:
                _,_,repeat=animation(name)
                self.board.matrix.play_cached(ANIMATED[name][0],repeat=repeat)
            else:self.board.matrix.draw(Frame.from_rows(rows(name)))

    def wait_transition(self):
        remaining=self.transition_until-time.monotonic()
        if remaining>0:time.sleep(remaining)
        self.transition_until=0.

    def show(self,name,detail='',*,announce=True):
        if name=='processing':self.wait_transition()
        self.render(name)
        self.transition_until=time.monotonic()+SWEEP_SECONDS if name in ('opening','closing') else 0.
        handled=cue(name,detail)
        if announce and not handled:print(LABELS[name]+(': '+detail if detail else ''),flush=True)


def preview():
    print('Offline cue preview; no microphone, model or MCU is opened.\n')
    for name in ('loading','ready','preparing','opening','listening','closing','processing','done','empty','error'):
        print(LABELS[name])
        if name in ANIMATED:
            frames,duration,repeat=animation(name)
            print(f'Animated: {len(frames)} frames at {duration} ms; '+('looping' if repeat==0 else 'once'))
        else:print('\n'.join(rows(name))+'\n')
