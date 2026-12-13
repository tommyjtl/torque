"""Bounded, metadata-only desktop/voice diagnostics. Never records payloads."""
import datetime
from array import array
import base64
import binascii
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import threading
import time
import uuid

_NUMBER_FIELDS=set('call attempt revision correction_attempt elapsed_ms runtime_setup_ms capture_ms decode_ms paper_ms input_ms permission_ms window_metadata_ms checkpoint_ms tool_total_ms request_bytes image_bytes context_bytes build_ms http_ms http_status validate_ms prompt_tokens completion_tokens total_tokens reasoning_tokens history_count completed_count fact_count ask_chars timeline_start_ms timeline_end_ms delta_chars blocks encoded_chars usage_seconds characters points duration_ms close_code'.split())
_NUMBER_FIELDS.add('accessibility_ms')
_WORDS=set('phase outcome source error_type error_code reason validation_code validation_parameter precondition_code gesture'.split())
_PROTOCOL=re.compile(r'^(?:session|decision)\.[a-z_.]{1,80}$|^(?:error|info)$')

def reference(value):
    return hashlib.sha256(value.encode()).hexdigest()[:16] if isinstance(value,str) else None

def output_is_active(delta):
    """Classify received PCM for timing only; no samples are retained."""
    if not isinstance(delta,str) or len(delta)>256000:return False
    try:raw=base64.b64decode(delta,validate=True)
    except (ValueError,binascii.Error):return False
    if not raw or len(raw)%2:return False
    values=array('h');values.frombytes(raw)
    if sys.byteorder!='little':values.byteswap()
    return sum(value*value for value in values)>len(values)*(32768*.0005)**2

def error_fields(event):
    error=event.get('error',{});error=error if isinstance(error,dict) else {}
    result={}
    for source,target in (('code','error_code'),('type','error_type')):
        value=error.get(source)
        if isinstance(value,str) and re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,79}',value):result[target]=value
    param=error.get('param')
    if isinstance(param,str) and re.fullmatch(r'[a-z_][a-z0-9_.\[\]]{0,127}',param) and param.split('.')[0] in ('session','audio','content','delegation_id','event_id','type','decision'):
        result['error_param']=param
    message=str(error.get('message','')).lower()
    if error.get('code')=='missing_scope' and all(part in message for part in ('api.responses.write','history compaction','session will continue')):
        result['reason']='history_compaction_notice'
    return result

class SessionJournal:
    def __init__(self,directory,*,tools=(),enabled=True,max_bytes=1024*1024):
        self.directory=Path(directory);self.tools=set(tools);self.enabled=enabled;self.max_bytes=max_bytes
        self.lock=threading.Lock();self.fd=None;self.path=None;self.sequence=0;self.bytes=0;self.started=None;self.closed=False;self.error=None
    def start(self):
        self.close()
        with self.lock:
            self.closed=False;self.error=None;self.sequence=0;self.bytes=0;self.path=None;self.started=time.monotonic()
            if not self.enabled:return
            try:
                self.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
                info=self.directory.lstat()
                if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:raise PermissionError('Unsafe journal directory')
                stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
                self.path=self.directory/(stamp+'-'+uuid.uuid4().hex+'.jsonl')
                self.fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
            except OSError as error:self.error=type(error).__name__
    def record(self,event,**fields):
        with self.lock:
            if self.fd is None:return
            data={}
            for key,value in fields.items():
                if key in _NUMBER_FIELDS and type(value) in (int,float) and math.isfinite(value) and 0<=value<=1e12:data[key]=value
                elif key in _WORDS and isinstance(value,str) and re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,79}',value):data[key]=value
                elif key in ('task_id','operation_id') and isinstance(value,str) and re.fullmatch('[a-f0-9]{32}',value):data[key]=value
                elif key in ('delegation_ref','client_event_ref','server_event_ref','command_ref') and isinstance(value,str) and re.fullmatch('[a-f0-9]{16}',value):data[key]=value
                elif key in ('event_type','client_event_type') and isinstance(value,str) and _PROTOCOL.fullmatch(value):data[key]=value
                elif key=='tool' and isinstance(value,str) and value in self.tools:data[key]=value
                elif key=='error_param' and isinstance(value,str) and re.fullmatch(r'[a-z_][a-z0-9_.\[\]]{0,127}',value) and value.split('.')[0] in ('session','audio','content','delegation_id','event_id','type','decision'):data[key]=value
            if not re.fullmatch('[a-z_]{1,48}',event):return
            self.sequence+=1
            entry={'schema_version':1,'sequence':self.sequence,'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'at_ms':round((time.monotonic()-self.started)*1000,3),'event':event,**data}
            raw=(json.dumps(entry,separators=(',',':'))+'\n').encode()
            if self.bytes+len(raw)>self.max_bytes:self.error='SizeLimit';return
            try:
                remaining=memoryview(raw)
                while remaining:
                    written=os.write(self.fd,remaining)
                    if written<=0:raise OSError('Journal write did not advance')
                    remaining=remaining[written:]
                self.bytes+=len(raw)
                if event=='live_error':os.fsync(self.fd)
            except OSError as error:self.error=type(error).__name__
    def metadata(self):
        with self.lock:return {'file':self.path.name if self.path else None,'events':self.sequence,'bytes':self.bytes,'closed':self.closed,'error':self.error}
    def close(self):
        with self.lock:
            if self.fd is not None:
                try:os.fsync(self.fd)
                except OSError as error:self.error=type(error).__name__
                finally:os.close(self.fd);self.fd=None
            self.closed=True
