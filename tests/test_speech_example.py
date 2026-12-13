"""Speech example cue agreement, bounded capture and cleanup without recording."""
import argparse
import contextlib
import importlib.util
import io
import json
import math
from pathlib import Path
import struct
import stat
import sys
import tempfile
import unittest
import wave
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
EXAMPLE=ROOT/'examples/08-speech-recognition'
sys.path[:0]=[str(ROOT/'packages/session/src'),str(ROOT/'packages/device/src')]
from torque import examples


class SpeechExampleTests(unittest.TestCase):
    def setUp(self):
        self.names=('_speech_cues','_speech_runtime','_speech_capture','_speech_preprocess')
        self.previous={n:sys.modules.get(n) for n in self.names}
        self.path=list(sys.path);sys.path.insert(0,str(EXAMPLE))
        for n in self.names:sys.modules.pop(n,None)
        spec=importlib.util.spec_from_file_location('speech_example_main',EXAMPLE/'main.py')
        self.main=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.main)
        import _speech_capture
        self.capture=_speech_capture
        self.cues=sys.modules['_speech_cues'];self.runtime=sys.modules['_speech_runtime']

    def tearDown(self):
        sys.path[:]=self.path
        for n,v in self.previous.items():
            if v is None:sys.modules.pop(n,None)
            else:sys.modules[n]=v

    def test_catalog_has_read_only_preview_check_and_replay_modes(self):
        entry=examples.discover(ROOT/'examples')['speech-recognition']
        self.assertIn('--live',entry.modes['run'].args)
        for mode in ('preview','check','replay'):self.assertEqual(entry.modes[mode].requires,())

    def test_each_terminal_cue_draws_the_corresponding_8_by_13_frame(self):
        board=Mock();cues=self.cues.Cues(board)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            for name in self.cues.PATTERNS:
                cues.show(name)
                if name in self.cues.ANIMATED:
                    self.assertEqual(board.matrix.play_cached.call_args.args,(self.cues.ANIMATED[name][0],))
                    continue
                frame=board.matrix.draw.call_args.args[0]
                self.assertEqual(len(frame.pixels),104)
                rows=self.cues.rows(name)
                self.assertEqual(len(rows),8);self.assertTrue(all(len(row)==13 for row in rows))
                self.assertEqual(frame.pixels,tuple(int(pixel=='#') for row in rows for pixel in row))
        for name in self.cues.PATTERNS:self.assertIn(self.cues.LABELS[name],out.getvalue())

    def test_closing_sweep_finishes_before_recognition_animation(self):
        board=Mock();cues=self.cues.Cues(board)
        with patch.object(self.cues.time,'monotonic',side_effect=[0.,.4]), \
             patch.object(self.cues.time,'sleep') as sleep,contextlib.redirect_stdout(io.StringIO()):
            cues.show('closing');cues.show('processing')
        self.assertAlmostEqual(sleep.call_args.args[0],.24)
        self.assertEqual(board.matrix.play_cached.call_args.args,(7,))
        self.assertEqual(board.matrix.play_cached.call_args.kwargs,{'repeat':0})

    def test_capture_keeps_ordered_calibration_audio_and_tail_after_enter(self):
        class Mic:
            count=0
            def read(self):self.count+=1;return struct.pack('<h',self.count)*960
        mic=Mic();cues=Mock();stop=Mock(side_effect=[False,False,True])
        details={}
        pcm=self.main.recording(mic,cues,20,stop,details)
        self.assertEqual(mic.count,50+150+32+3+20)
        self.assertEqual(len(pcm),(150+32+3+20)*1920)
        self.assertEqual(struct.unpack_from('<h',pcm)[0],51)
        self.assertEqual(struct.unpack_from('<h',pcm,len(pcm)-2)[0],255)
        self.assertEqual([c.args[0] for c in cues.show.call_args_list],['preparing','opening','listening','closing'])
        cues.wait_transition.assert_called_once()
        self.assertEqual(details['stop_reason'],'enter')
        self.assertEqual(details['speaking_seconds'],.06)

    def test_capture_has_a_finite_limit_without_enter(self):
        mic=Mock();mic.read.return_value=bytes(1920)
        details={}
        self.main.recording(mic,Mock(),5,lambda:False,details)
        self.assertEqual(mic.read.call_count,50+150+32+250+20)
        self.assertEqual(details['stop_reason'],'time-limit')
        self.assertEqual(details['speaking_seconds'],5)

    def test_opt_in_recording_preserves_raw_samples_and_uses_private_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw=struct.pack('<3h',-32768,0,32767);details={'stop_reason':'enter'}
            path=self.main.save_recording(raw,details,Path(tmp))
            with wave.open(str(path),'rb') as stream:
                self.assertEqual(stream.getparams()[:3],(1,2,48000))
                self.assertEqual(stream.readframes(3),raw)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode),0o700)
            meta=json.loads((path.parent/'metadata.json').read_text())
            self.assertFalse(meta['transcript_saved']);self.assertFalse(meta['reference_confirmed'])
            self.assertNotIn('transcript',meta)
            self.assertEqual(meta['frames'],3)

    def test_quiet_recording_never_starts_a_recognizer_stream(self):
        worker=Mock();cues=Mock()
        self.assertEqual(self.main.recognized(bytes(48000*4*2),48000,worker,cues),'')
        worker.transcribe.assert_not_called()
        self.assertEqual(cues.show.call_args.args[0],'empty')

    def test_transcription_keeps_later_segments_after_an_early_endpoint(self):
        worker=object.__new__(self.runtime.Worker)
        calls=[]
        def call(op,**values):
            calls.append((op,values))
            return {'text':'FIRST SECOND','natural_final_proven':True}
        worker.call=call
        text=worker.transcribe(struct.pack('<h',100)*640,rate=16000,gain=2)
        self.assertEqual(text,'FIRST SECOND')
        self.assertEqual(sum(len(v['samples']) for op,v in calls if op=='audio'),640+9600)
        self.assertEqual(calls[-1][0],'finish')

    def test_boost_changes_model_input_after_normalization_and_limits_peaks(self):
        worker=object.__new__(self.runtime.Worker);calls=[]
        def call(op,**values):
            calls.append((op,values));return {'text':'HELLO'}
        worker.call=call
        pcm=struct.pack('<4h',16384,-16384,4096,0)
        details={}
        worker.transcribe(pcm,rate=16000,gain=1,input_boost=3,details=details)
        samples=next(v['samples'] for op,v in calls if op=='audio')[:4]
        self.assertAlmostEqual(samples[0],.8+.19*math.tanh((1.5-.8)/.19))
        self.assertEqual(samples[1],-samples[0]);self.assertEqual(samples[2],.375)
        self.assertTrue(all(abs(x)<1 for x in samples))
        self.assertEqual(details['recognizer_input']['samples'],4)
        self.assertEqual(details['recognizer_input']['peak_compressed_samples'],2)

    def test_boost_one_preserves_the_previous_waveform_and_invalid_boost_is_rejected(self):
        for x in (-.5,-.1,0,.1,.5):self.assertEqual(self.runtime.boost_sample(x,1),x)
        worker=object.__new__(self.runtime.Worker);worker.call=Mock()
        for boost in (0,4,float('nan'),float('inf')):
            with self.assertRaises(ValueError):worker.transcribe(bytes(4),rate=16000,gain=1,input_boost=boost)
        worker.call.assert_not_called()

    def test_preview_and_missing_assets_never_start_workers_or_capture(self):
        with patch.object(self.main,'Worker',side_effect=AssertionError('Worker started')), \
             patch.object(self.capture,'Capture',side_effect=AssertionError('Capture started')), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.main.main([]),0)
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(RuntimeError,'assets are missing'):
                    self.main.main(['--check','--runtime-dir',tmp])

    def test_interrupt_during_capture_closes_mic_worker_and_board(self):
        import torque
        import torque.protocol
        state={'active':False,'pending':[],'maintenance':None,'device':{'owner':None,'ready':True}}
        connection=Mock();connection.request.return_value=state
        connection.__enter__=Mock(return_value=connection);connection.__exit__=Mock(return_value=False)
        board=Mock();board.__enter__=Mock(return_value=board);board.__exit__=Mock(return_value=False)
        worker=Mock();worker.__enter__=Mock(return_value=worker);worker.__exit__=Mock(return_value=False)
        mic=Mock();mic.__enter__=Mock(return_value=mic);mic.__exit__=Mock(return_value=False)
        mic.read.side_effect=KeyboardInterrupt
        stdin=Mock();stdin.isatty.return_value=True;stdin.readline.return_value='\n'
        args=argparse.Namespace(console_only=False,seconds=20,save=False,input_boost=3.)
        with patch.object(torque,'Board',return_value=board), \
             patch.object(torque.protocol,'Connection',return_value=connection), \
             patch.object(self.main,'Worker',return_value=worker),patch.object(self.capture,'Capture',return_value=mic), \
             patch.object(self.main.sys,'stdin',stdin),patch.object(self.main.select,'select',return_value=([stdin],[],[])), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):self.main.live(args,Path('/unused'))
        mic.__exit__.assert_called_once();worker.__exit__.assert_called_once();board.__exit__.assert_called_once()

    def test_completed_default_live_run_does_not_save_audio(self):
        import torque
        import torque.protocol
        connection=Mock();connection.request.return_value={
            'active':False,'pending':[],'maintenance':None,'device':{'owner':None,'ready':True}}
        connection.__enter__=Mock(return_value=connection);connection.__exit__=Mock(return_value=False)
        board=Mock();board.__enter__=Mock(return_value=board);board.__exit__=Mock(return_value=False)
        worker=Mock();worker.__enter__=Mock(return_value=worker);worker.__exit__=Mock(return_value=False)
        mic=Mock();mic.read.return_value=bytes(1920)
        mic.__enter__=Mock(return_value=mic);mic.__exit__=Mock(return_value=False)
        stdin=Mock();stdin.isatty.return_value=True;stdin.readline.return_value='\n'
        args=argparse.Namespace(console_only=False,seconds=5,save=False,input_boost=3.)
        with patch.object(torque,'Board',return_value=board), \
             patch.object(torque.protocol,'Connection',return_value=connection), \
             patch.object(self.main,'Worker',return_value=worker),patch.object(self.capture,'Capture',return_value=mic), \
             patch.object(self.main.sys,'stdin',stdin),patch.object(self.main.select,'select',return_value=([stdin],[],[])), \
             patch.object(self.main.time,'sleep'),patch.object(self.main,'save_recording') as save, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.main.live(args,Path('/unused')),0)
        save.assert_not_called();worker.transcribe.assert_not_called()
        mic.__exit__.assert_called_once();worker.__exit__.assert_called_once();board.__exit__.assert_called_once()


if __name__=='__main__':unittest.main()
