"""The live E2E source must never forward captured room audio to the API."""
import importlib.util
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
if not (ROOT/'projects/desktop-control/live_audio_trial.py').is_file():ROOT=Path(__file__).resolve().parents[4]
spec=importlib.util.spec_from_file_location('desktop_live_audio_trial',ROOT/'projects/desktop-control/live_audio_trial.py')
trial=importlib.util.module_from_spec(spec);spec.loader.exec_module(trial)

class SyntheticInputTests(unittest.TestCase):
    def test_trial_hides_unrelated_windows_and_rejects_other_app_launches(self):
        class Base:
            task_id='current';owner=None
            def windows(self):return [{'pid':10},{'pid':20}]
            def _call(self,name,args):return name
        owned=set();tools=trial.scoped_paint_tools(Base,owned)()
        self.assertEqual(tools.windows(),[])
        tools.owner={'task_id':'old-user-task','pid':20};self.assertEqual(tools.windows(),[])
        tools.owner={'task_id':'current','pid':10};self.assertEqual(tools.windows(),[{'pid':10}])
        self.assertEqual(owned,{10})
        with self.assertRaises(RuntimeError):tools._call('app_open',{'app_id':'desktop:terminal'})
        self.assertEqual(tools._call('app_open',{'app_id':'project:rgbpaint'}),'app_open')
    def test_capture_is_discarded_before_during_and_after_fixture(self):
        captured=b'\x7f\x7f'*480;fixture=b'\x01\x00'*300;source=trial.SyntheticInput(fixture)
        self.assertEqual(source.frame(captured),bytes(960))
        self.assertTrue(source.arm());self.assertFalse(source.arm())
        self.assertEqual(source.frame(captured),fixture+bytes(360))
        self.assertEqual(source.frame(captured),bytes(960))
        self.assertEqual(source.fixture_bytes_sent,len(fixture));self.assertEqual(source.capture_blocks,3)
        self.assertNotIn(captured,source.__dict__.values())
    def test_invalid_fixture_or_capture_clock_is_rejected(self):
        for pcm in (b'',b'\0',bytes(1440002)):
            with self.assertRaises(ValueError):trial.SyntheticInput(pcm)
        with self.assertRaises(ValueError):trial.SyntheticInput(b'\0\0').frame(b'\0\0')

if __name__=='__main__':unittest.main()
