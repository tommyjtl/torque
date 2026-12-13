"""Project-local, read-only MCP probe for the pinned desktop backend."""
import base64
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time

ROOT=Path(__file__).resolve().parent
READ_TOOLS={'doctor','list_windows','focused_window','list_apps','get_app_state','screenshot'}


def environment():
    private=ROOT/'vendor/debian/root'
    return {'HOME':str(Path.home()),'USER':'arduino',
        'PATH':str(private/'usr/bin')+':/usr/local/bin:/usr/bin:/bin',
        'LD_LIBRARY_PATH':str(private/'usr/lib/aarch64-linux-gnu'),'LANG':'C.UTF-8',
        'DISPLAY':':0','XAUTHORITY':str(Path.home()/'.Xauthority'),
        'XDG_RUNTIME_DIR':f'/run/user/{os.getuid()}',
        'DBUS_SESSION_BUS_ADDRESS':f'unix:path=/run/user/{os.getuid()}/bus',
        'XDG_SESSION_TYPE':'x11','XDG_CURRENT_DESKTOP':'XFCE'}


class Backend:
    def __init__(self):self.process=None;self.log=None;self.serial=0;self.buffer=bytearray();self.tools={}
    def __enter__(self):
        self.log=tempfile.TemporaryFile()
        binary=ROOT/'vendor/v0.7.47/computer-use-linux'
        self.process=subprocess.Popen([str(binary),'mcp'],env=environment(),stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=self.log,bufsize=0)
        try:
            self.request('initialize',{'protocolVersion':'2024-11-05','capabilities':{},
                'clientInfo':{'name':'Torque Phase 0','version':'0.1.0'}})
            self.send({'jsonrpc':'2.0','method':'notifications/initialized'})
            self.tools={t['name']:t for t in self.request('tools/list',{})['tools']}
            return self
        except BaseException:self.__exit__();raise
    def send(self,value):
        self.process.stdin.write(json.dumps(value,separators=(',',':')).encode()+b'\n')
    def request(self,method,params):
        self.serial+=1;identity=self.serial
        self.send({'jsonrpc':'2.0','id':identity,'method':method,'params':params})
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            if b'\n' not in self.buffer:
                if not select.select([self.process.stdout],[],[],.1)[0]:continue
                data=os.read(self.process.stdout.fileno(),65536)
                if not data:raise RuntimeError('Desktop backend ended before replying')
                self.buffer.extend(data)
                if len(self.buffer)>8*1024*1024:raise RuntimeError('Desktop result exceeded eight MiB')
                continue
            line,_,remaining=self.buffer.partition(b'\n');self.buffer=bytearray(remaining)
            result=json.loads(line)
            if result.get('id')!=identity:continue
            if 'error' in result:raise RuntimeError(str(result['error'])[:300])
            return result['result']
        raise TimeoutError('Desktop backend response timed out')
    def call(self,name,arguments=None):
        if name not in READ_TOOLS or name not in self.tools:raise ValueError('Only discovered observation tools are allowed in this probe')
        result=self.request('tools/call',{'name':name,'arguments':arguments or {}})
        if result.get('isError'):raise RuntimeError(str(result.get('content'))[:300])
        return result
    def screenshot(self,window_id,path):
        result=self.call('screenshot',{'window_id':window_id,'raise_window':False,
            'format':'png','max_width':1280,'max_height':1280,'max_bytes':2097152})
        image=next((x for x in result.get('content',[]) if x.get('type')=='image'),None)
        if image is None:raise RuntimeError('Screenshot tool returned no image')
        target=Path(path);target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        target.write_bytes(base64.b64decode(image['data'],validate=True));target.chmod(0o600)
        return {'path':str(target),'bytes':target.stat().st_size,'mime_type':image['mimeType']}
    def __exit__(self,*_):
        if self.process:
            self.process.stdin.close()
            try:self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
            self.process.stdout.close();self.process=None
        if self.log:self.log.close();self.log=None


def content_json(result):
    texts=[x['text'] for x in result.get('content',[]) if x.get('type')=='text']
    return [json.loads(x) for x in texts]
