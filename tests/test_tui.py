"""The real controller keeps authority while one terminal owner handles input."""
import argparse
import asyncio
import contextlib
import io
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'packages/session/src'),str(ROOT/'packages/device/src')]
from torque import cli,terminal,voice
try:
    from torque import tui
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
except ModuleNotFoundError:
    tui=None


class Socket:
    timeout=10
    def gettimeout(self):return self.timeout
    def settimeout(self,value):self.timeout=value


class Controller:
    def __init__(self):
        self.socket=Socket();self.calls=[];self.prompts=[];self.hold=True;self.allow=False
        self.require_approval=False;self.offer_approval=False;self.emit=False
        self.reset_wait=None
        self.state={'model':'fixture/model','workspace':'/workspace','device':{'ready':True},
            'active':False,'epoch':'one','session_id':'existing','pending':[],'maintenance':None,'outcome':'end_turn'}
    def reconnect(self):self.calls.append(('reconnect',{},threading.get_ident()))
    def request(self,op,**args):
        self.calls.append((op,args,threading.get_ident()))
        if op=='status':return dict(self.state)
        if op=='voice':return {}
        if op=='prompt':
            self.prompts.append(args);self.state['active']=True;return {'cursor':10}
        if op=='reset':
            if self.reset_wait is not None:self.reset_wait.wait(2)
            self.state['active']=False;return {'passed':True}
        if op=='approve':
            self.allow=True;self.hold=False;return {}
        if op=='events':
            time.sleep(.02)
            events=[]
            pending=[]
            if self.require_approval and self.offer_approval and not self.allow:
                pending=[{'request_id':'exact-token','session_id':'exact-session','tool':'shell','arguments':{'command':'echo check'}}]
            if not self.hold:
                self.state['active']=False
                if not self.emit:
                    events=[{'type':'engine.output','event':{'type':'text_delta','delta':text}} for text in ('alpha',' beta')]
                    self.emit=True
            return {'epoch':'one','cursor':11,'gap':False,'events':events,
                    'session':{**self.state,'pending':pending}}
        raise AssertionError(op)


@unittest.skipIf(tui is None,'Install the pinned frontend wheels to run framework tests')
class TuiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pipe_context=create_pipe_input();self.pipe=self.pipe_context.__enter__()
        self.view=tui.Frontend(input=self.pipe,output=DummyOutput())
        self.assertEqual(self.view.phase,'waiting')  # Ready requires a live input request.
        self.connection=Controller();self.committed=[]
        async def capture(text,**kwargs):self.committed.append((text,kwargs.get('accent',False)))
        self.view.print_text=capture
        self.stack=contextlib.ExitStack()
        self.args=argparse.Namespace(voice=False,permissions='ask')
        self.task=None
    async def asyncTearDown(self):
        if self.task is not None:
            self.view.close()
            await asyncio.wait_for(self.task,3)
        self.stack.close();self.pipe_context.__exit__(None,None,None)
    async def wait(self,predicate):
        async with asyncio.timeout(4):
            while not predicate():await asyncio.sleep(.01)
    async def send(self,text):
        self.pipe.send_text(text);await asyncio.sleep(.03)
    async def start(self):
        self.task=asyncio.create_task(self.view.run_async(self.connection,self.connection.state,
            self.args,cli.interactive,show_header=False))
    async def ready(self):await self.wait(lambda:self.view.pending is not None and self.view.kind=='chat')

    async def test_real_chat_keeps_paste_and_typeahead_unsent_and_preserves_exact_deltas(self):
        await self.start();await self.ready()
        await self.send('\x1b[200~one\ntwo\x1b[201~')
        self.assertEqual(self.connection.prompts,[])
        await self.send('\r');await self.wait(lambda:bool(self.connection.prompts))
        await self.send('next draft\r')
        self.connection.hold=False;await self.ready()
        self.assertEqual([p['prompt'] for p in self.connection.prompts],['one\ntwo'])
        self.assertEqual(self.view.draft.text,'next draft')
        self.assertEqual(''.join(text for text,accent in self.committed if not accent).count('alpha beta'),1)
        threads={thread for _,_,thread in self.connection.calls}
        self.assertEqual(len(threads),1);self.assertNotIn(threading.get_ident(),threads)

    async def test_approval_focus_preserves_draft_and_approves_only_the_exact_request(self):
        self.connection.require_approval=True
        await self.start();await self.ready();await self.send('work\r')
        await self.wait(lambda:bool(self.connection.prompts));await self.send('unsent draft')
        self.connection.offer_approval=True
        await self.wait(lambda:self.view.kind=='approval')
        self.assertIs(self.view.app.current_buffer,self.view.choice)
        await self.send('y\r');await self.ready()
        approvals=[args for op,args,_ in self.connection.calls if op=='approve']
        self.assertEqual(approvals,[{'request_id':'exact-token','session_id':'exact-session','allow':True}])
        self.assertEqual(self.view.draft.text,'unsent draft');self.assertEqual(len(self.connection.prompts),1)

    async def test_interrupt_routes_existing_reset_and_preserves_the_next_draft(self):
        self.connection.reset_wait=threading.Event()
        await self.start();await self.ready();await self.send('work\r')
        await self.wait(lambda:bool(self.connection.prompts));await self.send('keep draft\x03')
        await self.wait(lambda:any(op=='reset' for op,_,_ in self.connection.calls))
        self.assertEqual(self.view.phase,'stopping')
        self.connection.reset_wait.set()
        await self.ready()
        self.assertEqual([args for op,args,_ in self.connection.calls if op=='reset'],[{'blank':False}])
        self.assertEqual(self.view.draft.text,'keep draft')
        self.assertEqual(len(self.connection.prompts),1)

    async def test_detach_during_a_turn_never_resets_or_resends_it(self):
        await self.start();await self.ready();await self.send('work\r')
        await self.wait(lambda:bool(self.connection.prompts));await self.send('\x04')
        await asyncio.wait_for(self.task,2)
        self.assertFalse(any(op=='reset' for op,_,_ in self.connection.calls))
        self.assertEqual(len(self.connection.prompts),1)

    async def test_interrupt_wakes_a_blocked_reply_without_a_second_socket_reader(self):
        entered,wake=threading.Event(),threading.Event()
        original=self.connection.request
        self.connection.socket.shutdown=lambda _:wake.set()
        def request(op,**args):
            if op=='events' and self.connection.state['active']:
                entered.set();wake.wait(3)
                raise RuntimeError('Interrupted transport')
            return original(op,**args)
        self.connection.request=request
        await self.start();await self.ready();await self.send('work\r')
        await self.wait(entered.is_set)
        before=time.monotonic();await self.send('\x03');await self.ready()
        self.assertLess(time.monotonic()-before,1)
        self.assertEqual(len([op for op,_,_ in self.connection.calls if op=='reset']),1)
        self.assertEqual(len(self.connection.prompts),1)

    async def test_voice_stops_capture_then_requires_editable_review_and_cleans_up(self):
        worker=Mock();worker.process.poll.return_value=None
        mic=Mock();mic.__enter__=Mock(return_value=mic);mic.__exit__=Mock(return_value=False)
        session=voice.VoiceSession(self.connection,self.connection.state,
            worker_factory=lambda *a,**k:worker,capture_factory=lambda **k:mic)
        def record(capture,cues,seconds,stop,details,*,progress=None):
            cues.show('preparing');capture.read();cues.show('listening')
            progress({'elapsed':.4,'limit':seconds,'fraction':.5,'clipped':False})
            while not stop():time.sleep(.01)
            cues.show('closing');details['stop_reason']='enter';return b'pcm'
        def recognize(pcm,rate,worker,cues,*a,**k):
            cues.show('processing');cues.show('done');return 'heard transcript'
        self.stack.enter_context(patch.object(voice,'VoiceSession',return_value=session))
        self.stack.enter_context(patch.object(voice,'validate_runtime',return_value=Path('/runtime')))
        self.stack.enter_context(patch.object(voice,'recording',side_effect=record))
        self.stack.enter_context(patch.object(voice,'recognized',side_effect=recognize))
        self.stack.enter_context(patch.object(voice,'process_lease',return_value=contextlib.nullcontext()))
        self.stack.enter_context(patch.object(sys.stdin,'isatty',return_value=True))
        self.args.voice=True
        await self.start();await self.wait(lambda:self.view.phase=='listening');await self.send('\r')
        await self.wait(lambda:self.view.kind=='review')
        self.assertEqual(self.view.draft.text,'heard transcript')
        self.assertEqual(self.connection.prompts,[]);mic.__exit__.assert_called_once()
        await self.send('\x03');await self.ready()
        self.assertEqual(self.view.draft.text,'');worker.close.assert_called_once()
        self.assertFalse(any(op=='reset' for op,_,_ in self.connection.calls))

    async def test_voice_meter_coalesces_without_queueing_audio_or_blocking_capture(self):
        self.args.voice=False
        await self.start();await self.ready()
        self.view.voice_enabled=True;self.view.voice_available=True
        self.view.send('cue',('listening',''))
        await self.wait(lambda:self.view.phase=='listening')
        before=self.view.events.qsize()
        for index in range(1000):
            self.view.voice_progress({'elapsed':index/100.,'limit':20,'fraction':.7,'clipped':True})
        self.assertEqual(self.view.events.qsize(),before)
        await self.wait(lambda:self.view.voice_elapsed==9.99)
        panel=''.join(value for _,value in self.view.voice_panel())
        self.assertIn('Speak now',panel);self.assertIn('CLIPPING',panel)
        self.assertFalse(any(op=='voice' for op,_,_ in self.connection.calls))
        self.view.send('voice-state',('paused','input discarded'))
        await self.wait(lambda:self.view.phase=='paused')
        self.assertEqual(self.view.voice_level['fraction'],0)
        self.assertIn('Enter resumes',''.join(value for _,value in self.view.footer()))

    async def test_empty_voice_state_remains_visible_at_typed_prompt_without_history_spam(self):
        await self.start();await self.ready()
        self.view.voice_enabled=True;self.view.voice_available=True
        self.view.send('cue',('empty',''))
        await self.wait(lambda:self.view.phase=='empty')
        self.assertIn('No clear speech',''.join(value for _,value in self.view.voice_panel()))
        self.assertNotIn('No clear speech',''.join(value for _,value in self.view.conversation_text()))
        self.assertFalse(self.view.draft.read_only())

    async def test_arrow_model_picker_preserves_draft_and_esc_does_not_select(self):
        original=self.connection.request
        selected=[]
        def request(op,**args):
            if op=='model':
                self.connection.calls.append((op,args,threading.get_ident()))
                if args['action']=='list':
                    return {'ok':True,'source':'fixture','models':[
                        {'id':'fixture/model','selected':True,'eligible':True},
                        {'id':'fixture/other','selected':False,'eligible':True}]}
                selected.append(args['model_id'])
                return {'model':args['model_id'],'source':'fixture'}
            return original(op,**args)
        self.connection.request=request
        await self.start();await self.ready();await self.send('kept draft\x1bOQ')  # F2
        await self.wait(lambda:self.view.kind=='models')
        self.assertEqual(self.view.draft.text,'kept draft')
        await self.send('\x1b[B\r');await self.ready()
        self.assertEqual(selected,['fixture/other'])
        self.assertEqual(self.view.state_data['model'],'fixture/other')
        self.assertEqual(self.view.draft.text,'kept draft')
        await self.send('\x1bOQ');await self.wait(lambda:self.view.kind=='models')
        await self.send('\x1b');await self.ready()
        self.assertEqual(selected,['fixture/other'])
        self.assertEqual(self.connection.prompts,[])

    async def test_fullscreen_render_has_ogre_model_label_and_no_middle_rule(self):
        await self.start();await self.ready()
        self.assertTrue(self.view.app.full_screen)
        self.view.show_header=True
        text=''.join(value for _,value in self.view.conversation_text())
        self.assertIn('Model',text);self.assertIn('/__',text)
        self.assertFalse(any(line and set(line)=={'─'} for line in text.splitlines()))

    async def test_viewport_skips_content_measurement_and_caches_wrapped_text(self):
        from torque.tui_format import wrapped
        await self.start();await self.ready()
        self.assertTrue(self.view.body.ignore_content_width())
        self.assertTrue(self.view.body.ignore_content_height())
        wrapped.cache_clear()
        text='fixture line\n'*1500
        wrapped(text,70);before=wrapped.cache_info().hits;wrapped(text,70)
        self.assertEqual(wrapped.cache_info().hits,before+1)

    async def test_failed_display_event_exits_instead_of_leaving_input_waiting(self):
        await self.start();await self.ready()
        with patch.object(self.view,'restore_activity',side_effect=ValueError('fixture display failure')):
            self.view.send('trace',{})
            with self.assertRaisesRegex(ValueError,'fixture display failure'):
                await asyncio.wait_for(self.task,2)
        self.task=None
        self.assertTrue(self.view.closed.is_set())
        self.assertFalse(any(op=='reset' for op,_,_ in self.connection.calls))

    async def test_write_approval_is_compact_until_exact_details_are_requested(self):
        await self.start();await self.ready()
        action={'tool':'write_file','request_id':'token','session_id':'session',
                'arguments':{'path':'projects/example.py','content':'print("fixture-code")\n'*500}}
        self.view.send('approval-action',action)
        await self.wait(lambda:self.view.approval_action is action)
        self.view.kind='approval';self.view.approval_details=False
        compact=''.join(value for _,value in self.view.conversation_text())
        self.assertNotIn('fixture-code',compact)
        self.view.approval_details=True
        details=''.join(value for _,value in self.view.conversation_text())
        self.assertIn('Exact action · write_file',details)
        self.assertIn('projects/example.py',details)
        self.assertIn('fixture-code',details)
        self.assertNotIn('\\n',details)
        self.view.kind='chat'


class PresentationTests(unittest.TestCase):
    def test_thread_local_presenter_does_not_replace_normal_input_or_spinner(self):
        view=Mock()
        with terminal.presentation(view):
            terminal.read_input('review',draft='words',kind='review')
            view.read_input.assert_called_once_with('review',draft='words',kind='review')
            self.assertEqual(terminal.purple('plain'),'plain')
        self.assertIsNone(terminal.frontend())
        with patch('builtins.input',return_value='legacy'):
            self.assertEqual(terminal.read_input('> '),'legacy')


if __name__=='__main__':unittest.main()
