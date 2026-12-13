"""Terminal rendering/input owner; the existing controller owns IPC and effects."""
import asyncio
import json
from collections import deque
from concurrent.futures import Future, TimeoutError as FutureTimeout
from contextlib import redirect_stdout, redirect_stderr
import os
from pathlib import Path
import queue
import signal
import socket
import sys
import threading
import time

from prompt_toolkit import Application
from prompt_toolkit.application import run_in_terminal
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import ConditionalContainer, HSplit, Layout, Window
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.output import ColorDepth
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth

from . import terminal
from .tui_view import ConversationView
from .tui_voice import CAPTURE_PHASES,PAUSED_PHASES

STYLE=Style.from_dict({'accent':'#af87ff','muted':'#888888','rule':'#444444'})
FRAMES='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'


def supported():
    try:
        '╭─⠋'.encode(sys.stdout.encoding or 'utf-8')
        return os.isatty(sys.stdin.fileno()) and os.isatty(sys.stdout.fileno())
    except (AttributeError,OSError,ValueError,UnicodeError,LookupError):return False


def header(state,columns):
    path=str(Path(state['workspace']).expanduser())
    home=str(Path.home())
    if path==home or path.startswith(home+os.sep):path='~'+path[len(home):]
    rows=[('Torque',state['model']),('Workspace',path),
          ('Device','ready' if state['device']['ready'] else str(state['device']['error']))]
    def wrap(text,width):
        result=[''];used=0
        for char in text:
            size=get_cwidth(char)
            if used+size>width:result.append('');used=0
            result[-1]+=char;used+=size
        return result
    budget=max(1,columns-1)
    if budget<20:
        return FormattedText([(style,line+'\n') for key,value in rows
            for text,style in ((key,'class:accent'),(value,'')) for line in wrap(text,budget)])
    key_width=max(get_cwidth(key) for key,_ in rows)
    value_width=min(max(get_cwidth(value) for _,value in rows),budget-key_width-7)
    parts=[('class:rule','╭'+'─'*(key_width+2)+'┬'+'─'*(value_width+2)+'╮\n')]
    for key,value in rows:
        for index,line in enumerate(wrap(value,value_width)):
            parts.extend([('class:rule','│ '),('class:accent',(key if index==0 else '').ljust(key_width)),
                ('class:rule',' │ '),('class:accent' if key=='Torque' else '',
                line+' '*(value_width-get_cwidth(line))),('class:rule',' │\n')])
    parts.append(('class:rule','╰'+'─'*(key_width+2)+'┴'+'─'*(value_width+2)+'╯\n'))
    return FormattedText(parts)


class Stream:
    encoding='utf-8'
    def __init__(self,view):self.view=view
    def write(self,text):
        if text:self.view.send('text',text)
        return len(text)
    def flush(self):pass
    def isatty(self):return True


class Connection:
    """Only the controller thread uses this socket, including timeout/reconnect."""
    def __init__(self,connection,view):
        self.connection=connection;self.view=view
        self.lock=threading.Lock();self.inflight=None
    @property
    def socket(self):return self.connection.socket
    def reconnect(self):return self.connection.reconnect()
    def abort(self):
        # Wake a blocking read without issuing another IPC request. Only the
        # controller consumes the reply or reconnects the discarded stream.
        with self.lock:
            if self.inflight is not None:
                try:self.inflight.shutdown(socket.SHUT_RDWR)
                except (OSError,AttributeError):pass
    def request(self,op,**arguments):
        release=op=='voice' and arguments.get('action')=='release'
        with self.lock:
            if not release:self.view.check_interrupt()
            self.inflight=self.connection.socket
        try:
            try:result=self.connection.request(op,**arguments)
            except (RuntimeError,OSError):
                if not release:self.view.check_interrupt()
                raise
        finally:
            with self.lock:self.inflight=None
        if not release:self.view.check_interrupt()
        return result


class Activity:
    enabled=True
    def __init__(self,view,text='Working',*,active=True,**_):
        self.view=view;self.text=text;self.active=active
    def __enter__(self):
        if self.active:self.resume()
        return self
    def resume(self,*,new_line=False):
        if new_line:self.view.send('text','\n')
        self.active=True;self.view.send('activity',self.text)
    def pause(self):
        self.active=False;self.view.send('activity',None)
    def close(self):self.pause()
    def __exit__(self,*_):self.close()


class Frontend(ConversationView):
    def __init__(self,*,input=None,output=None):
        self.events=queue.Queue(maxsize=256)
        self.local_events=deque()
        self.interrupted=threading.Event();self.closed=threading.Event()
        self.recording_done=threading.Event()
        self.voice_progress_lock=threading.Lock();self.latest_voice_progress=None
        self.pending=None;self.kind=None;self.phase='waiting';self.notice=''
        self.transport=None
        self.live='';self.started=time.monotonic();self.exit_code=0
        self.draft=Buffer(multiline=True,history=InMemoryHistory(),read_only=Condition(
            lambda:self.phase in ('loading','preparing','opening','listening','closing','recognizing','stopping')))
        self.choice=Buffer(multiline=False)
        self.setup_view(input=input,output=output,color='NO_COLOR' not in os.environ)

    def send(self,kind,value=None):
        while True:
            try:self.events.put((kind,value),timeout=.1);return
            except queue.Full:
                if not self.app.is_running:return

    def check_interrupt(self):
        if self.closed.is_set():raise EOFError
        if self.interrupted.is_set():self.interrupted.clear();raise KeyboardInterrupt

    def wait(self,future):
        while True:
            self.check_interrupt()
            try:return future.result(timeout=.1)
            except FutureTimeout:pass

    def read_input(self,prompt,*,draft=None,kind='chat'):
        result=Future();self.send('input',(result,prompt,draft,kind))
        try:return self.wait(result)
        finally:result.cancel()

    def choose_model(self,result):
        future=Future();self.send('models',(future,result))
        try:return self.wait(future)
        finally:future.cancel()

    def begin_voice(self):
        result=Future();self.recording_done.clear();self.send('begin_voice',result)
        try:return self.wait(result)
        finally:result.cancel()

    def voice_progress(self,value):
        # Capture never blocks on terminal rendering. Retain only the newest
        # scalar measurement; PCM never enters the UI queue or daemon.
        with self.voice_progress_lock:
            self.latest_voice_progress={key:value[key] for key in ('elapsed','limit','fraction','clipped')}

    def consume_voice_progress(self):
        with self.voice_progress_lock:
            value,self.latest_voice_progress=self.latest_voice_progress,None
        if value is not None and self.phase=='listening':
            self.voice_elapsed=value['elapsed'];self.voice_limit=value['limit']
            self.voice_level={'fraction':value['fraction'],'clipped':value['clipped']}
            self.app.invalidate()

    def spinner(self,*args,**kwargs):return Activity(self,*args,**kwargs)

    def set_phase(self,phase):
        if self.phase!=phase:self.started=time.monotonic()
        if phase!='listening':self.voice_level={'fraction':0.,'clipped':False}
        self.phase=phase;self.notice='';self.app.invalidate()

    def status(self):
        elapsed=max(0,int(time.monotonic()-self.started))
        spinner=FRAMES[int((time.monotonic()-self.started)*8)%len(FRAMES)]
        labels={'ready':'Ready','review':'Review transcript','approval':'Approval required','choice':'Choose',
            'working':f'{spinner} Working · {elapsed}s','receiving':'Receiving reply',
            'loading':f'{spinner} Loading speech model','preparing':'Keep quiet · microphone preparing',
            'opening':'Opening sweep →','listening':'Listening · Enter finishes',
            'closing':'Recording ended ←','recognizing':f'{spinner} Recognizing speech · {elapsed}s',
            'stopping':'Stopping · waiting for cleanup','waiting':'Waiting'}
        left=labels.get(self.phase,self.phase)
        right=self.notice or ('y / N · Enter decides' if self.kind=='approval' else
            'Edit · Enter sends · Ctrl-C discards' if self.kind=='review' else
            'Enter sends · Alt-Enter newline · Ctrl-D exits' if self.pending else 'Ctrl-C stops')
        width=max(1,self.app.output.get_size().columns-1)
        room=width-get_cwidth(left)-3
        result=[('class:accent',left)]
        if room>8:
            if get_cwidth(right)>room:right=right[:room-1]+'…'
            result.extend([('', ' '*max(2,width-get_cwidth(left)-get_cwidth(right))),('class:muted',right)])
        return result

    def live_preview(self):
        budget=max(1,self.app.output.get_size().columns-2)*4
        used=0;chars=[]
        for char in reversed(self.live):
            used+=get_cwidth(char)
            if used>budget:break
            chars.append(char)
        return ''.join(reversed(chars))

    def bindings(self):
        keys=KeyBindings()
        @keys.add('enter')
        def enter(event):
            if self.kind=='models':self.submit_model(True);return
            if self.phase=='listening':self.recording_done.set();return
            if self.pending is not None and self.pending.done():self.pending=None
            if self.pending is None:self.notice='Draft retained · wait for completion';return
            buffer=self.choice if self.kind in ('approval','choice') else self.draft
            text=buffer.text
            if text:self.local_events.append(('echo','> '+text+'\n'))
            future,self.pending=self.pending,None
            self.kind=None
            buffer.reset(append_to_history=True)
            self.app.layout.focus(self.editor)
            self.set_phase('working' if text.strip() else 'waiting')
            future.set_result(text)
        @keys.add('escape','enter')
        def newline(event):
            if event.app.current_buffer is self.draft and not self.draft.read_only():self.draft.insert_text('\n')
        @keys.add('c-c')
        def cancel(event):self.cancel()
        @keys.add('c-d')
        def eof(event):
            buffer=event.app.current_buffer
            if buffer.text:
                if not buffer.read_only():buffer.delete()
            else:self.close()
        return keys

    def cancel(self):
        if self.pending is not None and self.pending.done():self.pending=None
        if self.pending is not None:
            future,self.pending=self.pending,None
            if self.kind not in ('approval','choice','models'):self.draft.reset()
            self.kind=None;self.choice.reset();self.app.layout.focus(self.editor)
            future.set_exception(KeyboardInterrupt())
        elif self.phase!='stopping':
            self.interrupted.set()
            if self.transport:self.transport.abort()
        self.set_phase('stopping')

    def close(self,code=0):
        self.exit_code=code;self.closed.set()
        if self.transport:self.transport.abort()
        if self.pending is not None:
            future,self.pending=self.pending,None
            if not future.done():future.set_exception(EOFError())
        self.set_phase('stopping')

    async def print_text(self,text,*,accent=False,role=None):
        if accent:
            if self.trace_message is not None:self.trace_message.text=self.trace.text()
            from .activity import Activity as Trace
            self.trace=Trace();self.trace_id=None;self.trace_message=None
        await self.display_text(text,accent=accent,role=role)

    async def append(self,text):
        self.live+=text
        # Only a bounded unfinished line is retained in the renderer. Complete
        # lines go to scrollback once; status events never discard text deltas.
        if '\n' in self.live or len(self.live)>8192:
            if '\n' in self.live:complete,tail=self.live.rsplit('\n',1);complete+='\n'
            else:complete,tail=self.live,''
            self.live=tail
            await self.print_text(complete)
        self.app.invalidate()

    async def pump(self):
        try:await self._pump()
        except asyncio.CancelledError:raise
        except Exception as error:
            self.closed.set()
            if self.app.is_running and not self.app.is_done:self.app.exit(exception=error)

    async def _pump(self):
        while True:
            try:
                kind,value=self.local_events.popleft() if self.local_events else self.events.get_nowait()
            except queue.Empty:
                self.consume_voice_progress()
                await asyncio.sleep(.02);continue
            if kind in ('text','echo'):
                if kind=='echo':
                    if self.live:await self.print_text(self.live);self.live=''
                    await self.print_text(value,accent=True)
                else:await self.append(value)
            elif kind=='assistant':
                await self.print_text(value,role='assistant')
            elif kind=='trace':
                self.restore_activity(value)
            elif kind=='turn-finished':
                if self.assistant_message is not None:
                    self.assistant_message.elapsed=max(0,int(time.monotonic()-self.turn_started))
                    self.app.invalidate()
            elif kind=='approval-action':
                self.approval_action=value;self.approval_details=False
                arguments=value.get('arguments',{})
                name=str(value.get('tool','tool'))
                path=arguments.get('path')
                summary='Approval needed · '+name
                if isinstance(path,str):summary+=' · '+json.dumps(path,ensure_ascii=False)
                content=arguments.get('content')
                if isinstance(content,str):
                    try:summary+=' · '+str(len(content.encode()))+' bytes'
                    except UnicodeError:summary+=' · invalid UTF-8 content'
                else:
                    details=json.dumps(arguments,ensure_ascii=False)
                    summary+='\n'+details if len(details)<=240 else ' · Tab to review full arguments'
                await self.print_text(summary+'\n')
            elif kind=='model-changed':
                self.state_data={**self.state_data,'model':value};self.app.invalidate()
            elif kind=='models':
                future,result=value
                if future.done():continue
                self.model_items=[row for row in result.get('models',[]) if row.get('eligible',True)]
                if self.closed.is_set():future.set_exception(EOFError());continue
                if not self.model_items:
                    future.set_result('');await self.append('No eligible models are available.\n');continue
                self.model_index=next((i for i,row in enumerate(self.model_items) if row.get('selected')),0)
                self.pending=future;self.kind='models';self.set_phase('models')
                self.app.layout.focus(self.model_control)
            elif kind=='input':
                future,prompt,draft,self.kind=value
                if future.done():self.kind=None;continue
                if self.closed.is_set():future.set_exception(EOFError());continue
                self.pending=future
                if self.kind!='approval':self.approval_details=False
                if draft is not None:self.draft.set_document(Document(draft,len(draft)),bypass_readonly=True)
                self.choice_prompt=prompt;self.choice.reset()
                self.app.layout.focus(self.chooser if self.kind in ('approval','choice') else self.editor)
                self.set_phase((self.phase if self.voice_enabled and self.phase in PAUSED_PHASES else 'ready') if self.kind=='chat' else self.kind)
            elif kind=='begin_voice':
                if value.done():continue
                allowed=not self.draft.text and not self.closed.is_set()
                if allowed:
                    with self.voice_progress_lock:self.latest_voice_progress=None
                    self.voice_elapsed=0.;self.voice_stop_reason='';self.set_phase('preparing')
                value.set_result(allowed)
            elif kind=='voice-state':
                name,detail=value
                if name=='limit':self.voice_stop_reason='time-limit';self.app.invalidate();continue
                if name=='unavailable':self.voice_available=False;name='voice-error'
                if name in PAUSED_PHASES:
                    self.voice_detail=' '.join(detail.split())[:240];self.set_phase(name)
            elif kind=='cue':
                if self.phase=='stopping':continue
                name,detail=value
                phase={'processing':'recognizing','done':'waiting','empty':'empty','error':'voice-error'}.get(name,name)
                if phase in ('loading','preparing','opening','listening','closing','recognizing','waiting','ready'):
                    self.set_phase(phase)
                elif phase in PAUSED_PHASES:self.set_phase(phase)
            elif kind=='activity':
                if self.phase=='stopping':continue
                if value=='Recognizing speech':self.set_phase('recognizing')
                elif not (value is None and self.phase=='recognizing'):
                    self.set_phase('working' if value else 'receiving')
            elif kind=='done':
                if self.live:await self.print_text(self.live);self.live=''
                self.app.exit(result=self.exit_code or value);return

    async def run_async(self,connection,state,args,controller,*,show_header=True):
        self.show_header=show_header
        self.state_data=state
        self.voice_enabled=bool(getattr(args,'voice',False));self.voice_available=self.voice_enabled
        if state.get('active') and state.get('activity'):self.restore_activity(state['activity'])
        proxy=Connection(connection,self)
        self.transport=proxy
        stream=Stream(self)
        def work():
            result=0
            try:
                with terminal.presentation(self),redirect_stdout(stream),redirect_stderr(stream):
                    result=controller(proxy,state,args)
            except EOFError:pass
            except (RuntimeError,OSError,ValueError) as error:self.send('text','torque: '+str(error)+'\n');result=1
            except BaseException as error:
                result=130 if isinstance(error,KeyboardInterrupt) else 1
                self.send('text','Torque frontend stopped: '+type(error).__name__+'\n')
            finally:self.send('done',result)
        worker=threading.Thread(target=work,name='torque-frontend-controller')
        def start():
            self.app.create_background_task(self.pump());worker.start()
        try:return await self.app.run_async(pre_run=start)
        finally:
            self.closed.set()
            if self.pending is not None and not self.pending.done():self.pending.set_exception(EOFError())
            if worker.ident is not None:await asyncio.to_thread(worker.join)


def run(connection,state,args,controller):
    view=Frontend()
    async def main():
        loop=asyncio.get_running_loop();previous={}
        for number in (signal.SIGHUP,signal.SIGTERM,signal.SIGINT):
            previous[number]=signal.getsignal(number)
            loop.add_signal_handler(number,view.close,128+number)
        try:return await view.run_async(connection,state,args,controller)
        finally:
            for number,handler in previous.items():
                loop.remove_signal_handler(number);signal.signal(number,handler)
    return asyncio.run(main())
