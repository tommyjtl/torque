"""Recognize Torque-created paint documents independently of task permissions."""
import json
import os
from pathlib import Path
import re
import stat
from backend import ROOT
from desktop_runtime import process_identity

IDENTITY=('task_id','pid','start_tick','boot_id','input_png')

class PaintDocuments:
    def __init__(self,root=ROOT,*,identity_reader=process_identity,executable_reader=None):
        self.root=Path(root).resolve();self.base=self.root/'runtime/desktop-documents'
        self.binary=(self.root/'vendor/rgbpaint/root/usr/bin/rgbpaint').resolve()
        self.identity_reader=identity_reader
        self.executable_reader=executable_reader or (lambda pid:Path(f'/proc/{pid}/exe').resolve(strict=True))
    def read(self,folder):
        try:
            if folder.parent!=self.base or not re.fullmatch('[a-f0-9]{32}',folder.name):return None
            for path in (self.root/'runtime',self.base,folder):
                info=path.lstat()
                # Workspace cache parents inherit the board's group umask.
                # The document leaf and its files must still be private;
                # no cache ancestor may be world-writable.
                forbidden=0o077 if path==folder else 0o002
                if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&forbidden:return None
            fd=os.open(folder/'owner.json',os.O_RDONLY|os.O_NOFOLLOW)
            with os.fdopen(fd,'rb') as stream:
                info=os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o022 or info.st_size>4096:return None
                record=json.loads(stream.read(4097))
            document=folder/'drawing.png';info=document.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o022:return None
            if record.get('task_id')!=folder.name or record.get('input_png')!=str(document):return None
            if type(record.get('pid')) is not int or record['pid']<1:return None
            if any(not isinstance(record.get(k),str) or not record[k] for k in ('start_tick','boot_id')):return None
            return record
        except (OSError,ValueError,TypeError,AttributeError):return None
    def matches(self,window,record):
        if not window or not record or window.get('pid')!=record.get('pid'):return False
        try:
            folder=self.base/record['task_id'];stored=self.read(folder)
            if not stored or any(stored[k]!=record[k] for k in IDENTITY):return False
            label=str(window.get('wm_class','')).casefold();title=window.get('title','')
            if 'rgbpaint' not in label or not isinstance(title,str) or not title.casefold().startswith('rgbpaint '):return False
            if not title.endswith(' '+record['input_png']):return False
            if self.identity_reader(record['pid'])!=(record['start_tick'],record['boot_id']):return False
            return Path(self.executable_reader(record['pid'])).resolve()==self.binary
        except (OSError,RuntimeError,KeyError,TypeError,ValueError):return False
    def resolve(self,window):
        if not window or 'rgbpaint' not in str(window.get('wm_class','')).casefold():return None
        try:folders=sorted(self.base.iterdir(),key=lambda p:p.name)[:1024]
        except OSError:return None
        matches=[]
        for folder in folders:
            record=self.read(folder)
            if record and self.matches(window,record):matches.append(record)
        return matches[0] if len(matches)==1 else None

class DesktopPreconditionError(RuntimeError):
    code='paint_document_unverified'
    reason='The selected window is not the original verified Torque paint document.'
    def __init__(self):super().__init__(self.reason)
