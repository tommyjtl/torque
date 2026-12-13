"""Session-owned voice input; only a reviewed draft becomes a normal prompt."""
from pathlib import Path
import select
import sys
import time
from .runtime import process_lease
from .speech.capture import Capture
from .speech.cues import Cues
from .speech.operations import recording,recognized
from .speech.runtime import Worker,validate_runtime
from .terminal import PROMPT
from . import terminal


class VoiceBusy(RuntimeError):pass


def clean_draft(text):
    text=' '.join(''.join(c if c.isprintable() else ' ' for c in text).split())
    if len(text.encode())>32768:raise ValueError('Voice transcript is too long to submit')
    return text


def review(draft):
    """Prefill the normal line editor; Enter is a separate, explicit submission."""
    if terminal.frontend() is not None:
        return terminal.read_input('Review transcript · Enter sends · Ctrl-C discards',draft=draft,kind='review').strip()
    import readline
    print('Edit the transcript · Enter to send · Ctrl-C to discard',flush=True)
    def prefill():readline.insert_text(draft)
    readline.set_startup_hook(prefill)
    try:return input(PROMPT).strip()
    finally:readline.set_startup_hook(None)


class VoiceSession(Cues):
    def __init__(self,connection,state,*,worker_factory=Worker,capture_factory=Capture,clock=time.monotonic):
        super().__init__()
        self.connection=connection;self.epoch=state['epoch']
        self.root=Path(state['workspace'])/'projects/zipformer-cpu'
        self.worker_factory=worker_factory;self.capture_factory=capture_factory;self.clock=clock
        self.worker=None;self.worker_started=0.;self.claimed=False

    def check(self):
        state=self.connection.request('status')
        if state['epoch']!=self.epoch:
            raise RuntimeError('Torque restarted; reopen torque --voice. No draft was submitted.')
        return state

    def claim(self):
        self.check()
        self.connection.request('voice',action='claim',expected_epoch=self.epoch)
        self.claimed=True

    def phase(self,name):
        self.connection.request('voice',action='state',phase=name,expected_epoch=self.epoch)

    def render(self,name):
        self.phase(name)

    def ensure_worker(self):
        # Native worker has a 180s lifetime. Refresh before a bounded recording
        # can cross that deadline; input/model work is not retried after failure.
        if self.worker is not None and (self.worker.process.poll() is not None or self.clock()-self.worker_started>=90):
            self.drop_worker()
        if self.worker is None:
            self.show('loading')
            self.worker=self.worker_factory(self.root,live_lease=False)
            self.worker_started=self.clock()

    def start(self):
        if terminal.frontend() is None:
            import readline  # The enhanced frontend supplies its own editor.
        self.root=validate_runtime(self.root)
        try:
            self.claim();self.ensure_worker();self.ready()
        except BaseException:self.close();raise

    def ready(self):
        self.claim()
        self.phase('ready')

    def collect(self):
        view=terminal.frontend()
        if view and not view.begin_voice():
            raise VoiceBusy('Your typed draft is retained; send or clear it before recording')
        state=self.check()
        if state['active'] or state['pending'] or state['maintenance']:
            raise VoiceBusy('Torque is busy; finish the current turn before recording')
        if state['device'].get('display_mode') in ('user','program'):
            print('The matrix keeps its current drawing/program; follow the voice cues in this terminal.',flush=True)
        self.claim()
        try:
            # Only capture/transcription block activation. An idle warm model
            # holds its release lease, not the managed-program admission lock.
            with process_lease(live=True):
                self.ensure_worker()
                def stop_requested():
                    terminal.check_interrupt()
                    if view:return view.recording_done.is_set()
                    if select.select([sys.stdin],[],[],0)[0]:
                        if sys.stdin.readline()=='':raise EOFError
                        return True
                    return False
                details={'input_boost':3.}
                with self.capture_factory(seconds=30) as mic:
                    class CheckedCapture:
                        def read(self):
                            terminal.check_interrupt()
                            return mic.read()
                    pcm=recording(CheckedCapture(),self,20,stop_requested,details,
                                  **({'progress':terminal.voice_progress} if view else {}))
                if details['stop_reason']=='time-limit':
                    if not terminal.voice_state('limit'):print('20-second speaking limit reached.',flush=True)
                text=recognized(pcm,48000,self.worker,self,details,input_boost=3.,announce=False)
                return clean_draft(text)
        except BaseException:
            self.drop_worker()
            raise

    def before_send(self):
        state=self.check()
        if state['active'] or state['pending'] or state['maintenance']:
            raise VoiceBusy('Torque is busy; your draft is retained for review')
        self.phase('ready')

    def discard(self):
        self.drop_worker()
        # A signal may have interrupted an IPC reply, so discard that stream.
        self.connection.reconnect();self.claimed=False
        self.ready()

    def drop_worker(self):
        worker,self.worker=self.worker,None
        if worker is not None:worker.close()

    def close(self):
        try:self.drop_worker()
        finally:
            if self.claimed:
                try:self.connection.request('voice',action='release',expected_epoch=self.epoch)
                except (RuntimeError,OSError,ValueError):pass
                self.claimed=False
