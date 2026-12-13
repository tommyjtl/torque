"""Fixed local speech status panel; no capture, inference or daemon requests."""
import time
from prompt_toolkit.formatted_text import FormattedText
from .activity import FRAMES
from .tui_format import wrapped

CAPTURE_PHASES={'loading','preparing','opening','listening','closing','recognizing'}
PAUSED_PHASES={'paused','empty','voice-error'}


class VoiceView:
    def voice_panel_phase(self):
        if self.kind in ('approval','choice','models'):return None
        if self.kind=='review':return 'review'
        return self.phase if self.voice_enabled and self.phase in CAPTURE_PHASES|PAUSED_PHASES else None

    def voice_panel_height(self):
        phase=self.voice_panel_phase()
        return 2 if phase in ('listening','opening','closing') else 1 if phase else 0

    def voice_panel(self):
        phase=self.voice_panel_phase()
        if not phase:return FormattedText([])
        elapsed=max(0.,time.monotonic()-self.started)
        glyph=FRAMES[int(elapsed*8)%len(FRAMES)]
        titles={'loading':f'{glyph} Loading local speech model',
            'preparing':'Microphone preparing · keep quiet',
            'opening':'Opening sweep → · get ready',
            'listening':f'Speak now · {min(self.voice_elapsed,self.voice_limit):.0f}s / {self.voice_limit:g}s',
            'closing':'Recording ended ←',
            'recognizing':f'{glyph} Recognizing local speech · {int(elapsed)}s',
            'review':'Review transcript · edit before sending',
            'paused':'Voice paused'+(' · '+self.voice_detail if self.voice_detail else ''),
            'empty':'No clear speech detected · try again',
            'voice-error':'Voice input failed · '+('Enter retries' if self.voice_available else 'reopen --voice to retry')}
        title=titles[phase]
        if self.voice_stop_reason=='time-limit' and phase in ('closing','recognizing','review'):
            title+=' · speaking limit reached'
        width=max(1,self.app.output.get_size().columns-2)
        parts=[('class:warning' if phase=='voice-error' else 'class:accent',' '+wrapped(title,width)[0])]
        if phase=='listening':
            size=max(4,min(16,width-22));filled=max(0,min(size,round(self.voice_level['fraction']*size)))
            clipped=self.voice_level['clipped']
            parts += [('', '\n '),('class:muted','Mic '),
                ('class:warning' if clipped else 'class:accent','█'*filled),
                ('class:muted','░'*(size-filled)),
                ('class:warning' if clipped else 'class:muted',' CLIPPING' if clipped else ' input level')]
        elif phase in ('opening','closing'):
            position=round(min(1.,elapsed/.64)*16)-2
            if phase=='closing':position=12-position
            sweep=''.join('█' if i==position else '▓' if abs(i-position)==1 else '░' if abs(i-position)==2 else '·' for i in range(13))
            parts += [('', '\n '),('class:accent',sweep),('class:muted',' matrix cue')]
        return FormattedText(parts)
