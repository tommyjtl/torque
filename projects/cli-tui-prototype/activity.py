"""Bounded, metadata-only activity rendering for the local live preview."""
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
            icon=(FRAMES[int(elapsed*8)%len(FRAMES)] if row.status=='active' else
                  '✓' if row.status=='success' else '✗' if row.status=='failure' else '–')
            suffix=f' · {elapsed:.1f}s'
            if row.detail:suffix+=' · '+row.detail
            if row.status=='active' and row.kind=='model' and elapsed>=8 and row.detail!='Model output started':
                suffix+=' · still waiting for output'
            if row.status=='cancelled':suffix+=' · cancelled'
            lines.append(icon+' '+row.label+suffix)
        return '\n'.join(lines)
