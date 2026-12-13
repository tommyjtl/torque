"""Local live Modular chat, with optional read-only source tools and no board access."""
import argparse
import ast
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import sys
import tarfile
import tempfile
import urllib.request
import uuid

from conversation import ConversationPreview, Message
from activity import Activity
from workspace_tools import Workspace

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from fx_common import SetupError, discover_models, load_catalog, select_model, validate_key

CACHE=Path.home()/'.cache/torque/local-ui'
CREDENTIAL=Path.home()/'.config/torque/local-preview.env.local'


def read_credential(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd) as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600 or info.st_nlink!=1:
            raise SetupError('Credential file must be an owned regular file with mode 600')
        text=stream.read(16385)
    if len(text)>16384:raise SetupError('Credential file is too large')
    values=[]
    for line in text.splitlines():
        line=line.strip()
        if not line or line.startswith('#'):continue
        name,separator,value=line.partition('=')
        if not separator or name.strip()!='MODULAR_API_KEY':raise SetupError('Expected only MODULAR_API_KEY in the credential file')
        value=value.strip()
        if len(value)>=2 and value[0]==value[-1] and value[0] in ('"',"'"):value=value[1:-1]
        values.append(value)
    if len(values)!=1:raise SetupError('Save one MODULAR_API_KEY assignment in the private credential file')
    return validate_key(values[0])


def prepare_engine():
    """Fetch the repository's exact public package and verify its original bytes."""
    integrity=None
    for node in ast.parse((ROOT/'install/stage.py').read_text()).body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='LIBFX_INTEGRITY' for t in node.targets):
            integrity=ast.literal_eval(node.value)
    if not integrity:raise SetupError('Pinned libfx integrity is missing')
    CACHE.mkdir(parents=True,exist_ok=True,mode=0o700)
    archive=CACHE/'libfx-0.0.14.tgz'
    if not archive.exists():
        try:
            with urllib.request.urlopen('https://registry.npmjs.org/libfx/-/libfx-0.0.14.tgz',timeout=45) as response:
                data=response.read(64*1024*1024+1)
        except Exception:raise SetupError('Could not download the pinned public libfx archive') from None
        if len(data)>64*1024*1024:raise SetupError('Unexpected engine archive size')
        archive.write_bytes(data)
    if base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode()!=integrity:
        raise SetupError('libfx archive integrity mismatch; no engine was started')
    package=CACHE/'libfx-0.0.14'
    with tarfile.open(archive) as bundle:
        members=bundle.getmembers()
        for member in members:
            path=Path(member.name)
            if path.is_absolute() or '..' in path.parts or path.parts[0]!='package' or not (member.isdir() or member.isfile()):
                raise SetupError('Unsafe engine archive entry')
        if not package.exists():
            temporary=Path(tempfile.mkdtemp(prefix='engine-',dir=CACHE))
            try:
                bundle.extractall(temporary,filter='data')
                (temporary/'package').rename(package)
            finally:shutil.rmtree(temporary)
        for member in members:
            if not member.isfile():continue
            target=package/Path(*Path(member.name).parts[1:])
            if target.is_symlink() or not target.is_file() or target.read_bytes()!=bundle.extractfile(member).read():
                raise SetupError('Cached libfx differs from the pinned package')
    return package


class Backend:
    def __init__(self,key,package,models,*,workspace_tools=False):
        self.key=key;self.package=package;self.models=models
        self.directory=tempfile.TemporaryDirectory(prefix='session-',dir=CACHE)
        self.root=Path(self.directory.name)
        keyfile=self.root/'credential'
        fd=os.open(keyfile,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as stream:stream.write(key)
        self.keyfile=keyfile;self.process=None;self.worker_model=None;self.session=None
        self.error_log=tempfile.TemporaryFile()
        self.workspace=Workspace(ROOT) if workspace_tools else None

    async def receive(self,seconds=45):
        raw=await asyncio.wait_for(self.process.stdout.readline(),seconds)
        if not raw or len(raw)>256*1024:raise RuntimeError('Local engine connection ended; no prompt was retried')
        event=json.loads(raw)
        if event.get('type')=='worker.error':raise RuntimeError(str(event.get('error','Engine failed')).replace(self.key,'[REDACTED]'))
        return event

    async def start(self,model):
        if self.process is not None and self.process.returncode is None and self.worker_model==model:return
        await self.stop_worker()
        config={'libfx_path':str(self.package),'key_file':str(self.keyfile),'model':model,
                'models':self.models,'sessions_dir':str(self.root/'sessions'),'read_only_tools':self.workspace is not None}
        path=self.root/'options.json';path.write_text(json.dumps(config));path.chmod(0o600)
        self.process=await asyncio.create_subprocess_exec(shutil.which('node'),str(Path(__file__).with_name('live_worker.mjs')),str(path),
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=self.error_log,limit=256*1024,
            env={'HOME':str(Path.home()),'PATH':os.environ.get('PATH','/usr/bin:/bin'),'LANG':'en_US.UTF-8'})
        ready=await self.receive(20)
        if ready.get('type')!='worker.ready' or ready.get('backend')!='native' or ready.get('model')!=model:
            raise RuntimeError('Local native engine did not become ready')
        self.worker_model=model

    async def turn(self,prompt,model):
        if not 0<len(prompt.encode())<=32768:raise ValueError('Prompt must contain 1..32768 UTF-8 bytes')
        try:
            cold=self.process is None or self.process.returncode is not None or self.worker_model!=model
            if cold:yield {'type':'activity','id':'engine','kind':'engine','phase':'start','label':'Starting native engine'}
            await self.start(model)
            if cold:yield {'type':'activity','id':'engine','phase':'end','status':'success','detail':'Native engine ready'}
            message={'op':'prompt','prompt':prompt,'session_id':self.session,'message_id':'local_'+uuid.uuid4().hex}
            self.process.stdin.write((json.dumps(message)+'\n').encode());await self.process.stdin.drain()
            yield {'type':'activity','id':'sent','kind':'request','phase':'start','label':'Prompt sent to local engine'}
            yield {'type':'activity','id':'sent','phase':'end','status':'success'}
            while True:
                event=await self.receive()
                if event.get('type')=='turn.accepted':self.session=event['sessionId']
                elif event.get('type')=='activity':yield {**event['event'],'type':'activity'}
                elif event.get('type')=='tool.request':
                    identity='host:'+str(event.get('request_id',''))
                    name=event.get('tool')
                    yield {'type':'activity','id':identity,'kind':'tool','phase':'start','label':str(name)+' request'}
                    try:
                        if self.workspace is None:raise ValueError('Workspace tools are disabled')
                        path,relative=self.workspace.validate(name,event.get('arguments'))
                        yield {'type':'activity','id':identity,'phase':'update','label':name+' · '+relative,'detail':'Reading'}
                        value,detail=await asyncio.to_thread(self.workspace.execute,name,path,relative)
                        result={'outcome':'accepted','value':value}
                        yield {'type':'activity','id':identity,'phase':'end','status':'success','detail':detail}
                    except (ValueError,OSError):
                        result={'outcome':'denied','error':'Read denied or unavailable under the workspace policy'}
                        yield {'type':'activity','id':identity,'phase':'end','status':'failure','detail':'Blocked or unavailable'}
                    self.process.stdin.write((json.dumps({'op':'tool.result','request_id':event['request_id'],'result':result})+'\n').encode())
                    await self.process.stdin.drain()
                elif event.get('type')=='engine.output':yield event['event']
                elif event.get('type')=='turn.result':
                    result=event.get('result',{})
                    if result.get('stopReason')!='end_turn':
                        detail=result.get('error',{})
                        message=detail.get('message','Model turn did not complete normally') if isinstance(detail,dict) else str(detail)
                        raise RuntimeError(message.replace(self.key,'[REDACTED]')[:600])
                    return
        except BaseException:
            await self.stop_worker()
            raise

    async def stop_worker(self):
        process,self.process=self.process,None
        if process is not None and process.returncode is None:
            process.stdin.close()
            try:await asyncio.wait_for(process.wait(),5)
            except asyncio.TimeoutError:process.kill();await process.wait()
        self.worker_model=None

    async def close(self):
        await self.stop_worker();self.error_log.close();self.directory.cleanup()


class LivePreview(ConversationPreview):
    def __init__(self,backend,model,**kwargs):
        self.activity=None;self.activity_message=None
        super().__init__(models=list(backend.models),model=model,**kwargs)
        self.backend=backend
        self.work_indicator=False
        self.session_label='Live Modular Cloud · '+('read-only workspace tools' if backend.workspace else 'text-only')
        self.picker_label='Choose model · Modular Cloud'

    def enter(self):
        text=self.draft.text.strip()
        idle=self.task is None or self.task.done()
        if not self.model_open and idle and text in ('/voice','/approve','/new'):
            self.draft.reset(append_to_history=True)
            if text=='/new':
                self.backend.session=None;self.messages.clear();self.scroll_cursor=None
                self.notice='New local conversation'
            else:self.remember(Message('note','This preview supports chat'+(' and read-only workspace tools' if self.backend.workspace else '')+'. Microphone, writes, shell and board actions are unavailable.'))
            return
        super().enter()

    async def run_action(self,text):
        if text=='/help':
            await self.emit('Live text chat · /model or F2 chooses a model; /new starts a new conversation; /exit closes.\n'
                            'Enter sends; Alt-Enter inserts a newline; Ctrl-C stops; Page Up/Down browses history.\n'
                            +('Read-only list_directory/read_file are enabled. No writes, shell or board connection.' if self.backend.workspace else 'No tools or board connection.')+
                            '\nSession data is temporary and stays outside the repository.')
            return
        await super().run_action(text)

    async def reply(self,text):
        self.activity=Activity()
        self.activity_message=Message('activity','Preparing request')
        self.remember(self.activity_message)
        self.transition('working')
        status='failure'
        try:
            async for event in self.backend.turn(text,self.model_id):
                if event.get('type')=='activity':self.activity.update(event)
                elif event.get('type')=='text_delta':
                    if self.state!='streaming':self.transition('streaming')
                    self.stream_text+=event['delta']
                self.app.invalidate()
            status='success'
        except asyncio.CancelledError:
            status='cancelled';raise
        finally:
            self.activity.finish(status);self.activity_message.text=self.activity.text()
            self.app.invalidate()
        await self.commit_stream();self.transition('ready')

    def conversation_text(self):
        if self.activity is not None and self.activity_message is not None:
            self.activity_message.text=self.activity.text()
        return super().conversation_text()

    async def run(self):
        loop=asyncio.get_running_loop();handlers={}
        for number in (signal.SIGTERM,signal.SIGHUP):
            handlers[number]=signal.getsignal(number)
            loop.add_signal_handler(number,self.close)
        try:await super().run()
        finally:
            for number,handler in handlers.items():
                loop.remove_signal_handler(number);signal.signal(number,handler)


async def run(args):
    key=read_credential(args.credential_file)
    package=await asyncio.to_thread(prepare_engine)
    catalog=load_catalog()
    visible=await asyncio.to_thread(discover_models,key)
    selected=select_model(catalog,visible)
    models={name:{'contextWindow':value['context_window'],'maxOutputTokens':2048,
                  'supportsToolUse':value['supports_tool_use'],'supportsVision':value['supports_vision']}
            for name,value in catalog['provider']['model_metadata'].items() if name in visible}
    backend=Backend(key,package,models,workspace_tools=args.workspace_tools)
    try:
        if args.check:
            await backend.start(selected)
            print(json.dumps({'native_backend':True,'visible_known_models':list(models),'selected':selected,'host_tools':2 if args.workspace_tools else 0}))
        else:
            preview=LivePreview(backend,selected,color=None if args.color=='auto' else args.color=='always')
            await preview.run()
    finally:await backend.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credential-file',type=Path,default=CREDENTIAL)
    parser.add_argument('--color',choices=('auto','always','never'),default='auto')
    parser.add_argument('--check',action='store_true',help='Check discovery/native startup without inference')
    parser.add_argument('--workspace-tools',action='store_true',help='Enable bounded read-only workspace listing/reading')
    args=parser.parse_args()
    if not args.check and (not sys.stdin.isatty() or not sys.stdout.isatty()):
        parser.error('Live chat requires a terminal; use preview.py --live or --check')
    try:asyncio.run(run(args))
    except (SetupError,RuntimeError,OSError,ValueError) as error:
        # Expected errors contain controlled diagnostics; no response bodies or key values.
        message=str(error) if isinstance(error,(SetupError,RuntimeError)) else type(error).__name__
        print('Local preview: '+message,file=sys.stderr);return 1
    except KeyboardInterrupt:return 130
    return 0


if __name__=='__main__':raise SystemExit(main())
