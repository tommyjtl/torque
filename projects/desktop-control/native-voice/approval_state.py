"""Thread-safe human approval presentation; model output cannot answer it."""
import threading

class ApprovalState:
    def __init__(self):self.lock=threading.Lock();self.pending=None;self.answers=[]
    def update(self,pending):
        with self.lock:self.pending=pending
    def snapshot(self):
        with self.lock:return dict(self.pending) if self.pending else None
    def answer(self,allow):
        with self.lock:
            if self.pending and type(allow) is bool:
                self.answers.append({'request_id':self.pending['request_id'],'session_id':self.pending['session_id'],'allow':allow})
                self.pending=None
    def drain(self):
        with self.lock:values=self.answers;self.answers=[];return values
