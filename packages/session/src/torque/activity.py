"""Bounded, metadata-only activity rendering for Torque."""
from collections import OrderedDict
from dataclasses import dataclass
import time

FRAMES='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'


def safe(value,limit=100):
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in str(value)).split())[:limit]


@dataclass
class Row:
    label:str
    started:float
    status:str='active'
    elapsed:float=0
    detail:str=''
    kind:str=''


class Activity:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.rows=OrderedDict();self.dropped=0;self.closed=False

    def update(self,event):
        if self.closed:return
        identity=safe(event.get('id',''),180)
        phase=event.get('phase')
        if not identity:return
        if phase=='start':
            if identity in self.rows:return
            self.rows[identity]=Row(safe(event.get('label','Working')),self.clock(),
                detail=safe(event.get('detail','')),kind=event.get('kind',''))
        elif phase=='update' and identity in self.rows:
            row=self.rows[identity]
            if row.status=='active':
                row.detail=safe(event.get('detail',''))
                if event.get('label'):row.label=safe(event['label'])
                if event.get('kind') in ('model','tool','approval','engine','request'):row.kind=event['kind']
        elif phase=='end' and identity in self.rows:
            row=self.rows[identity]
            if row.status!='active':return
            row.status=event.get('status') if event.get('status') in ('success','failure','cancelled','ended') else 'ended'
            row.elapsed=max(0,self.clock()-row.started);row.detail=safe(event.get('detail',''))
        while len(self.rows)>16:
            removable=next((key for key,row in self.rows.items() if row.status!='active'),None)
            if removable is None:removable=next(iter(self.rows))
            del self.rows[removable];self.dropped+=1

    def finish(self,status):
        for row in self.rows.values():
            if row.status=='active':
                row.status='cancelled' if status=='cancelled' else 'ended'
                row.elapsed=max(0,self.clock()-row.started)
        self.closed=True

    def text(self):
        lines=[]
        if self.dropped:lines.append(f'· {self.dropped} earlier activities omitted')
        now=self.clock()
        for row in self.rows.values():
            elapsed=max(0,now-row.started) if row.status=='active' else row.elapsed
            icon=('?' if row.status=='active' and row.kind=='approval' else FRAMES[int(elapsed*8)%len(FRAMES)] if row.status=='active' else
                  '✓' if row.status=='success' else '✗' if row.status=='failure' else '–')
            suffix=f' · {elapsed:.1f}s'
            if row.detail:suffix+=' · '+row.detail
            if row.status=='active' and row.kind=='model' and elapsed>=8 and row.detail!='Model output started':
                suffix+=' · still waiting for output'
            if row.status=='cancelled':suffix+=' · cancelled'
            lines.append(icon+' '+row.label+suffix)
        return '\n'.join(lines)

    def snapshot(self,turn_id,epoch):
        now=self.clock()
        return {'schema':1,'turn_id':turn_id,'epoch':epoch,'closed':self.closed,'dropped':self.dropped,
            'rows':[{'id':key,'label':row.label,'status':row.status,'kind':row.kind,'detail':row.detail,
                     'elapsed':max(0,now-row.started) if row.status=='active' else row.elapsed}
                    for key,row in self.rows.items()]}

    def restore(self,value):
        self.rows.clear();self.closed=bool(value.get('closed'));self.dropped=max(0,int(value.get('dropped',0)))
        now=self.clock()
        for data in value.get('rows',[])[:16]:
            elapsed=max(0,min(86400,float(data.get('elapsed',0))))
            status=data.get('status','ended')
            if status not in ('active','success','failure','cancelled','ended'):status='ended'
            self.rows[safe(data.get('id',''),180)]=Row(safe(data.get('label','Working')),now-elapsed,
                status,elapsed,safe(data.get('detail','')),safe(data.get('kind',''),20))


def model_event(event,model):
    """Normalize only public, content-free model lifecycle fields."""
    if not isinstance(event,dict):return None
    data=event.get('data',{})
    if not isinstance(data,dict):return None
    number=data.get('modelCallId')
    if not isinstance(number,int) or isinstance(number,bool):return None
    identity='model:'+safe(event.get('executionId','current'),120)+':'+str(number)
    kind=event.get('type')
    if kind=='model.start':
        count=data.get('messageCount')
        return {'id':identity,'kind':'model','phase':'start','label':'Model request · '+safe(model,70),
                'detail':str(count)+' context messages' if isinstance(count,int) and not isinstance(count,bool) and count>=0 else ''}
    if kind=='model.output_start':return {'id':identity,'phase':'update','detail':'Model output started'}
    if kind=='model.end':
        usage=data.get('usage') or {}
        counts=[]
        if isinstance(usage,dict):
            for key,label in (('inputTokens','in'),('outputTokens','out')):
                value=usage.get(key)
                if isinstance(value,int) and not isinstance(value,bool) and value>=0:counts.append(str(value)+' '+label)
        return {'id':identity,'phase':'end','status':'cancelled' if data.get('cancelled') else 'failure' if data.get('error') else 'success',
                'detail':' / '.join(counts)+' tokens' if counts else ''}
    return None
