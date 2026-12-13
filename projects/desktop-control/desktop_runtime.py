"""Scoped local desktop session. No model, shell or production Torque hooks."""
from dataclasses import dataclass,asdict
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import shutil
import stat
import subprocess
import threading
import time
import uuid
import time as perf_time
from backend import Backend,ROOT,environment
from scene import decode,find_page,normalized_points,drawing_patch
from x11_executor import X11


class StaleObservation(RuntimeError):pass
class InputCancelled(RuntimeError):pass


class InputLease:
    """Cooperative owner for observation/input/launch across this prototype."""
    def __init__(self,root=ROOT):self.root=Path(root);self.fd=None
    def __enter__(self):
        folder=self.root/'runtime';folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        fd=os.open(folder/'desktop.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink!=1:raise RuntimeError('Unsafe desktop lease')
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise RuntimeError('Another desktop session owns the input lease') from None
            self.fd=fd;return self
        except BaseException:os.close(fd);raise
    def __exit__(self,*_):
        if self.fd is not None:os.close(self.fd);self.fd=None


@dataclass(frozen=True)
class WindowIdentity:
    window_id:int
    pid:int
    start_tick:str
    boot_id:str


def process_identity(pid):
    fields=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()
    if fields[0]=='Z':raise RuntimeError('Target process is exiting')
    return fields[19],Path('/proc/sys/kernel/random/boot_id').read_text().strip()


@dataclass(frozen=True)
class Observation:
    id:str
    identity:WindowIdentity
    captured_at:float
    window_geometry:tuple
    screen_geometry:tuple
    capture_origin:tuple
    capture_size:tuple
    pointer:tuple
    image_path:str
    image_digest:str
    page:tuple|None
    page_clipped:bool=False

    def public(self):return asdict(self)


class DesktopSession:
    def __init__(self,identity,*,authorize=None,root=ROOT,driver=None,backend=None,
                 decoder=decode,identity_reader=process_identity,clock=time.monotonic,max_age=5.,seconds=600,lease=None,failure_capture=None):
        if not .1<=max_age<=30 or not 1<=seconds<=1200:raise ValueError('Invalid session limits')
        self.identity=identity;self.authorize=authorize or (lambda _kind,_identity:False)
        self.root=Path(root);self.driver=driver;self.backend=backend;self.decoder=decoder
        self.identity_reader=identity_reader;self.clock=clock;self.max_age=max_age;self.seconds=seconds
        self.cancelled=threading.Event();self.current=None;self.frame=None;self.consumed=False
        self.lock_fd=None;self.handlers={};self.owns_driver=driver is None;self.owns_backend=backend is None
        self.external_lease=lease
        self.failure_capture=failure_capture;self.last_capture=None
        self.events=[];self.started=None;self.frames=[];self.lease_acquired=False;self.metrics={}
    def _measure(self,key,callback):
        began=perf_time.perf_counter()
        try:return callback()
        finally:self.metrics[key]=self.metrics.get(key,0.)+(perf_time.perf_counter()-began)*1000

    def __enter__(self):
        directory=self.root/'runtime';directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        if self.external_lease is not None:
            if self.external_lease.fd is None or self.external_lease.root.resolve()!=self.root.resolve():raise RuntimeError('A live matching desktop lease is required')
            self.lock_fd=self.external_lease.fd
        else:self.lock_fd=os.open(directory/'desktop.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            info=os.fstat(self.lock_fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink!=1:
                raise RuntimeError('Unsafe desktop lease file')
            try:fcntl.flock(self.lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise RuntimeError('Another desktop session owns the input lease') from None
            self.lease_acquired=True
            if self.driver is None:
                for key in ('DISPLAY','XAUTHORITY'):os.environ[key]=environment()[key]
                self.driver=X11()
            if self.backend is None:self.backend=Backend().__enter__()
            self.started=self.clock();self._identity_check()
            if threading.current_thread() is threading.main_thread():
                for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
                    self.handlers[sig]=signal.signal(sig,lambda *_:self.cancelled.set())
            return self
        except BaseException:self.close();raise

    def _identity_check(self):
        if self.identity_reader(self.identity.pid)!=(self.identity.start_tick,self.identity.boot_id):
            raise RuntimeError('Target process identity changed; input stopped')

    def _check(self):
        if self.cancelled.is_set():raise InputCancelled('Desktop input cancelled')
        if self.started is not None and self.clock()-self.started>self.seconds:raise InputCancelled('Desktop session expired')
        self._identity_check()

    def _target_geometry(self,expected=None):
        if self.driver.active()!=self.identity.window_id:
            self.cancelled.set();raise InputCancelled('Focused window changed; control handed back')
        geometry=self.driver.geometry(self.identity.window_id)
        if expected is not None and geometry!=expected:raise StaleObservation('Geometry changed before dispatch; observe again')
        return geometry

    def _capture(self,path):
        self._check();geometry=self._target_geometry()
        screen=self.driver.geometry(self.driver.root);pointer=self.driver.pointer()
        self._measure('capture_ms',lambda:self.backend.screenshot(self.identity.window_id,path))
        frame=self._measure('decode_ms',lambda:self.decoder(path))
        self._target_geometry(geometry)
        if self.driver.pointer()[:2]!=pointer[:2]:
            self.cancelled.set();raise InputCancelled('Pointer moved while observing; hand control back to the user')
        x,y,w,h=geometry;sx,sy,sw,sh=screen
        origin=(max(sx,x),max(sy,y));expected=(min(sx+sw,x+w)-origin[0],min(sy+sh,y+h)-origin[1])
        if (frame.width,frame.height)!=expected:raise RuntimeError('Capture pixels do not match verified window/screen geometry')
        return frame,geometry,screen,pointer,origin

    def observe(self,*,paper=False,allow_clipped_paper=False):
        self._check();identity=uuid.uuid4().hex
        self._human_guard()
        folder=self.root/'runtime/frames';folder.mkdir(exist_ok=True,mode=0o700)
        path=folder/(identity+'.png');began=self.clock()
        self.frames.append(path)
        while len(self.frames)>4:self.frames.pop(0).unlink(missing_ok=True)
        frame,geometry,screen,pointer,origin=self._capture(path)
        self.last_capture=path
        if self.driver.expected_pointer is None:self.driver.expected_pointer=pointer[:2]
        page=self._measure('paper_ms',lambda:find_page(frame,allow_clipped=allow_clipped_paper)) if paper else None
        clipped=bool(page and (page[0]==0 or page[1]==0 or page[0]+page[2]==frame.width or page[1]+page[3]==frame.height))
        self.current=Observation(identity,self.identity,began,tuple(geometry),tuple(screen),tuple(origin),
            (frame.width,frame.height),tuple(pointer),str(path),frame.digest,page,clipped)
        self.frame=frame;self.consumed=False
        self.events.append({'event':'observe','observation_id':identity,'paper_found':page is not None})
        return self.current

    def _human_guard(self):
        self._check()
        x,y,mask=self.driver.pointer();expected=self.driver.expected_pointer
        if expected is not None and (abs(x-expected[0])>2 or abs(y-expected[1])>2):
            self.cancelled.set();raise InputCancelled('Pointer changed outside the executor; input stopped')
        allowed_button=256 if self.driver.held else 0
        if mask&0x1f00!=allowed_button:
            self.cancelled.set();raise InputCancelled('Mouse-button state changed outside the executor')
        if self.driver.pressed_keys()-set(self.driver.keys):
            self.cancelled.set();raise InputCancelled('Keyboard input detected; input stopped')

    def _preflight(self,observation_id,kind):
        self._check()
        if not self.authorize(kind,self.identity):raise PermissionError('Desktop input is not authorized for this operation/window')
        observation=self.current
        if observation is None or observation.id!=observation_id or self.consumed:raise StaleObservation('Observation is unknown or already used')
        if self.clock()-observation.captured_at>self.max_age:raise StaleObservation('Observation expired; observe again')
        self._target_geometry(observation.window_geometry)
        self.driver.expected_pointer=observation.pointer[:2];self._human_guard()
        path=self.root/'runtime/frames/preflight.png'
        current,geometry,screen,pointer,origin=self._capture(path)
        if geometry!=observation.window_geometry or screen!=observation.screen_geometry or current.digest!=observation.image_digest:
            raise StaleObservation('Rendered UI changed; observe again before dispatch')
        if self.clock()-observation.captured_at>self.max_age:raise StaleObservation('Observation expired during preflight')
        self._human_guard()
        return observation,screen,origin

    def execute_semantic(self,observation_id,kind,dispatch):
        """Trusted headless adapter callback, under the same single-use image guard."""
        if kind not in ('element_click','element_type') or not callable(dispatch):raise ValueError('Unknown semantic action')
        self._preflight(observation_id,kind)
        self.consumed=True;began=perf_time.perf_counter()
        try:
            result=dispatch()
            self._human_guard()
            self.events.append({'event':'action','kind':kind,'status':'dispatched'})
            return {**result,'observation_consumed':True,'requires_new_observation':True}
        except BaseException:
            self.events.append({'event':'action','kind':kind,'status':'interrupted','effects_may_have_occurred':True})
            raise
        finally:
            self.driver.release();self.metrics['input_ms']=self.metrics.get('input_ms',0.)+(perf_time.perf_counter()-began)*1000

    def execute(self,observation_id,action):
        self._check()
        if not isinstance(action,dict) or action.get('kind') not in ('click','draw_path','hotkey','type_text','terminal_command','fit_window','close_window'):
            raise ValueError('Unknown typed desktop action')
        kind=action['kind'];allowed={'click':{'kind','point','modifiers'},'draw_path':{'kind','points','duration','region'},
            'hotkey':{'kind','keys'},'type_text':{'kind','text'},'terminal_command':{'kind','command'},'fit_window':{'kind'},'close_window':{'kind'}}[kind]
        if set(action)-allowed:raise ValueError('Unknown action fields')
        observation,screen,origin=self._preflight(observation_id,kind)
        if kind=='draw_path':
            coordinate_frame=action.get('region','page')
            region=(0,0,*observation.capture_size) if coordinate_frame=='capture' else observation.page
            if coordinate_frame not in ('page','capture','visible_paper') or region is None:raise ValueError('A verified coordinate region is required')
            if coordinate_frame=='page' and observation.page_clipped:raise ValueError('The full page is clipped; explicitly select the visible-paper frame')
            if coordinate_frame=='visible_paper':region=drawing_patch(region)
            points=normalized_points(region,action.get('points',[]));points=[(x+origin[0],y+origin[1]) for x,y in points]
            duration=action.get('duration',1.)
            if type(duration) not in (int,float) or not .05<=duration<=5:raise ValueError('Path duration must be 0.05..5 seconds')
        elif kind=='click':
            point=action.get('point',[])
            points=normalized_points((0,0,*observation.capture_size),[point,point]);x,y=points[0];point=(x+origin[0],y+origin[1])
        elif kind=='hotkey':
            if not isinstance(action.get('keys'),list) or not 1<=len(action['keys'])<=4 or any(not isinstance(k,str) for k in action['keys']):raise ValueError('Invalid key chord')
        elif kind=='type_text' and (not isinstance(action.get('text'),str) or not 0<len(action['text'])<=160 or any(not 32<=ord(ch)<=126 for ch in action['text'])):
            raise ValueError('Text adapter accepts only bounded printable ASCII without Enter')
        elif kind=='terminal_command' and (not isinstance(action.get('command'),str) or not 0<len(action['command'])<=160 or any(not 32<=ord(ch)<=126 for ch in action['command'])):
            raise ValueError('Terminal command must be 1..160 printable ASCII characters')
        self.consumed=True;began=self.clock();input_began=perf_time.perf_counter()
        try:
            if kind=='draw_path':result=self.driver.draw(self.identity.window_id,points,duration,guard=self._human_guard)
            elif kind=='click':result=self.driver.click(self.identity.window_id,*point,modifiers=action.get('modifiers',()),guard=self._human_guard)
            elif kind=='hotkey':result=self.driver.hotkey(self.identity.window_id,action['keys'],guard=self._human_guard)
            elif kind=='type_text':result=self.driver.type_text(self.identity.window_id,action['text'],guard=self._human_guard)
            elif kind=='terminal_command':
                # One authorized operation: clear the prompt line, type, then
                # submit. If typing is interrupted, Enter is never sent.
                for stage in ('clear','type','submit'):
                    self._target_geometry(observation.window_geometry);self._human_guard()
                    if stage=='type':self.driver.type_text(self.identity.window_id,action['command'],guard=self._human_guard)
                    else:self.driver.hotkey(self.identity.window_id,['Control_L','u'] if stage=='clear' else ['Return'],guard=self._human_guard)
                result={'terminal_command_dispatched':True,'command_success_verified':False}
            else:
                tool=str(self.root/'vendor/debian/root/usr/bin/wmctrl');target=hex(self.identity.window_id)
                if kind=='fit_window':
                    subprocess.run([tool,'-ir',target,'-e',f'0,0,0,{screen[2]},{screen[3]-32}'],env=environment(),check=True,timeout=3)
                    command=[tool,'-ir',target,'-b','add,maximized_vert,maximized_horz']
                else:command=[tool,'-ic',target]
                subprocess.run(command,env=environment(),check=True,timeout=3)
                result={'window_request_dispatched':kind,'verified':False}
            self.events.append({'event':'action','kind':kind,'status':'dispatched','elapsed_ms':round((self.clock()-began)*1000,2)})
            return {**result,'observation_consumed':True,'requires_new_observation':True}
        except BaseException:
            self.events.append({'event':'action','kind':kind,'status':'interrupted','effects_may_have_occurred':True})
            raise
        finally:
            self.driver.release();self.metrics['input_ms']=self.metrics.get('input_ms',0.)+(perf_time.perf_counter()-input_began)*1000

    def cancel(self):self.cancelled.set()

    def close(self):
        self.cancelled.set()
        try:
            if self.driver and self.lease_acquired:
                self.driver.release()
                if self.owns_driver:self.driver.close()
        finally:
            try:
                if self.backend and self.owns_backend:self.backend.__exit__()
            finally:
                for sig,handler in self.handlers.items():signal.signal(sig,handler)
                self.handlers={}
                if self.lock_fd is not None and self.external_lease is None:os.close(self.lock_fd)
                self.lock_fd=None
                self.lease_acquired=False
                for path in self.frames:path.unlink(missing_ok=True)
                (self.root/'runtime/frames/preflight.png').unlink(missing_ok=True)

    def __exit__(self,exc_type=None,*_):
        try:
            if exc_type and self.failure_capture and self.last_capture and self.last_capture.exists():
                target=Path(self.failure_capture);target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                shutil.copy2(self.last_capture,target)
        finally:self.close()
