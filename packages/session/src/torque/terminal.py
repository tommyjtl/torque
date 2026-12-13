"""Small terminal accents and a single transient spinner; plain output stays plain."""
import os
import shutil
import sys
import threading
import time
import unicodedata
from contextlib import contextmanager

PURPLE='\x1b[38;5;141m'
RESET='\x1b[0m'
PROMPT='> '
_local=threading.local()


def frontend():return getattr(_local,'frontend',None)


@contextmanager
def presentation(value):
    previous=frontend();_local.frontend=value
    try:yield
    finally:_local.frontend=previous


def read_input(prompt='',*,draft=None,kind='chat'):
    view=frontend()
    return view.read_input(prompt,draft=draft,kind=kind) if view else input(prompt)


def check_interrupt():
    view=frontend()
    if view:view.check_interrupt()


def assistant_delta(text):
    view=frontend()
    if view:view.send('assistant',text)
    return view is not None


def trace(snapshot):
    view=frontend()
    if view:view.send('trace',snapshot)


def turn_finished():
    view=frontend()
    if view:view.send('turn-finished')


def approval_action(value):
    view=frontend()
    if view:view.send('approval-action',value)
    return view is not None


def choose_model(result):
    return frontend().choose_model(result)


def model_changed(identifier):
    view=frontend()
    if view:view.send('model-changed',identifier)


def cue(name,detail=''):
    view=frontend()
    if view:view.send('cue',(name,detail))
    return view is not None


def voice_state(name,detail=''):
    view=frontend()
    if view:view.send('voice-state',(name,detail))
    return view is not None


def voice_progress(value):
    view=frontend()
    if view:view.voice_progress(value)


def tty(stream):
    try:return bool(stream.isatty())
    except (AttributeError,OSError,ValueError):return False


def capable(stream):
    return tty(stream) and os.environ.get('TERM','')!='dumb'


def purple(text,stream=None):
    if frontend() is not None:return text
    stream=sys.stdout if stream is None else stream
    return PURPLE+text+RESET if capable(stream) and 'NO_COLOR' not in os.environ else text


def brand(model):return purple('Torque · '+model)
def label(name):return purple(name+':')


def display_width(text):
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in ('W','F') else 1 for c in text)


def truncate(text,budget):
    result=[];used=0
    for char in text:
        width=display_width(char)
        if used+width>budget:break
        result.append(char);used+=width
    return ''.join(result)


class Spinner:
    """Draw at 8 Hz independently of blocking work; callers pause before output."""
    def __new__(cls,*args,**kwargs):
        view=frontend()
        return view.spinner(*args,**kwargs) if view else super().__new__(cls)

    def __init__(self,text='Working',*,stream=None,enabled=None,active=True,clock=time.monotonic,width=None):
        self.stream=sys.stderr if stream is None else stream
        self.enabled=(capable(self.stream) and capable(sys.stdout)) if enabled is None else enabled
        self.text=' '.join(''.join(c if c.isprintable() else ' ' for c in text).split())[:120]
        self.clock=clock;self.width=width or (lambda:shutil.get_terminal_size((80,24)).columns)
        self.active=active;self.closed=False;self.visible=False;self.step=0
        self.lock=threading.RLock();self.stop_event=threading.Event();self.thread=None
        self.started=0.
        self.frames='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
        try:self.frames.encode(getattr(self.stream,'encoding',None) or 'utf-8')
        except (UnicodeError,LookupError):self.frames='|/-\\'

    def write(self,value):
        try:self.stream.write(value);self.stream.flush()
        except (OSError,ValueError):
            self.enabled=False;self.stop_event.set()

    def clear(self):
        if self.visible:self.write('\r\x1b[2K');self.visible=False

    def tick(self):
        with self.lock:
            if not self.enabled or not self.active or self.closed:return
            budget=max(0,self.width()-1)
            if not budget:self.clear();return
            glyph=self.frames[self.step%len(self.frames)];self.step+=1
            elapsed=max(0,int(self.clock()-self.started))
            separator=' · ' if len(self.frames)>4 else ' - '
            suffix=separator+str(elapsed)+'s'
            room=budget-display_width(glyph)-1-display_width(suffix)
            plain=(glyph+' '+truncate(self.text,room)+suffix if room>=1 else truncate(glyph+' '+str(elapsed)+'s',budget))
            self.write('\r\x1b[2K'+purple(glyph,self.stream)+plain[len(glyph):])
            self.visible=True

    def loop(self):
        while not self.stop_event.wait(.125):self.tick()

    def pause(self):
        with self.lock:self.active=False;self.clear()

    def resume(self,*,new_line=False):
        with self.lock:
            if self.closed:return
            if new_line and self.enabled:self.write('\n')
            was_active=self.active
            self.active=True
        if not was_active:self.tick()

    def __enter__(self):
        self.started=self.clock()
        if self.enabled:
            self.tick();self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()
        return self

    def close(self):
        self.stop_event.set()
        with self.lock:self.active=False;self.closed=True;self.clear()
        if self.thread is not None:self.thread.join(timeout=1)

    def __exit__(self,*_):self.close()
