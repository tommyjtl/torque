"""Voice drafts, worker lifetimes and session cues without live microphone capture."""
import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'packages/session/src'),str(ROOT/'packages/device/src')]
from torque import cli,voice
from torque.device import Device
from torque.animations import echo_ring,column_sweep,recognition_dots
from torque.speech.cues import rows
from torque import Frame
from test_status_display import board


class VoiceCueTests(unittest.TestCase):
    def setUp(self):
        self.device=Device(ROOT/'assets/status.json',lambda _:None)
        self.device.board=self.board=board();self.device.error=None

    def test_claim_is_idempotent_and_disconnect_restores_normal_status(self):
        self.device.voice('a','claim')
        self.assertEqual(self.board.matrix.calls[-1],('play',4,0))
        self.assertEqual(self.board.matrix.clips[4],(echo_ring(4),50))
        count=len(self.board.matrix.calls)
        self.device.voice('a','claim');self.device.voice('a','state','ready')
        self.assertEqual(len(self.board.matrix.calls),count)
        self.device.release('a');self.device.render()
        self.assertEqual(self.board.matrix.calls[-1],('play',1,0))
        self.assertFalse(self.device.status()['voice_mode'])

    def test_only_claiming_client_can_change_voice_cues(self):
        self.device.voice('a','claim')
        with self.assertRaises(RuntimeError):self.device.voice('b','claim')
        with self.assertRaises(RuntimeError):self.device.voice('b','state','listening')
        self.device.voice('b','release')
        self.assertTrue(self.device.status()['voice_mode'])
        with self.assertRaises(ValueError):self.device.voice('a','state','arbitrary')

    def test_recording_and_review_cues_do_not_take_device_ownership(self):
        self.device.voice('a','claim')
        for cue in ('preparing','listening','done'):
            self.device.voice('a','state',cue)
            self.assertEqual(self.board.matrix.frame,Frame.from_rows(rows(cue)))
            self.assertFalse(self.board.matrix.playing)
            self.assertIsNone(self.device.owner)
        for cue,slot,repeat in (('opening',5,1),('closing',6,1),('processing',7,0)):
            self.device.voice('a','state',cue)
            self.assertEqual(self.board.matrix.calls[-1],('play',slot,repeat))
            self.assertIsNone(self.device.owner)
        self.device.voice('a','state','error')
        self.assertEqual(self.board.matrix.calls[-1],('play',3,0))

    def test_retained_drawing_program_and_failed_reset_keep_priority(self):
        for field,value in (('intent',{'retained':True}),('owner','program'),('maintenance',True),('reset_fault',True)):
            with self.subTest(field=field):
                setattr(self.device,field,value)
                if field=='maintenance':
                    with self.assertRaises(RuntimeError):self.device.voice('a','claim')
                else:
                    self.device.voice('a','claim');self.device.voice('a','state','listening')
                self.assertFalse(self.board.matrix.calls)
                self.assertEqual(getattr(self.device,field),value)
                self.device.release('a')
                setattr(self.device,field,False if field in ('maintenance','reset_fault') else None)

    def test_agent_work_and_permission_wait_override_voice_ready(self):
        self.device.voice('a','claim')
        self.device.set_state('working');self.device.render()
        self.assertEqual(self.board.matrix.calls[-1],('play',2,0))
        self.device.voice('a','state','listening')
        self.assertEqual(self.board.matrix.calls[-1],('play',2,0))
        self.device.set_state('waiting');self.device.render()
        self.assertEqual(self.board.matrix.frame,Frame.from_rows(self.device.frames['waiting']))

    def test_program_cache_replacement_reloads_echo_without_stealing_it(self):
        self.device.voice('a','claim')
        self.device.request('program','acquire',{})
        self.board.matrix.clips={};before=len(self.board.matrix.calls)
        self.device.voice('a','state','ready')
        self.assertEqual(len(self.board.matrix.calls),before)
        self.device.request('program','release',{})
        self.assertEqual(self.board.matrix.clips[4],(echo_ring(4),50))


class Connection:
    def __init__(self):
        self.state={'epoch':'one','model':'fixture','workspace':'/workspace','session_id':'history',
                    'active':False,'pending':[],'maintenance':None,'device':{'ready':True,'owner':None}}
        self.calls=[];self.fail_prompt=None
    def request(self,op,**args):
        self.calls.append((op,args))
        if op=='status':return self.state
        if op=='voice':return {'enabled':args['action']!='release'}
        if op=='prompt':
            if self.fail_prompt:raise self.fail_prompt
            return {'cursor':10}
        raise AssertionError(op)
    def reconnect(self):self.calls.append(('reconnect',{}))
    def __enter__(self):return self
    def __exit__(self,*_):pass


class VoiceLifetimeTests(unittest.TestCase):
    def setUp(self):
        self.connection=Connection();self.now=0;self.created=[]
        def factory(root,**options):
            worker=Mock();worker.process.poll.return_value=None
            self.created.append((worker,options));return worker
        self.session=voice.VoiceSession(self.connection,self.connection.state,worker_factory=factory,clock=lambda:self.now)

    def test_warm_worker_reused_then_refreshed_before_absolute_timeout(self):
        with patch.object(voice,'validate_runtime',return_value=Path('/runtime')),contextlib.redirect_stdout(io.StringIO()):
            self.session.start();self.session.ensure_worker()
            self.assertEqual(len(self.created),1)
            self.assertEqual(self.created[0][1],{'live_lease':False})
            self.now=91;self.session.ensure_worker()
            self.assertEqual(len(self.created),2);self.created[0][0].close.assert_called_once()
            self.created[1][0].process.poll.return_value=-14
            self.session.ensure_worker();self.assertEqual(len(self.created),3)
            self.session.close()
        self.assertEqual(self.connection.calls[-1][1]['action'],'release')

    def test_restart_rejects_input_without_a_prompt_request(self):
        self.connection.state['epoch']='two'
        with self.assertRaisesRegex(RuntimeError,'restarted'):self.session.collect()
        self.assertFalse(any(op=='prompt' for op,_ in self.connection.calls))

    def test_failed_capture_closes_microphone_and_worker(self):
        mic=Mock();mic.__enter__=Mock(return_value=mic);mic.__exit__=Mock(return_value=False)
        self.session.capture_factory=Mock(return_value=mic)
        with patch.object(voice,'recording',side_effect=KeyboardInterrupt),contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):self.session.collect()
        mic.__exit__.assert_called_once();self.created[0][0].close.assert_called_once()
        self.assertIsNone(self.session.worker)

    def test_collect_uses_active_lease_and_returns_an_unsent_clean_draft(self):
        mic=Mock();mic.__enter__=Mock(return_value=mic);mic.__exit__=Mock(return_value=False)
        self.session.capture_factory=Mock(return_value=mic)
        def record(*args):args[-1]['stop_reason']='enter';return b'pcm'
        with patch.object(voice,'recording',side_effect=record),patch.object(voice,'recognized',return_value=' HELLO\nWORLD '), \
             patch.object(voice,'process_lease',return_value=contextlib.nullcontext()) as lease,contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.session.collect(),'HELLO WORLD')
        lease.assert_called_once_with(live=True)
        self.assertFalse(any(op=='prompt' for op,_ in self.connection.calls))
        self.session.close()

    def test_review_requires_a_separate_input_and_restores_the_editor_hook(self):
        import readline
        with patch.object(readline,'set_startup_hook') as hook,patch('builtins.input',return_value='Edited draft') as line, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(voice.review('Heard draft'),'Edited draft')
        line.assert_called_once();self.assertIsNone(hook.call_args.args[0])
        with patch.object(readline,'set_startup_hook') as hook,patch('builtins.input',side_effect=KeyboardInterrupt), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):voice.review('cancel')
        self.assertIsNone(hook.call_args.args[0])


class VoiceCliTests(unittest.TestCase):
    class Output(io.StringIO):
        def isatty(self):return True

    def run_cli(self,inputs,review_result,*,before_send=None,fail_prompt=None,chat_outcome=None,collected='heard draft'):
        connection=Connection();connection.fail_prompt=fail_prompt
        session=Mock();session.epoch='one'
        if isinstance(collected,(BaseException,list)):session.collect.side_effect=collected
        else:session.collect.return_value=collected
        if before_send:session.before_send.side_effect=before_send
        with patch.object(cli,'Connection',return_value=connection),patch.object(voice,'VoiceSession',return_value=session), \
             patch.object(cli.sys.stdin,'isatty',return_value=True),patch.object(cli.sys.stdout,'isatty',return_value=True), \
             patch('builtins.input',side_effect=inputs),patch.object(voice,'review',side_effect=review_result), \
             patch.object(cli,'chat_turn',return_value={**connection.state,'outcome':chat_outcome}), \
             contextlib.redirect_stdout(self.Output()),contextlib.redirect_stderr(io.StringIO()):
            code=cli.main(['--voice','--permissions','ask'])
        return code,connection,session

    def test_only_reviewed_text_is_sent_with_normal_permissions(self):
        code,connection,session=self.run_cli(['/exit'],['edited draft'])
        prompts=[a for op,a in connection.calls if op=='prompt']
        self.assertEqual(prompts,[{'prompt':'edited draft','resume':True,'permissions':'ask','expected_epoch':'one'}])
        session.close.assert_called_once();self.assertEqual(code,0)

    def test_reviewed_slash_text_is_not_executed_as_a_control_command(self):
        _,connection,_=self.run_cli(['/exit'],['/reset'])
        self.assertEqual([op for op,_ in connection.calls].count('prompt'),1)
        self.assertFalse(any(op=='reset' for op,_ in connection.calls))

    def test_discard_never_submits_or_resets_hardware(self):
        _,connection,session=self.run_cli(['/exit'],[KeyboardInterrupt])
        self.assertFalse(any(op in ('prompt','reset') for op,_ in connection.calls))
        session.discard.assert_called_once()

    def test_busy_draft_is_reviewed_again_without_rerecording(self):
        _,connection,session=self.run_cli(['/exit'],['first draft','revised draft'],
                                        before_send=[voice.VoiceBusy('busy'),None])
        self.assertEqual([a['prompt'] for op,a in connection.calls if op=='prompt'],['revised draft'])
        session.collect.assert_called_once()

    def test_uncertain_submission_is_not_replayed(self):
        code,connection,_=self.run_cli([],['draft'],fail_prompt=OSError('lost connection'))
        self.assertEqual(code,1)
        self.assertEqual(sum(op=='prompt' for op,_ in connection.calls),1)

    def test_auto_recording_starts_on_entry_and_after_reply_but_cancel_pauses(self):
        code,connection,session=self.run_cli(['/exit'],['first draft',KeyboardInterrupt],chat_outcome='end_turn')
        self.assertEqual(code,0)
        self.assertEqual(session.collect.call_count,2)
        session.discard.assert_called_once()
        self.assertEqual([a['prompt'] for op,a in connection.calls if op=='prompt'],['first draft'])

    def test_no_signal_pauses_instead_of_recording_in_an_endless_loop(self):
        code,connection,session=self.run_cli(['/exit'],[],collected='')
        self.assertEqual(code,0);session.collect.assert_called_once()
        self.assertFalse(any(op=='prompt' for op,_ in connection.calls))

    def test_cancel_during_auto_capture_returns_to_typed_prompt(self):
        code,connection,session=self.run_cli(['/exit'],[],collected=KeyboardInterrupt())
        self.assertEqual(code,0);session.collect.assert_called_once();session.discard.assert_called_once()
        self.assertFalse(any(op in ('prompt','reset') for op,_ in connection.calls))

    def test_capture_failure_closes_resources_and_only_retries_after_explicit_enter(self):
        code,connection,session=self.run_cli(['','/exit'],['edited retry'],
            collected=[RuntimeError('capture fixture failed'),'heard retry'])
        self.assertEqual(code,0)
        self.assertEqual(session.collect.call_count,2)
        self.assertEqual(session.close.call_count,2)
        self.assertEqual([a['prompt'] for op,a in connection.calls if op=='prompt'],['edited retry'])

    def test_voice_rejects_subcommands_before_connecting(self):
        with patch.object(cli,'Connection',side_effect=AssertionError('connected')),contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:cli.main(['--voice','status'])
        self.assertEqual(error.exception.code,2)


class SweepTests(unittest.TestCase):
    def test_full_height_sweeps_travel_all_columns_and_fade_to_blank(self):
        forward=column_sweep();backward=column_sweep(reverse=True)
        self.assertEqual(len(forward),32)
        self.assertFalse(any(forward[0].pixels));self.assertFalse(any(forward[-1].pixels))
        centers=[]
        for a,b in zip(forward,backward):
            row=list(a.pixels[:13])
            for y in range(8):self.assertEqual(list(a.pixels[y*13:(y+1)*13]),row)
            self.assertEqual(list(b.pixels[:13]),row[::-1])
            self.assertTrue(all(0<=v<=5 for v in a.pixels));self.assertEqual(a.bits,3)
            if sum(row):centers.append(sum(i*v for i,v in enumerate(row))/sum(row))
        self.assertEqual(centers[0],0);self.assertEqual(centers[-1],12)
        self.assertTrue(all(a<=b for a,b in zip(centers,centers[1:])))

    def test_recognition_dots_animate_in_sequence(self):
        frames=recognition_dots();self.assertEqual(len(frames),24)
        positions=(3*13+4,3*13+6,3*13+8)
        for frame in frames:
            self.assertEqual({i for i,v in enumerate(frame.pixels) if v},set(positions))
            self.assertTrue(all(0<=v<=5 for v in frame.pixels))
        for step,dot in ((0,0),(8,1),(16,2)):
            self.assertEqual(max(range(3),key=lambda i:frames[step].pixels[positions[i]]),dot)


if __name__=='__main__':unittest.main()
