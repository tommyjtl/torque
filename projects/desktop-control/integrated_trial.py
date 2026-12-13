"""Exercise the real standalone planner/tools through synthetic Live events."""
import argparse
import asyncio
import fcntl
import json
from pathlib import Path
import sys
import time
import uuid

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'native-voice'))
from desktop_info import DesktopConnection
from desktop_service import DesktopService
from conversation_context import ConversationContext
from voice_exit import VoiceExit
from approval_state import ApprovalState
from torque.protocol import Connection

TASK='Open the registered private rgbPaint app, draw a centered triangle, save it, and leave its window open.'

class Socket:
    def __init__(self):self.sent=[];self.incoming=asyncio.Queue()
    async def send(self,raw):self.sent.append(json.loads(raw))
    async def recv(self):return await self.incoming.get()
class Context:
    def __init__(self,socket):self.socket=socket
    async def __aenter__(self):return self.socket
    async def __aexit__(self,*_):pass

async def run(task,permissions='full'):
    with Connection() as conn:before=conn.request('status')
    if before['active'] or before['pending'] or before.get('maintenance') or before.get('desktop',{}).get('active_tasks'):raise RuntimeError('Torque is busy; no integrated trial started')
    memory=ConversationContext();exit_control=VoiceExit();approvals=ApprovalState()
    service=DesktopService(memory,exit_control,approvals,permissions=permissions);socket=Socket();began=time.monotonic()
    async with DesktopConnection(Context(socket),exit_control=exit_control,conversation=memory,service=service) as connection:
        event={'type':'session.input_transcript.delta','event_id':'synthetic-input','delta':task,'start_ms':1000,'end_ms':3000}
        await socket.incoming.put(json.dumps(event));await connection.recv();await asyncio.sleep(.65)
        event={'type':'session.delegation.created','delegation':{'id':'synthetic-'+uuid.uuid4().hex,'target':'client'}}
        await socket.incoming.put(json.dumps(event));await connection.recv()
        await asyncio.wait_for(asyncio.gather(*connection.tasks),180)
        result={'passed':service.last_stop is None,'model':'MiniMaxAI/MiniMax-M3.1-Flash','model_calls':service.model_calls,
            'elapsed_seconds':round(time.monotonic()-began,3),'synthetic_live_events':True,'openai_model_calls':0,
            'microphone_opened':False,'playback_started':False,'last_stop':service.last_stop,
            'permissions':permissions,'validation_corrections':service.validation_corrections,
            'cleanup_completed':bool(service.job and service.job.get('cleanup_completed'))}
        spoken=[e for e in socket.sent if e['type']=='session.commentary.append']
        if spoken:
            try:result['result']=json.loads(spoken[-1]['content'])
            except ValueError:pass
        trace=service.job.get('trace',[]) if service.job else []
        result['tools']=[row['tool'] for row in trace]
        saves=[row['result'].get('saved_document') for row in trace if row['tool']=='paint_save']
        result['saved_document']=next((value for value in saves if value and value.get('file_verified')),None)
        result['passed']=result['passed'] and result['saved_document'] is not None
    with Connection() as conn:after=conn.request('status')
    result['desktop_leases_after']=after.get('desktop',{}).get('active_tasks');result['daemon_epoch_unchanged']=after['epoch']==before['epoch']
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');parser.add_argument('--task',default=TASK)
    parser.add_argument('--permissions',choices=('full','ask','auto'),default='full');args=parser.parse_args()
    if not args.execute:parser.error('--execute authorizes cloud planning and scoped Linux GUI input for this task')
    lock=ROOT/'native-voice/runtime/overlay.lock'
    with lock.open('a') as lease:
        try:fcntl.flock(lease.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('The voice overlay is open; do not interrupt its session for a trial') from None
        result=asyncio.run(run(args.task,args.permissions))
    folder=ROOT/'evidence';folder.mkdir(exist_ok=True,mode=0o700)
    target=folder/'integrated-trial.summary.json';target.write_text(json.dumps(result,indent=2)+'\n');target.chmod(0o600)
    print(json.dumps(result));return 0 if result['passed'] and result['cleanup_completed'] and result['desktop_leases_after']==0 else 1

if __name__=='__main__':raise SystemExit(main())
