"""Opt-in read-only source tools. No shell, writes, hidden files or credentials."""
import os
from pathlib import Path
import stat


def sensitive(name):
    name=name.lower()
    return (name.startswith('.') or name in ('credentials','secrets','id_rsa','id_ed25519') or
            name.startswith(('credentials.','secrets.')) or '.env.' in name or name.endswith(('.key','.pem','.env')))


class Workspace:
    def __init__(self,root):self.root=Path(root).resolve()

    def validate(self,name,arguments):
        if name not in ('list_directory','read_file'):raise ValueError('Tool is unavailable in this preview')
        if not isinstance(arguments,dict) or set(arguments)!={'path'} or not isinstance(arguments['path'],str):
            raise ValueError('Expected one workspace-relative path')
        raw=arguments['path']
        if len(raw)>2048 or any(ord(c)<32 for c in raw):raise ValueError('Invalid workspace path')
        requested=Path(raw)
        if requested.is_absolute() or any(sensitive(part) for part in requested.parts if part not in ('.','..')):
            raise ValueError('Hidden or credential paths are unavailable')
        path=(self.root/requested).resolve()
        if not path.is_relative_to(self.root):raise ValueError('Path is outside the workspace')
        relative=path.relative_to(self.root)
        if any(sensitive(part) for part in relative.parts):raise ValueError('Hidden or credential paths are unavailable')
        return path,str(relative)

    def execute(self,name,path,relative):
        if name not in ('list_directory','read_file'):raise ValueError('Tool is unavailable')
        if name=='list_directory':
            if not path.is_dir():raise ValueError('Path is not a directory')
            entries=[];truncated=False
            with os.scandir(path) as stream:
                for entry in stream:
                    if sensitive(entry.name) or entry.is_symlink():continue
                    if len(entries)>=100:truncated=True;break
                    entries.append({'name':entry.name,'type':'directory' if entry.is_dir(follow_symlinks=False) else 'file'})
            return {'path':relative,'entries':sorted(entries,key=lambda e:e['name']),'truncated':truncated},f'{len(entries)} entries'+(' · limited' if truncated else '')
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size>32768:raise ValueError('Read requires a regular UTF-8 file up to 32 KiB')
            raw=stream.read(32769)
        if len(raw)>32768:raise ValueError('File exceeds the read limit')
        try:text=raw.decode('utf-8')
        except UnicodeError:raise ValueError('File is not UTF-8') from None
        return {'path':relative,'content':text,'bytes':len(raw)},f'{len(raw)} bytes'
