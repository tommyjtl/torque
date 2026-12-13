"""Explicit spoken self-close requests, with correction time and goodbye playout.

Only this overlay's lifecycle is affected. Transcript fragments stay in memory;
assistant text, desktop labels and arbitrary model output cannot authorize exit.
"""
import re
import threading
import unicodedata


def normalized(value):
    value=unicodedata.normalize('NFKC',value).casefold().replace('’',"'")
    return re.sub(r"[^a-z0-9']+",' ',value).strip()


APP=r"(?:torque(?: (?:desktop|desk top|voice))?|(?:this|the) (?:app|program)|(?:this|the) (?:desktop|voice) app)"
ACTION=rf"(?:close {APP}|(?:quit|exit)(?: {APP})?|(?:say )?(?:goodbye|bye)(?: for now)? (?:and|then) (?:quit|exit|close)(?: {APP})?)"
PREFIX=r"(?:(?:hey|okay|ok|alright|well|so|um|uh|now|please|actually|torque) )*(?:(?:can|could|would|will) you )?(?:please )?"
SUFFIX=r"(?: (?:now|please|thanks|thank you|for now|goodbye|bye|(?:and|then) (?:say )?(?:goodbye|bye)(?: for now)?))*"
REQUEST=re.compile(rf"{PREFIX}{ACTION}{SUFFIX}")
CANCEL=re.compile(r"\b(?:don't|do not|never mind|nevermind|cancel|keep (?:it|the app|this app|torque(?: desktop)?) open|stay open|wait)\b")
FAREWELL=re.compile(r"\b(?:goodbye|bye|see you|take care|catch you|later)\b")
GOODBYE='The user explicitly asked to close Torque Desktop. Say one very short, casual goodbye now, then stay quiet. No question or offer to help. The application will close itself after your audio finishes.'


def close_intent(value):
    # Quoted examples and ordinary statements/questions about closing are not
    # commands. Full matching avoids triggering on an earlier phrase in a story.
    if any(mark in value for mark in ('"','“','”','‘')):return False
    return bool(REQUEST.fullmatch(normalized(value)))


class VoiceExit:
    """Shared between the API thread and GUI; no audio or GUI calls here."""
    def __init__(self):
        self.lock=threading.Lock();self.reset()
    def reset(self):
        with self.lock:
            self.input='';self.last_input=None;self.input_end=None;self.new_turn=False
            self.requested=None;self.output='';self.last_output=None;self.cancelled=False
            self.target='overlay'
    def observe(self,event,now):
        kind=event.get('type');delta=event.get('delta')
        if not isinstance(delta,str) or not delta:return
        with self.lock:
            if kind=='session.input_transcript.delta':
                start=event.get('start_ms');end=event.get('end_ms')
                gap=(isinstance(start,(int,float)) and isinstance(self.input_end,(int,float)) and start-self.input_end>1400)
                if self.last_input is None or now-self.last_input>1.6 or gap or (self.new_turn and now-self.last_input>=.9):self.input=''
                self.input=(self.input+delta)[-512:];self.last_input=now;self.input_end=end;self.new_turn=False
                if self.requested is not None and CANCEL.search(normalized(self.input)):
                    self.requested=None;self.output='';self.cancelled=True
            elif kind=='session.output_transcript.delta':
                self.new_turn=True
                if self.requested is not None:self.output=(self.output+delta)[-512:];self.last_output=now
    def take_request(self,now):
        with self.lock:
            if self.requested is not None or self.last_input is None or now-self.last_input<.9:return False
            if not close_intent(self.input):return False
            self.input='';self.requested=now;self.output='';self.last_output=None;self.cancelled=False
            return True
    def take_cancelled(self):
        with self.lock:
            value=self.cancelled;self.cancelled=False;return value
    def pending(self):
        with self.lock:return self.requested is not None
    def request_goodbye(self,target,now):
        if target not in ('session','overlay'):raise ValueError('Unknown voice lifecycle target')
        with self.lock:
            self.requested=now;self.last_input=now;self.output='';self.last_output=None;self.cancelled=False;self.target=target
    def close_app(self):
        with self.lock:return getattr(self,'target','overlay')=='overlay'
    def ready(self,state,now):
        with self.lock:
            if self.requested is None:return False
            # A network/voice failure must not leave an explicitly closed app
            # hanging forever. This deadline never initiates another session.
            if now-self.requested>=15:return True
            until=state.get('speaking_until',0.)
            return bool(FAREWELL.search(normalized(self.output)) and self.last_output is not None
                and isinstance(until,(int,float)) and until>self.requested
                and now>=until+.8 and now-self.last_output>=.8
                and not state.get('speech_active') and now-self.last_input>=.9)
