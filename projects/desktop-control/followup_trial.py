"""Real cloud/GUI regression: open, draw, then save as three separate requests."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
import uuid

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'native-voice'))
from main import claim
from desktop_service import DesktopService
from desktop_tools import decode_frame
from desktop_runtime import process_identity
from conversation_context import ConversationContext
from voice_exit import VoiceExit
from approval_state import ApprovalState
from torque.protocol import Connection

async def run():
    with Connection() as connection:before=connection.request('status')
    if before['active'] or before['pending'] or before.get('maintenance') or before['desktop']['active_tasks']:raise RuntimeError('Torque is busy')
    memory=ConversationContext();service=DesktopService(memory,VoiceExit(),ApprovalState(),permissions='full')
    async def send(_raw):pass
    await service.start(send);began=time.monotonic();steps=[];document=None;window_id=None;source_sha=None;saved=None
    requests=(('open','Open a fresh rgbPaint document. Leave it open, but do not draw yet.'),
        ('draw','Draw a rectangle in that same rgbPaint window. Leave it open and do not save yet.'),
        ('save','Now save that drawing and keep the same window open.'))
    try:
        for index,(label,text) in enumerate(requests):
            if index:memory.observe({'type':'session.output_transcript.delta','delta':'The previous requested step finished.','start_ms':index*10000-5000,'end_ms':index*10000-4000})
            memory.observe({'type':'session.input_transcript.delta','event_id':'fixture-'+uuid.uuid4().hex,'delta':text,'start_ms':index*10000+1000,'end_ms':index*10000+3000})
            await asyncio.sleep(.65);started=time.monotonic();await asyncio.wait_for(service.handle('fixture-'+uuid.uuid4().hex),180)
            trace=service.job.get('trace',[]);task_id=service.job['id']
            if service.last_stop:raise RuntimeError('Follow-up task stopped: '+json.dumps(service.last_stop))
            if index==0:
                launch=next(row['result'] for row in trace if row['tool']=='app_open' and row['result'].get('app_id')=='project:rgbpaint')
                window_id=launch['window']['window_id'];document=json.loads((ROOT/'runtime/desktop-documents'/task_id/'owner.json').read_text())
                source_sha=hashlib.sha256(Path(document['input_png']).read_bytes()).hexdigest()
            else:
                if any(row['tool']=='app_open' for row in trace):raise RuntimeError('Follow-up unexpectedly opened another document')
                if any(row['result'].get('window',{}).get('window_id',window_id)!=window_id for row in trace):raise RuntimeError('Follow-up selected a different window')
                if not any(row['result'].get('paint_document_reused') for row in trace):raise RuntimeError('Follow-up did not reattach the original document')
            if any(row['result']['receipt']['task_id']!=task_id for row in trace):raise RuntimeError('Old task authorization receipt was reused')
            if index==1:
                if not any(row['tool']=='draw_path' for row in trace):raise RuntimeError('No rectangle input was dispatched')
                source=Path(document['input_png'])
                if hashlib.sha256(source.read_bytes()).hexdigest()!=source_sha:raise RuntimeError('Drawing task unexpectedly saved the document')
                frame=decode_frame(source.with_name('recovery.png'))
                if not any(min(frame.rgb[i:i+3])<180 for i in range(0,len(frame.rgb),3)):raise RuntimeError('Drawn canvas checkpoint has no ink')
            if index==2:
                saved=next((row['result'].get('saved_document') for row in trace if row['tool']=='paint_save'),None)
                if not saved or not saved['file_verified']:raise RuntimeError('Follow-up save was not verified')
            with Connection() as connection:state=connection.request('status')
            if state['desktop']['active_tasks'] or state['pending']:raise RuntimeError('Task authority was not released between requests')
            steps.append({'step':label,'task_id':task_id,'tools':[row['tool'] for row in trace],'elapsed_seconds':round(time.monotonic()-started,3),
                'new_task_receipts_verified':True,'leases_after':0})
        if process_identity(document['pid'])!=(document['start_tick'],document['boot_id']):raise RuntimeError('Original paint process changed')
        shutil.copyfile(ROOT.parent.parent/saved['path'],ROOT/'evidence/followup-rectangle.png')
        return {'passed':True,'synthetic_requests':True,'cloud_model':'MiniMaxAI/MiniMax-M3.1-Flash','model_calls':service.model_calls,
            'openai_calls':0,'microphone_opened':False,'steps':steps,'same_document_and_process':True,'unsaved_canvas_preserved_between_requests':True,
            'saved_document':saved,'elapsed_seconds':round(time.monotonic()-began,3),'daemon_epoch_unchanged':state['epoch']==before['epoch']}
    finally:await service.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');args=parser.parse_args()
    if not args.execute:parser.error('--execute authorizes real cloud planning and GUI actions in a fresh test document')
    lease=claim()
    try:result=asyncio.run(run())
    finally:os.close(lease)
    path=ROOT/'evidence/followup-trial.summary.json';path.write_text(json.dumps(result,indent=2)+'\n');path.chmod(0o600)
    print(json.dumps(result));return 0

if __name__=='__main__':raise SystemExit(main())
