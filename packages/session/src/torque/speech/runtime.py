"""Pinned CPU worker adapter; audio and transcripts are not written to files."""
import hashlib
import json
import math
import os
from pathlib import Path
import select
import struct
import subprocess
import tempfile
import time
from ..terminal import check_interrupt

WORKER_SHA256='2a477dfdcadfc1e42642ce6e37db438e61cf8a193c7a8db1baf98ce2397e96c4'


def boost_sample(value,factor):
    value*=factor
    if factor==1 or abs(value)<=.8:return value
    return math.copysign(.8+.19*math.tanh((abs(value)-.8)/.19),value)


def validate_runtime(root):
    root=Path(root).expanduser().resolve()
    lock=json.loads((Path(__file__).parent/'model-lock.json').read_text())
    paths={root/'runtime/zipformer-live-worker':WORKER_SHA256}
    paths.update({root/'models'/name:info['sha256'] for name,info in lock['files'].items()})
    for path,expected in paths.items():
        if not path.is_file():
            raise RuntimeError('Local speech assets are missing. Use --runtime-dir with the prepared CPU Zipformer folder.')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise RuntimeError('Local speech asset differs from the tested version: '+path.name)
    if not os.access(root/'runtime/zipformer-live-worker',os.X_OK):
        raise RuntimeError('The local speech worker is not executable')
    return root


class Worker:
    def __init__(self,root,*,live_lease=True):
        from torque.runtime import process_lease
        self.process=None;self.log=tempfile.TemporaryFile();self.buffer=bytearray()
        env={k:v for k,v in os.environ.items() if not k.endswith(('_API_KEY','_TOKEN','_SECRET','_PASSWORD'))
             and k not in ('LD_LIBRARY_PATH','VULKAN_SDK')}
        env.update(TORQUE_NCNN_PROFILE='0',OMP_NUM_THREADS='4')
        try:
            with process_lease(live=live_lease) as descriptors:
                self.process=subprocess.Popen([str(root/'runtime/zipformer-live-worker'),str(root/'models'),'greedy_search'],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,bufsize=0,env=env,pass_fds=descriptors)
            ready=self.receive(20)
            if not ready.get('ready') or ready.get('execution_device')!='cpu' or ready.get('decoder')!='greedy_search':
                raise RuntimeError('Unexpected local speech worker configuration')
        except BaseException:
            self.close();raise

    def receive(self,timeout=8):
        deadline=time.monotonic()+timeout
        while b'\n' not in self.buffer:
            check_interrupt()
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise TimeoutError('Local speech worker stopped responding')
            if not select.select([self.process.stdout],[],[],min(remaining,.1))[0]:continue
            chunk=os.read(self.process.stdout.fileno(),4096)
            if not chunk:raise RuntimeError('Local speech worker ended unexpectedly')
            self.buffer.extend(chunk)
            if len(self.buffer)>65536:raise RuntimeError('Oversized local speech reply')
        line,_,rest=self.buffer.partition(b'\n');self.buffer=bytearray(rest)
        reply=json.loads(line)
        if not isinstance(reply,dict):raise RuntimeError('Invalid local speech reply')
        if 'error' in reply:raise RuntimeError(str(reply['error']))
        return reply

    def call(self,op,**values):
        data=(json.dumps({'op':op,**values})+'\n').encode()
        if len(data)>65536:raise ValueError('Speech request exceeds protocol limit')
        view=memoryview(data)
        while view:
            sent=self.process.stdin.write(view)
            if not sent:raise RuntimeError('Speech worker input closed')
            view=view[sent:]
        return self.receive()

    def transcribe(self,pcm,*,rate,gain,input_boost=1.,details=None):
        if rate not in (16000,48000) or not pcm or len(pcm)%2 or len(pcm)>rate*30*2:
            raise ValueError('Expected at most 30 seconds of mono S16 audio')
        if not 0<gain<=64:raise ValueError('Invalid speech gain')
        if not 1<=input_boost<=3:raise ValueError('Input boost must be between 1 and 3')
        self.call('begin',rate=rate)
        source=pcm+bytes(round(rate*.6)*2)
        width=(rate//50)*2
        peak=0.;squares=0.;count=0;compressed=0
        for offset in range(0,len(source),width):
            normalized=[gain*x/32768 for x, in struct.iter_unpack('<h',source[offset:offset+width])]
            if any(abs(x)>1 for x in normalized):raise ValueError('Speech gain would clip before the extra boost')
            samples=[boost_sample(x,input_boost) for x in normalized]
            actual=min(len(samples),max(0,(len(pcm)-offset)//2))
            real=samples[:actual]
            if real:
                peak=max(peak,max(abs(x) for x in real))
                squares+=sum(x*x for x in real);count+=actual
                if input_boost>1:compressed+=sum(abs(x*input_boost)>.8 for x in normalized[:actual])
            self.call('audio',samples=samples)
        # Keep all decoded segments; a short pause is not a complete user turn.
        result=self.call('finish')
        if not isinstance(result.get('text'),str):raise RuntimeError('Invalid transcription response')
        if details is not None:
            details['recognizer_input']={'extra_boost':input_boost,'linear_gain_before_limiter':gain*input_boost,
                'peak':peak,'rms':math.sqrt(squares/count),'samples':count,
                'soft_limiter':input_boost>1,'limiter_knee':.8 if input_boost>1 else None,
                'limiter_ceiling':.99 if input_boost>1 else None,'peak_compressed_samples':compressed}
        return result['text'].strip()

    def close(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:self.process.wait(5)
                except subprocess.TimeoutExpired:self.process.kill();self.process.wait(3)
            self.process.stdin.close();self.process.stdout.close();self.process=None
        self.log.close()

    def __enter__(self):return self
    def __exit__(self,*_):self.close()
