"""Mac orchestrator: vision planning here, scoped local execution on the UNO Q."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import select
import shlex
import subprocess
import tempfile
import time
import uuid
from planner import Planner,PlannerError,credential,MODEL

ROOT=Path(__file__).resolve().parent
REMOTE='/home/arduino/torque/projects/desktop-control/model_worker.py'


class Transport:
    def __init__(self):self.process=None;self.errors=None;self.buffer=bytearray()
    def __enter__(self):
        # Explicit allowlist: provider credentials never enter the child env.
        env={k:os.environ[k] for k in ('HOME','PATH','LANG','SSH_AUTH_SOCK') if k in os.environ}
        self.errors=tempfile.TemporaryFile()
        self.process=subprocess.Popen(['/usr/bin/ssh','-o','BatchMode=yes','-o','ConnectTimeout=6',
            '-o','ServerAliveInterval=3','-o','ServerAliveCountMax=2','arduino@192.168.1.141',
            shlex.join(['/usr/bin/python3',REMOTE,'--execute'])],env=env,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=self.errors,bufsize=0)
        return self
    def receive(self,seconds=30):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            if b'\n' in self.buffer:
                raw,_,rest=self.buffer.partition(b'\n');self.buffer=bytearray(rest);return json.loads(raw)
            if not select.select([self.process.stdout],[],[],.1)[0]:continue
            raw=os.read(self.process.stdout.fileno(),65536)
            if not raw:raise RuntimeError('Desktop worker ended before replying')
            self.buffer.extend(raw)
            if len(self.buffer)>4*1024*1024:raise RuntimeError('Worker frame exceeds transport limit')
        raise TimeoutError('Desktop worker response timed out')
    def send(self,value):
        self.process.stdin.write((json.dumps(value,separators=(',',':'))+'\n').encode())
    def __exit__(self,*_):
        if self.process:
            try:
                if self.process.poll() is None:self.send({'op':'cancel'})
            except (BrokenPipeError,OSError):pass
            self.process.stdin.close()
            try:self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
            self.process.stdout.close()
        if self.errors:self.errors.close()


def run(task,key_path):
    planner=Planner(credential(key_path));identifier=uuid.uuid4().hex
    folder=ROOT/'evidence'/('planner-'+identifier);folder.mkdir(parents=True,mode=0o700)
    began=time.monotonic();history=[]
    report={'trial_id':identifier,'model':MODEL,'task':task,'status':'started','decisions':[],
            'provider_credential_on_board':False,'manual_coordinate_selection':False,'scripted_vertices':False}
    try:
        with Transport() as transport:
            state=transport.receive()
            for step in range(8):
                if state.get('type')!='observation':raise RuntimeError('Desktop worker stopped: '+str(state.get('reason',state.get('type'))))
                if time.monotonic()-began>165:raise TimeoutError('Trial planning deadline expired')
                if state.get('image_base64'):
                    raw=base64.b64decode(state['image_base64'],validate=True)
                    if hashlib.sha256(raw).hexdigest()!=state['image_sha256']:raise RuntimeError('Captured image hash differs')
                    path=folder/f'step-{step}.png';path.write_bytes(raw);path.chmod(0o600)
                value=planner.choose(task,state,history)
                if value['observation_id']!=state['observation_id']:raise PlannerError('Planner used a different observation ID; no action sent')
                report['decisions'].append(value)
                print(f"{step+1}. {value['kind']} · {planner.metrics[-1]['elapsed_ms']/1000:.2f}s",flush=True)
                transport.send(value);state=transport.receive()
                history.append({'kind':value['kind'],'points':value['points'],'result':state.get('last_result'),
                                'saved':state.get('saved'),'phase':state.get('phase')})
                if state['type']=='finished':
                    raw=base64.b64decode(state['artifact_base64'],validate=True)
                    if len(raw)>1024*1024 or hashlib.sha256(raw).hexdigest()!=state['artifact_sha256']:raise RuntimeError('Saved artifact transport differs')
                    (folder/'triangle.png').write_bytes(raw)
                    image=base64.b64decode(state['result_image_base64'],validate=True)
                    if len(image)>2*1024*1024:raise RuntimeError('Result image exceeds transport budget')
                    (folder/'result.png').write_bytes(image)
                    report.update({k:v for k,v in state.items() if k not in ('artifact_base64','result_image_base64','type')})
                    report['status']='passed';report['artifact']=str(folder/'triangle.png');return report
                if state['type'] in ('aborted','stopped'):raise RuntimeError('Desktop worker stopped: '+str(state.get('reason')))
            raise RuntimeError('Trial action budget exhausted; no automatic retry')
    except BaseException as error:
        report['status']='cancelled' if isinstance(error,KeyboardInterrupt) else 'failed'
        report['error_type']=type(error).__name__;report['error']=str(error).replace(planner.key,'[REDACTED]')[:300]
        raise
    finally:
        report['elapsed_seconds']=round(time.monotonic()-began,3);report['model_calls']=planner.calls;report['model_metrics']=planner.metrics
        path=folder/'report.json';path.write_text(json.dumps(report,indent=2)+'\n');path.chmod(0o600)
        print(json.dumps({'status':report['status'],'model_calls':planner.calls,'elapsed_seconds':report['elapsed_seconds'],'report':str(path)}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--task',default='Open rgbPaint, draw a centered triangle, and save it.')
    parser.add_argument('--credential-file',type=Path,default=Path.home()/'.config/torque/local-preview.env.local')
    args=parser.parse_args()
    if not args.execute:parser.error('Use --execute to authorize scoped GUI input and Modular screenshot planning')
    try:run(args.task,args.credential_file)
    except Exception as error:
        print('Trial stopped: '+type(error).__name__+'. See the private report for the bounded failure reason.',file=__import__('sys').stderr);return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
