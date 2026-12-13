"""Raw microphone feedback preserves samples and bounds terminal update cadence."""
import struct
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'packages/session/src'),str(ROOT/'packages/device/src')]
from torque.speech.levels import LevelWindow
from torque.speech.operations import recording


class LevelTests(unittest.TestCase):
    def test_silence_quiet_signal_and_clipping_follow_raw_sample_values(self):
        level=LevelWindow()
        level.add(bytes(1920));self.assertEqual(level.take(),{'fraction':0.,'clipped':False})
        level.add(struct.pack('<h',200)*960);quiet=level.take()
        level.add(struct.pack('<h',16000)*960);loud=level.take()
        self.assertGreater(quiet['fraction'],0.)
        self.assertGreater(loud['fraction'],quiet['fraction'])
        self.assertFalse(loud['clipped'])
        level.add(struct.pack('<h',-32768));level.add(bytes(1920))
        self.assertTrue(level.take()['clipped'])
        self.assertEqual(level.take(),{'fraction':0.,'clipped':False})

    def test_feedback_is_rate_limited_and_does_not_change_capture_audio_or_tail(self):
        updates=[];results=[]
        for progress in (None,updates.append):
            now=[0.];reads=[0];stops=[0];details={}
            def read():
                now[0]+=.02;reads[0]+=1
                # A clipped block at the beginning of the first level window
                # must survive until that rate-limited measurement is sent.
                return struct.pack('<h',32767 if reads[0]==233 else 100)*960
            def stop():
                stops[0]+=1;return stops[0]==20
            with patch('torque.speech.operations.time.monotonic',side_effect=lambda:now[0]):
                pcm=recording(Mock(read=read),Mock(),20,stop,details,progress=progress)
            results.append((pcm,details,reads[0]))
        self.assertEqual(results[0],results[1])
        self.assertEqual(results[0][2],50+150+32+20+20)
        self.assertGreater(len(updates),1)
        self.assertTrue(any(v['clipped'] for v in updates))
        self.assertTrue(all(set(v)=={'fraction','clipped','elapsed','limit'} for v in updates))
        self.assertTrue(all(b['elapsed']-a['elapsed']>=.125 for a,b in zip(updates,updates[1:])))


if __name__=='__main__':unittest.main()
