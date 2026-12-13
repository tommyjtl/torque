"""Launch the pinned small paint app with a fresh, private blank document."""
import argparse
import binascii
import json
from pathlib import Path
import re
import resource
import struct
import subprocess
import uuid
import zlib
from backend import ROOT,environment
from desktop_runtime import process_identity


def blank_png(width=360,height=240):
    if not 140<=width<=640 or not 100<=height<=400:raise ValueError('Blank canvas is outside the fixture budget')
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',binascii.crc32(kind+data)&0xffffffff)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))+
            chunk(b'IDAT',zlib.compress((b'\0'+b'\xff'*width*3)*height))+chunk(b'IEND',b''))


def launch(identifier):
    if not re.fullmatch('[a-z0-9-]{1,64}',identifier):raise ValueError('Invalid task identifier')
    binary=ROOT/'vendor/rgbpaint/root/usr/bin/rgbpaint'
    if not binary.is_file():raise RuntimeError('Prepare the private rgbPaint bundle first')
    ownership=ROOT/'evidence/rgbpaint-owned-process.json'
    if ownership.exists():
        old=json.loads(ownership.read_text())
        try:current=process_identity(old['pid'])
        except (FileNotFoundError,ProcessLookupError,RuntimeError):current=None
        if current==(old['start_tick'],old['boot_id']):raise RuntimeError('The owned paint experiment is already open')
    folder=ROOT/'runtime/rgbpaint-tasks'/identifier
    folder.mkdir(parents=True,mode=0o700)  # Refuse task/profile reuse.
    for part in ('home','config','data','cache'):(folder/part).mkdir(mode=0o700)
    document=folder/'house.png';document.write_bytes(blank_png());document.chmod(0o600)
    env=environment();env['HOME']=str(folder/'home')
    for field,part in (('XDG_CONFIG_HOME','config'),('XDG_DATA_HOME','data'),('XDG_CACHE_HOME','cache')):env[field]=str(folder/part)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    with (folder/'app.log').open('ab') as output:
        process=subprocess.Popen([str(binary),'-u','8',str(document)],env=env,
            stdin=subprocess.DEVNULL,stdout=output,stderr=output,start_new_session=True)
    tick,boot=process_identity(process.pid)
    record={'pid':process.pid,'start_tick':tick,'boot_id':boot,'input_png':str(document),'task_id':identifier}
    ownership.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    ownership.write_text(json.dumps(record,indent=2)+'\n');ownership.chmod(0o600)
    return record


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--open',action='store_true')
    parser.add_argument('--profile-id',default=None)
    args=parser.parse_args()
    if not args.open:print(json.dumps({'available':(ROOT/'vendor/rgbpaint/root/usr/bin/rgbpaint').is_file(),'window_opened':False}));return 0
    print(json.dumps(launch(args.profile_id or uuid.uuid4().hex)));return 0


if __name__=='__main__':raise SystemExit(main())
