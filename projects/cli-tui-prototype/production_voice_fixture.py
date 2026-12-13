"""Exercise the real frontend/controller with synthetic capture and no board/model."""
import argparse
import contextlib
from pathlib import Path
import math
import struct
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'packages/session/src'),str(ROOT/'packages/device/src')]
from torque import cli,tui,voice


class Socket:
    def gettimeout(self):return 10
    def settimeout(self,value):pass


class Connection:
    socket=Socket()
    def __init__(self):
        self.state={'model':'fixture/no-cloud','workspace':'/fixture','device':{'ready':True},
            'active':False,'epoch':'fixture','session_id':None,'pending':[],'maintenance':None,'outcome':'end_turn'}
        self.started=0;self.emitted=False
    def reconnect(self):pass
    def request(self,op,**args):
        if op=='status':return dict(self.state)
        if op=='voice':return {}
        if op=='prompt':
            self.state['active']=True;self.started=time.monotonic();self.emitted=False
            return {'cursor':0}
        if op=='events':
            time.sleep(.03)
            events=[]
            if time.monotonic()-self.started>=1:
                self.state['active']=False
                if not self.emitted:
                    self.emitted=True
                    events=[{'type':'engine.output','event':{'type':'text_delta','delta':'Fixture reply received.'}}]
            return {'epoch':'fixture','cursor':1,'gap':False,'events':events,'session':dict(self.state)}
        if op=='reset':self.state['active']=False;return {'passed':True}
        raise AssertionError(op)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario',choices=('voice','silence','error'),default='voice')
    args=parser.parse_args()
    capture_open=[False];captures=[0];failures=[int(args.scenario=='error')]
    class Capture:
        def __init__(self,**kwargs):self.blocks=0;self.deadline=0
        def __enter__(self):
            captures[0]+=1;capture_open[0]=True;self.deadline=time.monotonic();return self
        def read(self):
            self.deadline+=.02;time.sleep(max(0,self.deadline-time.monotonic()))
            self.blocks+=1
            if self.blocks<=232 or args.scenario=='silence' and captures[0]==1:return bytes(1920)
            elapsed=(self.blocks-232)/50
            amplitude=42000 if 1<=elapsed<=2 else 7000*(.2+.8*abs(math.sin(elapsed*3)))
            return b''.join(struct.pack('<h',max(-32768,min(32767,round(amplitude*math.sin(2*math.pi*440*i/48000))))) for i in range(960))
        def __exit__(self,*_):capture_open[0]=False
    class Worker:
        process=type('Process',(),{'poll':lambda self:None})()
        def __init__(self,*args,**kwargs):pass
        def close(self):pass
        def transcribe(self,*args,**kwargs):
            assert not capture_open[0], 'Recognition started before microphone cleanup'
            time.sleep(.8)
            if failures[0]:
                failures[0]-=1;raise RuntimeError('Synthetic recognition failure')
            return 'Hello this is a local voice check'
    connection=Connection()
    original=voice.VoiceSession
    def factory(*args,**kwargs):return original(*args,worker_factory=Worker,capture_factory=Capture,**kwargs)
    with patch.object(voice,'VoiceSession',side_effect=factory), \
         patch.object(voice,'validate_runtime',return_value=Path('/fixture')), \
         patch.object(voice,'process_lease',return_value=contextlib.nullcontext()):
        return tui.run(connection,connection.state,argparse.Namespace(voice=True,permissions='ask'),cli.interactive)


if __name__=='__main__':raise SystemExit(main())
