"""Local bounded desktop worker, transported over SSH STDIO; no provider key."""
import argparse
import base64
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import select
import sys
import time
import uuid
import subprocess
from backend import Backend,ROOT
from desktop_runtime import DesktopSession,InputLease,StaleObservation,InputCancelled,WindowIdentity,process_identity
from inkscape_workflow import wait_window
from launch_rgbpaint import launch
from registry import AppRegistry
from scene import decode
from task_policy import PaintTaskPolicy


def torque_idle():
    state=json.loads(subprocess.check_output(['/usr/local/bin/torque','status','--json'],text=True,timeout=5))
    if state['active'] or state['pending'] or state.get('maintenance') or state['device'].get('owner'):
        raise InputCancelled('Torque is busy; desktop control stopped')
    return {'epoch':state['epoch'],'release_id':state['release_id'],'ready':state['device']['ready']}


class PaintWorker:
    def __init__(self,authorized=False):
        self.policy=PaintTaskPolicy(authorized);self.stack=ExitStack();self.desktop=None
        self.identifier=uuid.uuid4().hex;self.folder=ROOT/'evidence'/('model-'+self.identifier)
        self.current=None;self.owner=None;self.verification=None;self.backend=None
        self.started=time.monotonic();self.commands=[];self.frame_count=0;self.closed=False

    def __enter__(self):
        if not self.policy.authorized:raise PermissionError('Use --execute for the bounded task grant')
        self.preflight=torque_idle();self.folder.mkdir(parents=True,mode=0o700)
        try:
            self.lease=self.stack.enter_context(InputLease(ROOT));self.backend=self.stack.enter_context(Backend())
            registry=AppRegistry();registry.scan();registry.save(ROOT/'runtime/app-registry.json')
            app=registry.resolve('project:rgbpaint')
            self.apps=[{k:app[k] for k in ('id','name','version','available','launch_kind')}]
            return self
        except BaseException:self.stack.close();raise

    def checkpoint(self):
        if time.monotonic()-self.started>180:raise InputCancelled('The desktop task deadline expired')
        if self.desktop:
            self.desktop._human_guard();self.desktop._target_geometry()

    def state(self):
        self.checkpoint();self.frame_count+=1
        state={'type':'observation','run_id':self.identifier,'apps':self.apps,
               'phase':'choose_app' if not self.desktop else 'paint',
               'paint_selected':self.policy.paint_selected,'drawn':self.policy.path is not None,
               'saved':self.policy.saved,'verification':self.verification,
               'accepted_actions':self.policy.accepted,'max_actions':8}
        if self.desktop:
            observation=self.desktop.observe(paper=True)
            if observation.page[2:]!=(360,240) or observation.page_clipped:
                raise RuntimeError('The complete 100% task canvas is not visible')
            raw=Path(observation.image_path).read_bytes()
            if len(raw)>2*1024*1024:raise RuntimeError('Captured window exceeds transport budget')
            state.update({'observation_id':observation.id,'capture_size':observation.capture_size,
                          'canvas':observation.page,'image_base64':base64.b64encode(raw).decode(),
                          'image_sha256':hashlib.sha256(raw).hexdigest()})
        else:state['observation_id']=uuid.uuid4().hex
        self.current=state
        return state

    def act(self,value):
        self.checkpoint();self.policy.check(value)
        if not self.current or value['observation_id']!=self.current['observation_id']:
            raise StaleObservation('Decision refers to an unknown observation; replan')
        kind=value['kind'];torque_idle();result={}
        if kind=='abort':
            self.policy.commit(value);return {'type':'aborted','run_id':self.identifier,'reason':'Planner handed control back'}
        if kind=='launch_app':
            self.owner=launch(self.identifier);target=wait_window(self.backend,self.owner['pid'])
            identity=WindowIdentity(target['window_id'],self.owner['pid'],self.owner['start_tick'],self.owner['boot_id'])
            allowed={'hotkey','draw_path','fit_window','close_window'}
            self.desktop=self.stack.enter_context(DesktopSession(identity,
                authorize=lambda operation,window:operation in allowed and window==identity,
                lease=self.lease,backend=self.backend,max_age=30.,seconds=180.,failure_capture=self.folder/'failure.png'))
            observation=self.desktop.observe()
            self.desktop.execute(observation.id,{'kind':'fit_window'});time.sleep(.4)
            result={'app_opened':True}
        elif kind=='select_paint':
            result=self.desktop.execute(value['observation_id'],{'kind':'hotkey','keys':['p']})
        elif kind=='draw_path':
            result=self.desktop.execute(value['observation_id'],{'kind':'draw_path','region':'page',
                'points':value['points'],'duration':value['duration']})
        elif kind=='save_document':
            result=self.desktop.execute(value['observation_id'],{'kind':'hotkey','keys':['Control_L','s']})
            deadline=time.monotonic()+3
            from task_policy import verify_triangle
            while True:
                try:self.verification=verify_triangle(decode(self.owner['input_png']),self.policy.path);break
                except RuntimeError:
                    if time.monotonic()>deadline:raise
                    time.sleep(.1)
            result={**result,'saved_pixels_verified':True}
        elif kind=='finish':
            # Verification reads only the fresh known fixture, never a model path.
            from task_policy import verify_triangle
            self.verification=verify_triangle(decode(self.owner['input_png']),self.policy.path)
            artifact=Path(self.owner['input_png']).read_bytes()
            (self.folder/'triangle.png').write_bytes(artifact)
            image=Path(self.desktop.current.image_path).read_bytes()
            (self.folder/'result.png').write_bytes(image)
            self.desktop.execute(value['observation_id'],{'kind':'close_window'})
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                try:process_identity(self.owner['pid'])
                except (FileNotFoundError,RuntimeError):self.closed=True;break
                time.sleep(.1)
            if not self.closed:raise RuntimeError('Saved app remains open; no forced close issued')
            self.policy.commit(value);self.commands.append({'kind':kind,'result':{'closed':True}})
            return {'type':'finished','run_id':self.identifier,'verification':self.verification,'closed':True,
                    'artifact_base64':base64.b64encode(artifact).decode(),'artifact_sha256':hashlib.sha256(artifact).hexdigest(),
                    'result_image_base64':base64.b64encode(image).decode(),'actions':self.commands,
                    'input_released':not self.desktop.driver.held and not self.desktop.driver.keys,
                    'preflight':self.preflight,'postflight':torque_idle()}
        self.policy.commit(value);self.commands.append({'kind':kind,'result':result})
        state=self.state();state['last_result']=result;return state

    def __exit__(self,exc_type=None,*_):
        try:
            if self.desktop and exc_type and self.desktop.last_capture and self.desktop.last_capture.exists():
                (self.folder/'failure.png').write_bytes(self.desktop.last_capture.read_bytes())
            if self.folder.exists():
                report={'run_id':self.identifier,'accepted_actions':self.commands,'closed':self.closed,
                        'saved_verification':self.verification,'elapsed_seconds':round(time.monotonic()-self.started,3),
                        'outcome':'failed' if exc_type else 'finished' if self.closed else 'handoff',
                        'audit':self.desktop.events if self.desktop else []}
                (self.folder/'worker-report.json').write_text(json.dumps(report,indent=2)+'\n')
        finally:self.stack.close()


def send(value):
    raw=json.dumps(value,separators=(',',':'))
    if len(raw)>4*1024*1024:raise RuntimeError('Worker result exceeds transport budget')
    print(raw,flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');args=parser.parse_args()
    try:
        with PaintWorker(args.execute) as worker:
            send(worker.state());pending=bytearray();last=time.monotonic()
            while True:
                worker.checkpoint()
                if time.monotonic()-last>35:raise InputCancelled('Planner transport became idle; input released')
                if not select.select([sys.stdin.buffer],[],[],.15)[0]:continue
                raw=os.read(sys.stdin.fileno(),65536)
                if not raw:raise InputCancelled('Planner disconnected; input released')
                pending.extend(raw)
                if len(pending)>32768:raise ValueError('Decision transport exceeds the budget')
                if b'\n' not in pending:continue
                raw,_,pending=pending.partition(b'\n');pending=bytearray(pending);last=time.monotonic()
                value=json.loads(raw)
                if isinstance(value,dict) and value=={'op':'cancel'}:raise InputCancelled('Planner requested cancellation')
                try:state=worker.act(value)
                except StaleObservation:
                    state=worker.state();state['last_result']={'stale':True,'input_dispatched':False,'requires_replan':True}
                send(state)
                if state['type'] in ('finished','aborted'):return 0
    except BaseException as error:
        # Do not serialize provider data, environment or arbitrary exceptions.
        send({'type':'stopped','error_type':type(error).__name__,
              'reason':str(error)[:240] if isinstance(error,(RuntimeError,ValueError,PermissionError)) else 'Worker stopped',
              'input_released':True});return 1


if __name__=='__main__':raise SystemExit(main())
