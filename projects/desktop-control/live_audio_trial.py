"""Real voice-model E2E using known speech; captured room audio is discarded.

The normal audio helper clocks capture and plays replies quietly. Only fixture
PCM/silence is sent to GPT-Live. No room recording or provider key is saved.
"""
import argparse
from array import array
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
import time

ROOT=Path(__file__).resolve().parent
VOICE=ROOT.parent/'live-voice-orb-2026-11-06'
BLOCK_BYTES=960


class SyntheticInput:
    def __init__(self,pcm):
        if not isinstance(pcm,bytes) or not pcm or len(pcm)%2 or len(pcm)>1440000:raise ValueError('Fixture must be bounded PCM16 mono at 24 kHz')
        self.pcm=pcm;self.position=0;self.armed=False;self.lock=threading.Lock()
        self.capture_blocks=0;self.capture_nonzero=0;self.fixture_bytes_sent=0
    def arm(self):
        with self.lock:
            if self.armed:return False
            self.armed=True;return True
    def frame(self,captured):
        if len(captured)!=BLOCK_BYTES:raise ValueError('Physical capture did not supply one complete clock block')
        # The captured bytes are never retained or returned to the model.
        self.capture_blocks+=1;self.capture_nonzero+=bool(any(captured))
        with self.lock:
            if not self.armed:return bytes(BLOCK_BYTES)
            output=self.pcm[self.position:self.position+BLOCK_BYTES];self.position+=len(output);self.fixture_bytes_sent+=len(output)
        return output+bytes(BLOCK_BYTES-len(output))


def scoped_paint_tools(base,owned_pids):
    """The diagnostic can only observe/control paint processes it creates."""
    class ScopedPaintTools(base):
        def windows(self):
            owner=getattr(self,'owner',None)
            if owner and owner.get('task_id')==self.task_id:owned_pids.add(owner['pid'])
            return [window for window in super().windows() if window.get('pid') in owned_pids]
        def _call(self,name,args):
            if name=='app_open' and args.get('app_id')!='project:rgbpaint':raise RuntimeError('Voice diagnostic only opens its own paint fixture')
            return super()._call(name,args)
    return ScopedPaintTools

def run(fixture,seconds=110):
    os.environ['DISPLAY']=':0';os.environ['XAUTHORITY']=str(Path.home()/'.Xauthority')
    if os.environ.get('TORQUE_LIVE_SDK_ROOT'):sys.path.insert(0,os.environ['TORQUE_LIVE_SDK_ROOT'])
    sys.path[:0]=[str(ROOT/'native-voice'),str(VOICE)]
    from torque.protocol import Connection
    with Connection() as conn:before=conn.request('status')
    if before['active'] or before['pending'] or before.get('maintenance') or before.get('desktop',{}).get('active_tasks'):raise RuntimeError('Torque is busy; no voice E2E session started')
    import fcntl
    with (ROOT/'native-voice/runtime/overlay.lock').open('a') as lock:fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    from audio_io import AudioIO
    import live_client
    import desktop_service
    import desktop_info
    from desktop_tools import DesktopTools
    import main as native
    from dsp import samples,level

    injection=SyntheticInput(fixture.read_bytes());result_emitted=threading.Event()
    observed={'engine':None,'service':None,'audio':None,'delegations':0,'session_started':False,'session_closed':False,
        'output_after_result':'','output_after_result_nonzero_blocks':0,'output_bytes':0,'helper_closed':False,'helper_returncode':None,
        'fixture_sent':False,'screenshot':False,'marks':{}}
    def mark(name):observed['marks'].setdefault(name,time.monotonic())
    class ProxyAudio:
        def __init__(self,duration,output,volume):
            self.hardware=AudioIO(duration,output,volume,automatic=True);self.started=None;observed['audio']=self
        def start(self):
            mark('audio_prepare_start');self.hardware.start();self.started=time.monotonic();mark('audio_ready');return self
        def read(self):return injection.frame(self.hardware.read())
        def play(self,pcm):
            observed['output_bytes']+=len(pcm)
            if level(samples(pcm))[0]>.0005:
                if result_emitted.is_set():
                    observed['output_after_result_nonzero_blocks']+=1;mark('final_reply_audio_first');observed['marks']['final_reply_audio_last']=time.monotonic()
                elif not injection.armed:
                    mark('greeting_audio_first');observed['marks']['greeting_audio_last']=time.monotonic()
            self.hardware.play(pcm)
        def flush(self):self.hardware.flush()
        def set_volume(self,value):self.hardware.set_volume(value)
        def close(self):
            process=self.hardware.process
            mark('audio_close_start');self.hardware.close();mark('audio_closed');observed['helper_closed']=True
            observed['helper_returncode']=process.returncode if process else None
    OriginalLive=live_client.LiveClient
    class ObservedLive(OriginalLive):
        def __init__(self,*args,**options):
            options['audio_factory']=ProxyAudio;super().__init__(*args,**options);observed['engine']=self
    OriginalService=desktop_service.DesktopService
    FixtureTools=scoped_paint_tools(DesktopTools,set())
    class ObservedService(OriginalService):
        def __init__(self,*args,**options):
            options['tools_factory']=FixtureTools;super().__init__(*args,**options);observed['service']=self
        async def emit(self,identity,packet,content,quiet=False):
            await super().emit(identity,packet,content,quiet)
            try:
                value=json.loads(content);saved=value.get('runtime_records',{}).get('saved_document')
                if saved and saved.get('file_verified') and not quiet:mark('backend_result_sent');result_emitted.set()
            except (ValueError,AttributeError):pass
    OriginalConnection=desktop_info.DesktopConnection
    class ObservedConnection(OriginalConnection):
        async def send(self,raw):
            event=json.loads(raw);count=injection.fixture_bytes_sent
            await super().send(raw)
            if event.get('type')=='session.input_audio.append' and count>getattr(self,'fixture_count_sent',0):
                mark('fixture_audio_first_sent')
                if count==len(injection.pcm):mark('fixture_audio_last_sent')
                self.fixture_count_sent=count
        async def recv(self):
            raw=await super().recv()
            try:event=json.loads(raw)
            except (ValueError,TypeError):return raw
            kind=event.get('type')
            if kind=='session.started':observed['session_started']=True;mark('voice_session_started')
            elif kind=='session.closed':observed['session_closed']=True;mark('voice_session_closed')
            elif kind=='session.delegation.created':observed['delegations']+=1;mark('first_delegation')
            elif kind=='session.input_transcript.delta':
                mark('input_transcript_first');observed['marks']['input_transcript_last']=time.monotonic()
            elif kind=='session.output_transcript.delta' and result_emitted.is_set():observed['output_after_result']+=str(event.get('delta',''))
            return raw
    live_client.LiveClient=ObservedLive;desktop_service.DesktopService=ObservedService;desktop_info.DesktopConnection=ObservedConnection
    args=argparse.Namespace(live=True,demo=False,check=False,seconds=seconds,audio_output='auto',model='gpt-live-1',volume=.08,
        key_file=Path.home()/'.config/torque/openai-live.env.local',display=':0',xauthority=Path.home()/'.Xauthority',
        python=None,permissions='full',manual_start=False,demo_autostart=False,demo_screenshot=None)
    Gtk,Gdk,GdkX11,GLib,Pango,PangoCairo,cairo=native.gtk()
    began=time.monotonic();closing=False;last_progress=0.
    def capture():
        status=json.loads((ROOT/'native-voice/runtime/status.json').read_text())
        if status['pid']!=os.getpid():return
        window=GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(),status['window_id'])
        image=Gdk.pixbuf_get_from_window(window,0,0,status['width'],status['height'])
        image.savev(str(ROOT/'evidence/live-audio-trial-card.png'),'png',[],[]);observed['screenshot']=True
    def monitor():
        nonlocal closing,last_progress
        now=time.monotonic();engine=observed['engine'];audio=observed['audio'];service=observed['service']
        if closing:return False
        if engine:
            state=engine.snapshot()
            if audio and audio.started and state.get('talk_allowed') and not injection.armed:
                greeted=state.get('output_audio_events',0)>0 and now>state.get('speaking_until',0)+.7
                if now-audio.started>=3 and (greeted or now-audio.started>8):
                    observed['fixture_sent']=injection.arm()
            job=service.job if service else None
            task_done=bool(job and job.get('task') and job['task'].done())
            spoken=bool(observed['output_after_result'].strip())
            if task_done and result_emitted.is_set() and spoken and observed['output_after_result_nonzero_blocks']>=5 and now>state.get('speaking_until',0)+.8:
                capture();closing=True;os.kill(os.getpid(),signal.SIGTERM);return False
            if state.get('phase')=='error' and not engine.running():
                closing=True;os.kill(os.getpid(),signal.SIGTERM);return False
        if now-began>seconds+8:
            closing=True;os.kill(os.getpid(),signal.SIGTERM);return False
        if now-last_progress>=10:
            print(json.dumps({'progress':True,'elapsed_seconds':round(now-began,1),'fixture_sent':injection.armed,
                'real_gpt_delegations':observed['delegations'],'modular_calls':service.model_calls if service else 0,
                'verified_result_returned':result_emitted.is_set()}),flush=True);last_progress=now
        return True
    GLib.timeout_add(100,monitor)
    try:code=native.run(args);mark('native_run_returned')
    finally:
        live_client.LiveClient=OriginalLive;desktop_service.DesktopService=OriginalService;desktop_info.DesktopConnection=OriginalConnection
    engine=observed['engine'];service=observed['service'];state=engine.snapshot() if engine else {}
    trace=service.job.get('trace',[]) if service and service.job else []
    saves=[row['result'].get('saved_document') for row in trace if row['tool']=='paint_save']
    saved=next((value for value in saves if value and value.get('file_verified')),None)
    terms={word:word in state.get('input_text','').casefold() for word in ('paint','triangle','save')}
    with Connection() as conn:after=conn.request('status')
    result={'passed':bool(code==0 and observed['session_started'] and observed['delegations'] and saved and result_emitted.is_set()
            and observed['output_after_result_nonzero_blocks']>=5 and state.get('final_usage_confirmed') and observed['helper_closed'] and observed['helper_returncode']==0),
        'real_gpt_live_session':observed['session_started'],'real_gpt_live_delegations':observed['delegations'],
        'modular_model_calls':service.model_calls if service else 0,'tools':[row['tool'] for row in trace],
        'saved_document':saved,'fixture_sha256':hashlib.sha256(injection.pcm).hexdigest(),'fixture_terms_recognized':terms,
        'fixture_bytes_sent':injection.fixture_bytes_sent,'room_audio_bytes_sent':0,'physical_capture_blocks':injection.capture_blocks,
        'controlled_paint_processes_created_by_trial_only':True,
        'physical_capture_nonzero_blocks':injection.capture_nonzero,'physical_output_helper_used':True,'audio_output':state.get('audio_output'),
        'application_playback_gain':.08,'returned_audio_bytes':observed['output_bytes'],
        'spoken_reply_after_tool_result':bool(observed['output_after_result_nonzero_blocks']>=5),
        'voice_reply_text_after_tool_result':bool(observed['output_after_result'].strip()),
        'voice_completion_text_after_tool_result':bool(re.search(r'\b(saved|finished|done|ready)\b',observed['output_after_result'],re.I)),
        'generated_path_spoken_without_request':bool(re.search(r'\bslash\b|\b[a-f0-9]{12}\b|projects/',observed['output_after_result'],re.I)),
        'final_usage_confirmed':bool(state.get('final_usage_confirmed')),'session_closed_event':observed['session_closed'],
        'audio_helper_restored_and_closed':observed['helper_closed'] and observed['helper_returncode']==0,
        'elapsed_seconds':round(time.monotonic()-began,3),'running_after_cleanup':engine.running() if engine else False,
        'desktop_leases_after':after.get('desktop',{}).get('active_tasks'),'pending_approvals_after':len(after.get('pending',[])),
        'daemon_epoch_unchanged':after['epoch']==before['epoch'],'last_stop':service.last_stop if service else None,
        'voice_phase':state.get('phase'),'voice_error':state.get('message') if state.get('phase')=='error' else None,
        'card_captured_synthetic_speech_only':observed['screenshot'],'transcripts_saved':False,'room_recording_saved':False}
    marks=observed['marks']
    def duration(start,end):return round((marks[end]-marks[start])*1000,3) if start in marks and end in marks else None
    actions=[]
    for row in trace:
        timing=row.get('timing',{})
        actions.append({'tool':row['tool'],'model_call':timing.get('model_call'),'planner_ms':timing.get('model_ms'),
            'tool_ms':timing.get('elapsed_ms'),'start_s':round(timing['started_at']-began,3) if 'started_at' in timing else None,
            'end_s':round(timing['finished_at']-began,3) if 'finished_at' in timing else None})
        if row['tool']=='paint_save' and 'finished_at' in timing:marks['saved_file_verified']=timing['finished_at']
        if row['tool']=='app_open' and 'finished_at' in timing:marks.setdefault('app_window_verified',timing['finished_at'])
    models=[{**{k:v for k,v in row.items() if k not in ('started_at','finished_at')},
        'start_s':round(row['started_at']-began,3),'end_s':round(row['finished_at']-began,3)} for row in (service.model_timings if service else [])]
    result['timing']={'origin':'native.run start, before voice connection; excludes SSH/CLI import time',
        'timeline_s':{name:round(value-began,3) for name,value in marks.items()},
        'fixture_audio_seconds':round(len(injection.pcm)/48000,6),
        'speech_end_to_window_verified_ms':duration('fixture_audio_last_sent','app_window_verified'),
        'speech_end_to_saved_file_ms':duration('fixture_audio_last_sent','saved_file_verified'),
        'speech_end_to_final_reply_audio_ms':duration('fixture_audio_last_sent','final_reply_audio_first'),
        'delegation_to_result_ms':duration('first_delegation','backend_result_sent'),
        'result_to_final_reply_audio_ms':duration('backend_result_sent','final_reply_audio_first'),
        'audio_prepare_ms':duration('audio_prepare_start','audio_ready'),
        'audio_restore_ms':duration('audio_close_start','audio_closed'),
        'close_and_cleanup_ms':duration('audio_close_start','native_run_returned'),
        'runtime_setup_ms':service.job.get('runtime_setup_ms') if service and service.job else None,
        'model_calls':models,'actions':actions,
        'planner_scope':'Subprocess startup + context serialization + network + cloud decision + validation',
        'tool_scope':'Permission checks + local execution + settling + fresh capture/verification; excludes planner',
        'reply_scope':'Received non-silent PCM forwarded to output helper; acoustic onset not measured'}
    path=ROOT/'evidence/live-audio-trial.summary.json';path.write_text(json.dumps(result,indent=2)+'\n');path.chmod(0o600)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');parser.add_argument('--fixture',type=Path,required=True);args=parser.parse_args()
    if not args.execute:parser.error('--execute opens the native UI, uses real voice/planner APIs and quietly plays replies')
    desired=VOICE/'venv/bin/python'
    if Path(sys.executable).absolute()!=desired.absolute():
        spec=importlib.util.find_spec('torque');env=os.environ.copy()
        if spec and spec.origin:env['TORQUE_LIVE_SDK_ROOT']=str(Path(spec.origin).resolve().parent.parent)
        os.execve(str(desired),[str(desired),str(Path(__file__).resolve()),*sys.argv[1:]],env)
    result=run(args.fixture);print(json.dumps(result));return 0 if result['passed'] else 1

if __name__=='__main__':raise SystemExit(main())
