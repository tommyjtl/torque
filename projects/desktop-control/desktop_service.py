"""Standalone voice-to-desktop orchestration using typed cloud decisions."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
import time
import uuid
from desktop_tools import DesktopTools
from desktop_plan import InvalidDecision
from paint_documents import DesktopPreconditionError
from session_journal import SessionJournal,error_fields,reference,output_is_active
from desktop_runtime import StaleObservation
from torque.protocol import Connection
from torque.desktop_contract import proposal,READS,SCHEMAS

ROOT=Path(__file__).resolve().parent
PLANNER_METRICS={'request_bytes','image_bytes','context_bytes','build_ms','http_ms','http_status','validate_ms','prompt_tokens','completion_tokens','total_tokens','reasoning_tokens'}
LOCAL_METRICS={'capture_ms','decode_ms','paper_ms','input_ms','permission_ms','window_metadata_ms','checkpoint_ms','tool_total_ms','accessibility_ms'}

class PlanningCancelled(RuntimeError):pass
class PlanningTimeout(RuntimeError):pass

def planner_metrics(value):
    import math
    return {key:item for key,item in value.items() if key in PLANNER_METRICS and type(item) in (int,float) and math.isfinite(item) and 0<=item<=1e12} if isinstance(value,dict) else {}

def tool_metadata(name,args):
    if name=='terminal_command':return {'command_ref':reference(args['command']),'characters':len(args['command'])}
    if name in ('type_text','element_type'):return {'characters':len(args['text'])}
    if name=='draw_path':return {'points':len(args['points']),'duration_ms':args['duration']*1000}
    if name=='press_keys':
        keys=frozenset(args['keys']);gestures={frozenset(('Control_L',letter)):'ctrl_'+letter for letter in ('a','s','z','y','c','v','x')}
        gestures.update({frozenset((key,)):'key_'+key.lower() for key in ('Return','Delete','BackSpace','Escape','Tab')})
        return {'gesture':gestures.get(keys,'other')}
    return {}

def goodbye(name):
    if name=='session_end':return 'The user asked to end this conversation. Say one very short, casual goodbye, then stay quiet. The microphone will turn off and the overlay will remain idle.'
    from voice_exit import GOODBYE
    return GOODBYE

def compact(value):
    """Model context/result metadata never includes old screenshot payloads."""
    if isinstance(value,dict):return {k:compact(v) for k,v in value.items() if k not in ('image_base64','image_sha256','accessibility')}
    if isinstance(value,list):return [compact(v) for v in value[:80]]
    return value

def spoken_result(result,summary=''):
    verified={}
    for key in ('total_matches','complete','scope','query','launch_dispatched','window_verified','app_id','saved_document','close_requested','cancelled','status','uncertain_operation','terminal_command_dispatched','command_success_verified'):
        if key in result:verified[key]=result[key]
    if 'apps' in result:
        verified['names']=[a['name'] for a in result['apps'][:8]]
        if len(result['apps'])>8:verified['names_partial']=True
    if 'windows' in result:verified['windows']=[w.get('title','')[:48] for w in result['windows'][:4]]
    saved=verified.get('saved_document')
    if saved:verified['saved_document']={k:saved[k] for k in ('path','file_verified','semantic_shape_verified')}
    content=json.dumps({'runtime_records':verified,'planner_observation':summary[:160]},ensure_ascii=False,separators=(',',':'))
    if len(content.encode())>470:
        verified.pop('names',None);verified.pop('windows',None)
        content=json.dumps({'runtime_records':verified,'planner_observation':summary[:80],'names_omitted':True},ensure_ascii=False,separators=(',',':'))
    if len(content.encode())>470:content='Desktop result recorded; '+summary[:150]
    return content

def task_progress(job):
    """Receipts for this task only; dispatch is not semantic verification."""
    trace=job.get('trace',[])
    return {'completed_tools':[row['tool'] for row in trace][-6:],
        'draw_paths_dispatched':sum(row['tool']=='draw_path' for row in trace),
        'saved_file_verified':any(bool(row['result'].get('saved_document',{}).get('file_verified'))
            for row in trace if row['result'].get('saved_document'))}

def spoken_failure(job,last,stop):
    facts={'status':'stopped',**task_progress(job),'failed_tool':stop.get('tool'),
        'failure_stage':stop['stage'],'failure_code':stop.get('precondition_code') or stop.get('validation_code') or stop['error_type'],
        'uncertain_effect':bool(last.get('uncertain_operation')),'cleanup_completed':job['cleanup_completed']}
    if stop.get('precondition_code'):facts['blocker']=stop['reason']
    if stop.get('validation_parameter'):facts['failure_parameter']=stop['validation_parameter']
    payload={'runtime_records':facts,'planner_observation':'Report confirmed partial work. A stopped task does not mean nothing changed.'}
    content=json.dumps(payload,separators=(',',':'))
    if len(content.encode())>470:
        facts['completed_tools']=facts['completed_tools'][-3:];payload.pop('planner_observation')
        content=json.dumps(payload,separators=(',',':'))
    return content

class TimedDecision(dict):
    """Internal measurement attributes are not part of the model/tool schema."""
    def __init__(self,value,timing):super().__init__(value);self.timing=timing


class DesktopService:
    def __init__(self,conversation,exit_control,approvals,*,tools_factory=DesktopTools,planner=None,permissions=None,journal=None,backend_mode='legacy'):
        if backend_mode not in ('legacy','hybrid'):raise ValueError('Unknown desktop backend')
        self.backend_mode=backend_mode
        self.conversation=conversation;self.exit_control=exit_control;self.approvals=approvals
        self.tools_factory=tools_factory;self.planner=planner;self.job=None;self.counter=0;self.owned=set();self.closed=False
        self.permissions=permissions;self.last_stop=None
        self.phase='idle';self.monitor=None;self.send=None
        self.model_calls=0
        self.model_timings=[]
        self.validation_corrections=0
        self.completed={}
        self.last_result={}
        self.router_lock=asyncio.Lock()
        self.journal=journal if journal not in (None,False) else SessionJournal(ROOT/'native-voice/runtime/session-logs',tools=SCHEMAS,enabled=journal is not False)
        self.sent_events={};self.last_live_error=None;self.last_audio=0.;self.output_blocks=0;self.output_chars=0
    async def start(self,send):
        self.send=send;self.closed=False;self.completed={};self.last_result={};self.last_stop=None;self.job=None;self.model_calls=0
        self.model_timings=[]
        self.validation_corrections=0
        self.router_lock=asyncio.Lock()
        self.sent_events={};self.last_live_error=None;self.last_audio=0.;self.output_blocks=0;self.output_chars=0
        self.journal.start();self.journal.record('session_start',source='desktop')
        self.monitor=asyncio.create_task(self.watch_approvals())
    def note_sent(self,event):
        kind=event.get('type');identity=event.get('event_id')
        if kind=='session.input_audio.append':return
        if isinstance(identity,str):
            self.sent_events[identity]=kind
            while len(self.sent_events)>512:self.sent_events.pop(next(iter(self.sent_events)))
        self.journal.record('live_send',event_type=kind,client_event_ref=reference(identity),outcome='attempted')
    def note_connection_end(self,error):
        self.journal.record('connection_end',outcome='error' if error else 'closed',error_type=type(error).__name__ if error else None,
            close_code=getattr(getattr(error,'rcvd',None),'code',None))
    def note_received(self,event):
        kind=event.get('type');now=time.monotonic()
        if kind=='error':
            details=error_fields(event);error=event.get('error',{});error=error if isinstance(error,dict) else {}
            identity=error.get('client_event_id') or event.get('client_event_id')
            details['client_event_type']=self.sent_events.get(identity) if isinstance(identity,str) else None
            notice=details.get('reason')=='history_compaction_notice'
            if not notice:self.last_live_error={k:v for k,v in details.items() if v is not None}
            self.journal.record('live_notice' if notice else 'live_error',**details,client_event_ref=reference(identity),server_event_ref=reference(event.get('event_id')))
        elif kind=='session.output_audio.delta':
            delta=event.get('delta');size=len(delta) if isinstance(delta,str) else 0
            self.output_blocks+=1;self.output_chars+=size
            if output_is_active(delta):
                if now-self.last_audio>.5:self.journal.record('audio_output_start',blocks=self.output_blocks,encoded_chars=size)
                self.last_audio=now
        elif kind in ('session.input_transcript.delta','session.output_transcript.delta'):
            self.journal.record('transcript_timing',event_type=kind,timeline_start_ms=event.get('start_ms'),timeline_end_ms=event.get('end_ms'),delta_chars=len(event.get('delta','')) if isinstance(event.get('delta'),str) else 0)
        elif kind in ('session.started','session.closed','session.delegation.created','session.thinking.appended','session.commentary.appended','session.instructions.appended','info'):
            delegation=event.get('delegation',{});usage=event.get('usage',{})
            self.journal.record('live_event',event_type=kind,client_event_ref=reference(event.get('client_event_id')),
                delegation_ref=reference(delegation.get('id')) if isinstance(delegation,dict) else None,
                timeline_start_ms=event.get('start_ms'),timeline_end_ms=event.get('end_ms'),reason=event.get('reason'),
                usage_seconds=usage.get('seconds') if isinstance(usage,dict) else None)
    def snapshot(self):
        task=self.job.get('task') if self.job else None
        return {'active':bool(task and not task.done()),'phase':self.phase,'model_calls':self.model_calls,'last_stop':self.last_stop,'backend_mode':self.backend_mode,
            'validation_corrections':self.validation_corrections,
            'recent_decisions':[{k:v for k,v in row.items() if k in ('call','tool','elapsed_ms','error_type','validation_code','validation_parameter','correction_attempt')}
                for row in self.model_timings[-8:]],'session_log':self.journal.metadata(),'last_live_error':self.last_live_error}
    async def emit(self,identity,packet,content,quiet=False):
        if self.closed:return
        current=self.conversation.current(packet['request_token'])
        if not current:quiet=True;content='Reference-only older task update: '+content
        if len(content.encode())>500:content='Desktop task state changed. '+content[:120]
        await self.send(json.dumps({'type':'session.thinking.append' if quiet else 'session.commentary.append',
            'event_id':'desktop-task-'+uuid.uuid4().hex,'delegation_id':identity,'content':content}))
    async def choose(self,packet,state,history,cancel):
        for attempt in range(2):
            if cancel.is_set() or self.closed:raise RuntimeError('Desktop planning cancelled')
            self.model_calls+=1
            record={'call':self.model_calls,'started_at':time.monotonic(),'routing_only':bool(state.get('routing_only')),'correction_attempt':attempt,'source':'router' if state.get('routing_only') else 'planner'}
            self.journal.record('planner_start',call=self.model_calls,correction_attempt=attempt,task_id=self.job['id'] if self.job else None,source=record['source'])
            try:
                value=await self._choose(packet,state,history,cancel);record.update(planner_metrics(getattr(value,'timing',{})));record['tool']=value['tool']
                return TimedDecision(value,record)
            except InvalidDecision as error:
                record.update(planner_metrics(getattr(error,'timing',{})))
                record.update(tool=error.tool,error_type=type(error).__name__,validation_code=error.code,validation_parameter=error.parameter)
                if attempt or cancel.is_set() or self.closed or not self.conversation.current(packet['request_token']):raise
                self.validation_corrections+=1
                state={**state,'validation_feedback':error.feedback()}
            except BaseException as error:record.update(planner_metrics(getattr(error,'timing',{})));record['error_type']=type(error).__name__;raise
            finally:
                record['finished_at']=time.monotonic();record['elapsed_ms']=round((record['finished_at']-record['started_at'])*1000,3)
                self.model_timings=(self.model_timings+[record])[-128:]
                outcome='cancelled' if record.get('error_type') in ('PlanningCancelled','CancelledError') else 'timed_out' if record.get('error_type')=='PlanningTimeout' else 'failed' if record.get('error_type') else 'succeeded'
                self.journal.record('planner_finish',task_id=self.job['id'] if self.job else None,outcome=outcome,**record)
    async def _choose(self,packet,state,history,cancel):
        if self.planner:
            answer=await self.planner(packet,state,history,cancel)
            try:return proposal(answer['tool'],answer['arguments'])
            except (KeyError,TypeError,ValueError):raise InvalidDecision(answer.get('tool') if isinstance(answer,dict) else 'unknown') from None
        spec=importlib.util.find_spec('torque');sdk=str(Path(spec.origin).resolve().parent.parent)
        env={'HOME':str(Path.home()),'PATH':'/usr/local/bin:/usr/bin:/bin','LANG':'C.UTF-8','PYTHONPATH':sdk}
        process=await asyncio.create_subprocess_exec(sys.executable,str(ROOT/'desktop_plan.py'),'--stdio',
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,env=env,limit=1024*1024)
        request=json.dumps({'context':packet,'state':state,'history':history},separators=(',',':')).encode()
        if len(request)>4*1024*1024:process.kill();await process.wait();raise RuntimeError('Desktop planning context exceeds its budget')
        exchange=asyncio.create_task(process.communicate(request));began=time.monotonic()
        try:
            while not exchange.done():
                if cancel.is_set() or self.closed:raise PlanningCancelled('Desktop planning cancelled')
                if time.monotonic()-began>30:raise PlanningTimeout('Desktop planning timed out')
                await asyncio.wait([exchange],timeout=.05)
            raw,_=exchange.result()
            if len(raw)>32768:raise RuntimeError('Desktop planner did not return a bounded decision')
            value=json.loads(raw)
            if process.returncode:
                if value.get('error_type')=='InvalidDecision' and isinstance(value.get('validation'),dict):
                    error=InvalidDecision(value['validation'].get('tool'),value['validation'].get('code'),value['validation'].get('parameter'))
                else:error=RuntimeError(value.get('error','Desktop planner request failed'))
                error.timing=planner_metrics(value.get('metrics'));raise error
            if 'decision' not in value:raise RuntimeError('Desktop planner request failed')
            return TimedDecision(proposal(value['decision']['tool'],value['decision']['arguments']),planner_metrics(value.get('metrics')))
        finally:
            if process.returncode is None:
                process.terminate()
                try:await asyncio.wait_for(process.wait(),3)
                except asyncio.TimeoutError:process.kill();await process.wait()
            if not exchange.done():exchange.cancel();await asyncio.gather(exchange,return_exceptions=True)
    async def lifecycle(self,name,identity,packet):
        if not self.conversation.current(packet['request_token']):return
        await self.cancel_current()
        if not self.conversation.current(packet['request_token']):return
        if name=='task_cancel':await self.emit(identity,packet,'Owned desktop task cancellation confirmed. Input has been released.');return
        self.exit_control.request_goodbye('session' if name=='session_end' else 'overlay',time.monotonic())
        await self.emit(identity,packet,goodbye(name))
    async def handle(self,identity):
        async with self.router_lock:task=await self.route(identity)
        if task:await asyncio.shield(task)
    async def route(self,identity):
        route_began=time.monotonic()
        self.journal.record('route_start',delegation_ref=reference(identity))
        packet=self.conversation.snapshot()
        await self.emit(identity,packet,'Desktop request received. Wait for verified tool results.',quiet=True)
        deadline=time.monotonic()+2
        while not self.closed and not self.conversation.settled() and time.monotonic()<deadline:await asyncio.sleep(.05)
        if self.closed:return
        packet=self.conversation.snapshot();ask=packet.get('latest_ask')
        self.journal.record('route_ready',delegation_ref=reference(identity),elapsed_ms=round((time.monotonic()-route_began)*1000,3),ask_chars=len(ask['text']) if ask else 0)
        if not ask or ask['truncated'] or ask['provisional']:
            await self.emit(identity,packet,'The spoken request is incomplete. Ask the user to finish or clarify it.');return
        token=tuple(packet['request_token'])
        if token in self.completed:
            await self.emit(identity,packet,'Duplicate delegation: the earlier request already ended. No action was replayed.',quiet=True);return
        current=self.job if self.job and not self.job['task'].done() else None
        if current:
            if tuple(current['allowed_token'])==token:
                await self.emit(identity,packet,'The same desktop request is already being handled. No duplicate action was started.',quiet=True);return
            current['resume'].clear();self.phase='interpreting_followup'
            try:first=await self.choose(packet,{'routing_only':True,'active_task':current['public']},[],threading.Event())
            except Exception:
                current['resume'].set();await self.emit(identity,packet,'The follow-up could not be interpreted. The existing task state is preserved.');return
            if first['tool']=='task_status':
                current['allowed_token']=packet['request_token']
                await self.emit(identity,packet,spoken_result({'status':'task_active'},current['public']['purpose']));current['resume'].set();return
            if first['tool']=='finish':
                current['allowed_token']=packet['request_token'];current['resume'].set()
                await self.emit(identity,packet,spoken_result({'status':'task_active'},first['arguments']['summary']));return
            if first['tool']=='clarify':
                self.phase='awaiting_clarification';await self.emit(identity,packet,first['arguments']['question']);return
            if first['tool'] in ('apps_list','windows_list'):
                try:
                    async with current['operation_lock']:
                        reader=current['runtime'];temporary=False
                        try:
                            if reader is None:
                                reader=self.tools_factory(uuid.uuid4().hex,1,ask['text'][:240]);temporary=True
                                await asyncio.to_thread(reader.__enter__)
                            result=await asyncio.to_thread(reader.call,first['tool'],first['arguments'])
                        finally:
                            if temporary:await asyncio.to_thread(reader.close)
                    self.conversation.record_result(current['id'],current['public']['revision'],first['tool'],compact(result),read_only=True)
                    await self.emit(identity,packet,spoken_result(result,'Read-only lookup completed. The side question did not cancel desktop work.'))
                except Exception:await self.emit(identity,packet,'The read-only lookup could not be completed. No lookup action was replayed.')
                finally:
                    current['allowed_token']=packet['request_token'];current['resume'].set()
                return
            await self.cancel_current()
        else:first=None
        if first and first['tool'] in ('task_cancel','session_end','overlay_close'):
            await self.lifecycle(first['tool'],identity,packet);return
        self.counter+=1;task_id=uuid.uuid4().hex
        cancel=threading.Event();resume=asyncio.Event();resume.set()
        job={'id':task_id,'cancel':cancel,'resume':resume,'runtime':None,'allowed_token':packet['request_token'],'trace':[],
            'started':time.monotonic(),'runtime_setup_ms':0.,'operation_lock':asyncio.Lock(),'public':{'task_id':task_id,'revision':self.counter,'purpose':ask['text'][:240]},'task':None}
        self.owned.add(task_id);self.job=job;self.last_stop=None
        self.conversation.begin_task(task_id,packet,ask['text'][:2048])
        job['task']=asyncio.create_task(self.run(job,identity,packet,first))
        return job['task']
    async def open_runtime(self,job):
        setup_began=time.monotonic();extra={'permissions':self.permissions} if self.permissions else {}
        if self.backend_mode!='legacy':extra['backend_mode']=self.backend_mode
        async with job['operation_lock']:
            runtime=self.tools_factory(job['id'],job['public']['revision'],job['public']['purpose'],**extra)
            runtime.dispatch_guard=lambda:self.conversation.current(job['allowed_token']) and not job['cancel'].is_set()
            try:await asyncio.to_thread(runtime.__enter__)
            except BaseException:
                await asyncio.to_thread(runtime.close);raise
            job['runtime']=runtime
        job['runtime_setup_ms']=round((time.monotonic()-setup_began)*1000,3)
        self.journal.record('runtime_ready',task_id=job['id'],runtime_setup_ms=job['runtime_setup_ms'])
        return runtime
    async def execute_tool(self,job,name,args,model_timing=None,*,prefill=False):
        runtime=job['runtime'];job['operation_attempt']=job.get('operation_attempt',0)+1;attempt=job['operation_attempt']
        began=time.monotonic();model_timing=model_timing or {};source='prefill' if prefill else 'planner'
        common={'task_id':job['id'],'tool':name,'attempt':attempt,'source':source,'call':model_timing.get('call'),**tool_metadata(name,args)}
        self.journal.record('tool_start',**common)
        result=None;outcome='failed';error_type=None
        try:
            async with job['operation_lock']:
                result=await asyncio.to_thread(runtime.initial_context if prefill else runtime.call,*(() if prefill else (name,args)))
            outcome='succeeded'
        except BaseException as error:
            error_type=type(error).__name__
            outcome='stale' if isinstance(error,StaleObservation) else 'pre_dispatch' if isinstance(error,DesktopPreconditionError) else 'cancelled' if isinstance(error,asyncio.CancelledError) else 'failed'
            raise
        finally:
            import math
            finished=time.monotonic();raw_metrics=getattr(runtime,'last_metrics',{})
            metrics={key:value for key,value in raw_metrics.items() if key in LOCAL_METRICS and type(value) in (int,float) and math.isfinite(value) and value>=0} if isinstance(raw_metrics,dict) else {}
            self.journal.record('tool_finish',**common,outcome=outcome,error_type=error_type,elapsed_ms=round((finished-began)*1000,3),
                operation_id=(result.get('receipt',{}).get('operation_id') if result else None),**metrics)
        return result,{'started_at':began,'finished_at':finished,'elapsed_ms':round((finished-began)*1000,3),
            'model_call':model_timing.get('call'),'model_ms':model_timing.get('elapsed_ms'),'source':source,**metrics}
    async def current_request_gate(self,job,identity,packet):
        if not self.conversation.current(job['allowed_token']):
            latest=self.conversation.snapshot();ask=latest.get('latest_ask')
            if ask and ask['id']==job['allowed_token'][2] and not ask['truncated']:
                self.phase='refreshing_request'
                while not self.conversation.settled():
                    if job['cancel'].is_set() or self.closed or time.monotonic()-job['started']>180:raise RuntimeError('Desktop utterance refresh cancelled or expired')
                    await asyncio.sleep(.05)
                async with job['operation_lock']:
                    runtime=job['runtime']
                    if runtime and getattr(runtime,'authority',None):
                        await asyncio.to_thread(runtime.authority.close);runtime.authority=None
                    latest=self.conversation.snapshot();ask=latest.get('latest_ask')
                    if ask and ask['id']==job['allowed_token'][2] and not ask['truncated']:
                        job['allowed_token']=latest['request_token'];job['public']['revision']+=1;job['public']['purpose']=ask['text'][:240]
                        if runtime:runtime.revision=job['public']['revision'];runtime.purpose=job['public']['purpose']
                        self.conversation.revise_task(latest['request_token'],ask['text'][:2048])
                        packet=self.conversation.snapshot()
        if not self.conversation.current(job['allowed_token']):
            self.phase='waiting_for_followup';job['resume'].clear()
            await self.send(json.dumps({'type':'session.instructions.append','event_id':'desktop-followup-'+uuid.uuid4().hex,
                'delegation_id':identity,'content':'The desktop task paused before input because the caller spoke again. Generate <|SpawnThinking|> to classify their latest request as task status, cancellation, correction or a new task. Do not claim it is still executing.'}))
        began=time.monotonic()
        while not job['resume'].is_set():
            if job['cancel'].is_set() or self.closed or time.monotonic()-began>120:raise RuntimeError('Desktop follow-up cancelled or timed out')
            await asyncio.sleep(.05)
        return packet
    async def run(self,job,identity,packet,first):
        runtime=None;state={'phase':'start','active_task':job['public']};history=[];last={};began=time.monotonic();failed=False;operation_pending=False
        self.journal.record('task_start',task_id=job['id'],revision=job['public']['revision'],delegation_ref=reference(identity),
            ask_chars=len(packet['latest_ask']['text']),history_count=len(packet.get('recent_history',[])),completed_count=len(packet.get('completed_actions',[])),fact_count=len(packet.get('verified_facts',[])))
        try:
            if hasattr(self.tools_factory,'initial_context'):
                self.phase='preparing';runtime=await self.open_runtime(job)
                last,timing=await self.execute_tool(job,'windows_list',{},prefill=True)
                state={**last,'active_task':job['public']};history.append({'tool':'windows_list','result':compact(last),'source':'prefill'})
                job['trace'].append({'tool':'windows_list','result':compact(last),'timing':timing})
                self.conversation.record_result(job['id'],job['public']['revision'],'windows_list',compact(last),read_only=True)
            for step in range(20):
                if job['cancel'].is_set() or self.closed or time.monotonic()-began>180:raise RuntimeError('Desktop task cancelled or expired')
                while not job['resume'].is_set():
                    if job['cancel'].is_set() or self.closed or time.monotonic()-began>180:raise RuntimeError('Desktop task cancelled while awaiting clarification')
                    await asyncio.sleep(.05)
                refreshed=await self.current_request_gate(job,identity,packet)
                if tuple(refreshed['request_token'])!=tuple(packet['request_token']):first=None
                packet=refreshed
                records=self.conversation.snapshot()
                packet={**packet,'verified_facts':records['verified_facts'],'completed_actions':records['completed_actions'],'uncertain_actions':records['uncertain_actions']}
                self.phase='planning';decision=None
                decision=first or await self.choose(packet,state,history,job['cancel']);first=None
                refreshed=await self.current_request_gate(job,identity,packet)
                if tuple(refreshed['request_token'])!=tuple(packet['request_token']):
                    packet=refreshed;first=None;continue
                while not job['resume'].is_set():
                    if job['cancel'].is_set() or self.closed:raise RuntimeError('Desktop task cancelled')
                    await asyncio.sleep(.05)
                if job['cancel'].is_set() or self.closed or time.monotonic()-began>180:raise RuntimeError('Desktop task cancelled or expired before dispatch')
                name,args=decision['tool'],decision['arguments']
                if name in ('task_cancel','session_end','overlay_close'):
                    job['cancel'].set()
                    if runtime:
                        async with job['operation_lock']:await asyncio.to_thread(runtime.close)
                        runtime=None;job['runtime']=None
                    if name=='task_cancel':await self.emit(identity,packet,'Desktop task cancelled. Input released.')
                    else:
                        if not self.conversation.current(packet['request_token']):return
                        self.exit_control.request_goodbye('session' if name=='session_end' else 'overlay',time.monotonic())
                        await self.emit(identity,packet,goodbye(name))
                    return
                if name=='clarify':await self.emit(identity,packet,args['question']);return
                if name=='finish':await self.emit(identity,packet,spoken_result(last,args['summary']));return
                if name=='task_status':await self.emit(identity,packet,spoken_result(self.last_result,'No desktop task is currently running. These are the last recorded results.'));return
                if runtime is None:
                    runtime=await self.open_runtime(job)
                self.phase='executing'
                operation_pending=True
                try:
                    last,timing=await self.execute_tool(job,name,args,getattr(decision,'timing',{}))
                except StaleObservation:
                    operation_pending=False
                    refresh_began=time.monotonic()
                    async with job['operation_lock']:state=await asyncio.to_thread(runtime.observe)
                    self.journal.record('stale_refresh',task_id=job['id'],tool=name,elapsed_ms=round((time.monotonic()-refresh_began)*1000,3))
                    history.append({'tool':name,'result':'Stale pre-dispatch observation; no input sent. Replan.'});continue
                operation_pending=False
                state=last;history.append({'tool':name,'arguments':args,'result':compact(last)})
                job['trace'].append({'tool':name,'result':compact(last),'timing':timing})
                self.conversation.record_result(job['id'],job['public']['revision'],name,compact(last),read_only=name in READS)
                await self.emit(identity,packet,spoken_result(last),quiet=True)
            raise RuntimeError('Desktop planning action budget exhausted')
        except Exception as error:
            failed=True;self.last_stop={'stage':'pre_dispatch' if isinstance(error,DesktopPreconditionError) else 'executing' if operation_pending else self.phase,'error_type':type(error).__name__,
                'tool':error.tool if isinstance(error,InvalidDecision) else decision['tool'] if 'decision' in locals() and decision else None,
                'reason':error.reason if isinstance(error,DesktopPreconditionError) else str(error)[:160] if self.phase=='planning' and isinstance(error,RuntimeError) else None,
                'precondition_code':error.code if isinstance(error,DesktopPreconditionError) else None,
                'validation_code':error.code if isinstance(error,InvalidDecision) else None,'validation_parameter':error.parameter if isinstance(error,InvalidDecision) else None,**task_progress(job)}
            wire=getattr(runtime,'last_operation',None) if runtime else None
            if operation_pending and wire and wire.get('tool',name) not in READS and not isinstance(error,DesktopPreconditionError):
                uncertain={'tool':name,'operation_id':wire['operation_id'],'outcome':'unknown',
                    'effects_may_have_occurred':True,'retry_allowed':False}
                self.conversation.record_result(job['id'],job['public']['revision'],name,uncertain)
                last={**last,'uncertain_operation':uncertain}
        finally:
            job['cleanup_completed']=True
            if runtime:
                try:
                    async with job['operation_lock']:await asyncio.to_thread(runtime.close)
                except Exception:job['cleanup_completed']=False
            job['runtime']=None;self.owned.discard(job['id']);self.phase='idle'
            self.conversation.finish_task(job['id'],'cancelled' if job['cancel'].is_set() else 'stopped' if failed else 'completed')
            self.completed[tuple(packet['request_token'])]=True
            if last:self.last_result=compact(last)
            while len(self.completed)>32:self.completed.pop(next(iter(self.completed)))
            stop=self.last_stop or {}
            self.journal.record('task_finish',task_id=job['id'],outcome='cancelled' if job['cancel'].is_set() else 'failed' if failed else 'completed',elapsed_ms=round((time.monotonic()-began)*1000,3),
                error_type=stop.get('error_type'),phase=stop.get('stage'),tool=stop.get('tool'),validation_code=stop.get('validation_code'),validation_parameter=stop.get('validation_parameter'),precondition_code=stop.get('precondition_code'))
        if failed and not self.closed:
            await self.emit(identity,packet,spoken_failure(job,last,self.last_stop))
    async def cancel_current(self):
        job=self.job
        if not job or job['task'].done():return
        job['cancel'].set();job['resume'].set()
        if job['runtime']:await asyncio.to_thread(job['runtime'].cancel)
        await asyncio.shield(job['task'])
    async def watch_approvals(self):
        while not self.closed:
            try:
                def poll():
                    with Connection() as conn:
                        for answer in self.approvals.drain():conn.request('approve',**answer)
                        state=conn.request('status')
                    pending=next((p for p in state.get('pending',[]) if p['session_id'] in self.owned and p['tool'] in ('desktop_control','desktop_project','shell')),None)
                    if pending:
                        pending=dict(pending);runtime=self.job.get('runtime') if self.job else None
                        app_id=pending['arguments'].get('app_id');entry=runtime.registry.entries.get(app_id) if app_id and runtime and hasattr(runtime,'registry') else None
                        pending['app_name']=entry['name'] if entry else (str(runtime.window.get('title','this app'))[:80] if runtime and runtime.window else 'this app')
                    return pending,state.get('desktop',{}).get('stopped_tasks',[])
                pending,stopped=await asyncio.to_thread(poll);self.approvals.update(pending)
                job=self.job
                if job and job['id'] in stopped:
                    job['cancel'].set();job['resume'].set()
                    if job['runtime']:await asyncio.to_thread(job['runtime'].cancel)
            except (RuntimeError,OSError):pass
            await asyncio.sleep(.2)
    async def close(self):
        try:
            self.closed=True;await self.cancel_current()
            if self.monitor:self.monitor.cancel();await asyncio.gather(self.monitor,return_exceptions=True)
            self.approvals.update(None)
        finally:
            self.journal.record('session_end',blocks=self.output_blocks,encoded_chars=self.output_chars)
            self.journal.close()
