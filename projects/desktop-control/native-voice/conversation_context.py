"""Bounded session memory, provisional captions and versioned backend context.

No transcript persistence, model calls, permission decisions or desktop actions.
Task interpretations are supplied explicitly by a backend, never guessed from
a pause or substituted for the user's exact words.
"""
import copy
import math
import threading
import time
import uuid

BACKCHANNELS={'sure','okay','ok','mhm','uh huh','right','yeah','yep'}

class ConversationContext:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.lock=threading.RLock();self.reset()
    def reset(self):
        with self.lock:
            self.session=uuid.uuid4().hex;self.began=self.clock();self.messages=[];self.seen=set()
            self.sequence=0;self.revision=0;self.task=None;self.facts=[];self.actions=[];self.uncertain_actions=[];self.omitted=0
    def _text(self,message):return ''.join(part['text'] for part in sorted(message['parts'],key=lambda p:(p['start_ms'],p['sequence'])))
    def _latest_user(self):
        users=[m for m in self.messages if m['role']=='user']
        return max(users,key=lambda m:m['start_ms']) if users else None
    def _token(self):
        user=self._latest_user()
        return (self.session,self.revision,user['id'] if user else None)
    def observe(self,event,now=None):
        roles={'session.input_transcript.delta':'user','session.output_transcript.delta':'assistant'}
        role=roles.get(event.get('type'));delta=event.get('delta')
        if not role or not isinstance(delta,str) or not delta:return
        now=self.clock() if now is None else now
        start=event.get('start_ms',round((now-self.began)*1000));end=event.get('end_ms',start)
        if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=3600000 for v in (start,end)) or end<start:return
        with self.lock:
            identity=event.get('event_id')
            if isinstance(identity,str):
                if identity in self.seen:return
                if len(identity)<=256:self.seen.add(identity)
            if len(self.seen)>2048:self.seen=set()
            own=[m for m in self.messages if m['role']==role and m['start_ms']<=start]
            message=max(own,key=lambda m:m['start_ms']) if own else None
            if message:
                between=[m for m in self.messages if m['role']!=role and message['start_ms']<m['start_ms']<=start]
                gap=start-message['end_ms']
                # A short backchannel does not split the caller's sentence.
                answered=any(self._text(m).strip(' .,!?').casefold() not in BACKCHANNELS for m in between)
                new=bool(between and gap>500 and answered)
                # An assistant reply after the latest caller utterance belongs
                # to a new exchange. Overlapping output remains with its old one.
                if role=='assistant' and between and gap>500:new=True
                if new:message=None
            if message is None:
                message={'id':uuid.uuid4().hex,'role':role,'start_ms':start,'end_ms':end,'parts':[],
                    'revision':0,'received_at':now,'truncated':False}
                self.messages.append(message)
            self.sequence+=1
            message['parts'].append({'text':delta[:8192],'start_ms':start,'end_ms':end,'sequence':self.sequence})
            message['start_ms']=min(message['start_ms'],start);message['end_ms']=max(message['end_ms'],end)
            message['received_at']=now;message['revision']+=1
            if len(delta)>8192:message['truncated']=True
            while sum(len(p['text']) for p in message['parts'])>8192 or len(message['parts'])>256:
                message['parts'].pop(0);message['truncated']=True
            if role=='user':self.revision+=1
            self.messages.sort(key=lambda m:m['start_ms'])
            while len(self.messages)>32 or sum(len(self._text(m)) for m in self.messages)>32768:
                self.messages.pop(0);self.omitted+=1
    def _public(self,message):
        return {k:message[k] for k in ('id','role','start_ms','end_ms','revision','truncated')}|{
            'text':self._text(message),'provisional':message['role']=='user' and self.clock()-message['received_at']<.6}
    def captions(self):
        with self.lock:
            user=self._latest_user();outputs=[m for m in self.messages if m['role']=='assistant']
            # Hide the previous answer immediately for a new ask. Late fragments
            # retain their original timeline position instead of filling this row.
            if user:outputs=[m for m in outputs if m['start_ms']>=user['start_ms']]
            reply=max(outputs,key=lambda m:m['start_ms']) if outputs else None
            return {'input_text':self._text(user) if user else '', 'output_text':self._text(reply) if reply else ''}
    def snapshot(self):
        with self.lock:
            user=self._latest_user();history=[self._public(m) for m in self.messages if m is not user][-6:]
            # The display is independent of this backend packet. Exact wording
            # and task interpretations have distinct fields and provenance.
            return copy.deepcopy({'schema_version':1,'request_token':self._token(),
                'latest_ask':self._public(user) if user else None,
                'recent_history':history,'history_omitted':self.omitted+max(0,len(self.messages)-len(history)-(1 if user else 0)),
                'current_task':self.task,'verified_facts':self.facts[-4:],'completed_actions':self.actions[-8:],
                'uncertain_actions':self.uncertain_actions[-8:]})
    def settled(self,seconds=.6):
        with self.lock:
            user=self._latest_user()
            return bool(user and self.clock()-user['received_at']>=seconds)
    def current(self,token):
        with self.lock:return tuple(token)==self._token()
    def begin_task(self,identity,packet,interpretation):
        with self.lock:
            if not packet.get('latest_ask') or not self.current(packet['request_token']):return False
            self.task={'id':identity,'version':1,'status':'pending','interpretation':interpretation[:2048],
                'request_token':packet['request_token'],'source_requests':[packet['latest_ask']]}
            return True
    def revise_task(self,token,interpretation):
        """Explicit backend refinement; a side question alone cannot rewrite it."""
        with self.lock:
            if not self.task or not self.current(token):return False
            user=self._latest_user()
            if not user or user['truncated']:return False
            self.task['version']+=1;self.task['interpretation']=interpretation[:2048]
            self.task['request_token']=self._token();self.task['status']='pending'
            self.task['source_requests']=(self.task['source_requests']+[self._public(user)])[-8:]
            return True
    def complete_lookup(self,identity,packet,facts):
        with self.lock:
            self.facts=(self.facts+[{'source':'desktop_shortcut_reader','request_token':packet['request_token'],
                'observed_at':self.clock(),'data':copy.deepcopy(facts)}])[-4:]
            if self.task and self.task['id']==identity:self.task['status']='completed'
            return self.current(packet['request_token'])
    def metadata(self):
        with self.lock:
            return {'messages':len(self.messages),'request_revision':self.revision,
                'history_omitted':self.omitted,'task_version':self.task['version'] if self.task else 0,
                'verified_lookups':len(self.facts)}
    def record_result(self,task_id,revision,tool,result,read_only=False):
        """Trusted runtime receipts, separate from model-generated statements."""
        with self.lock:
            record={'source':'desktop_runtime','task_id':task_id,'task_revision':revision,
                'tool':tool,'observed_at':self.clock(),'data':copy.deepcopy(result)}
            self.facts=(self.facts+[record])[-4:]
            if result.get('outcome')=='unknown':self.uncertain_actions=(self.uncertain_actions+[record])[-8:]
            elif not read_only:self.actions=(self.actions+[record])[-8:]
            if self.task and self.task['id']==task_id:self.task['status']='executing'
    def finish_task(self,task_id,status):
        if status not in ('completed','cancelled','stopped','needs_clarification'):raise ValueError('Unknown task outcome')
        with self.lock:
            if self.task and self.task['id']==task_id:self.task['status']=status
