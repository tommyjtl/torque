"""Media status geometry, Linux input evidence and foreground handoff."""
from array import array
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'packages/session/src'), str(ROOT/'packages/device/src')]
from torque.animations import heart_pulse
from torque.device import Device
from torque.media_status import MediaInputs, MediaState, QUIET, SpeakerMeter, standby_frame


class StandbyMediaTests(unittest.TestCase):
    def test_three_mic_pulses_per_heartbeat_with_independent_media_ticks(self):
        hearts = heart_pulse(5)
        media = MediaState(mic=True)
        frames = [standby_frame(hearts[tick // 2], tick, media) for tick in range(56)]
        levels = [f.pixels[4*13+12] for f in frames]
        self.assertEqual(sum(level == 6 and levels[i-1] < 6 for i, level in enumerate(levels)), 3)
        self.assertTrue(any(levels[i] != levels[i+1] for i in range(0, 56, 2)))
        self.assertEqual([f.pixels[45] for f in frames], [h.pixels[45] for h in hearts for _ in range(2)])

    def test_all_six_steps_from_bottom_to_top_and_exact_reserved_area(self):
        patterns = [(0,0,0),(4,0,0),(7,0,0),(7,4,0),(7,7,0),(7,7,4),(7,7,7)]
        for step, heart in enumerate(heart_pulse(5)):
            for level, pattern in enumerate(patterns):
                for camera in (False, True):
                    media = MediaState('signal', (level,)*3, True, camera)
                    frame = standby_frame(heart, step, media)
                    for row in (0,1,2):
                        self.assertEqual(frame.pixels[13*row+10:13*row+13], pattern)
                    self.assertEqual(frame.pixels[-3:], (7 if camera else 1,)*3)
                    for i,p in enumerate(frame.pixels):
                        if i%13<10 or i//13 in (3,6):
                            self.assertEqual(p, heart.pixels[i])
            quiet = standby_frame(heart, step, QUIET)
            self.assertEqual(quiet.pixels[:-3],heart.pixels[:-3])
            self.assertEqual(quiet.pixels[-3:],(1,1,1))

    def test_live_activity_yields_to_all_owners_and_returns_to_resident_idle(self):
        device = Device(ROOT/'assets/status.json', lambda _:None)
        device.board, device.error = Mock(), None
        matrix = device.board.matrix
        device.media_state = MediaState('signal',(1,3,5),True,True)
        with patch('torque.device.time.monotonic',return_value=1):
            device.render()
            device.render()
            matrix.draw.assert_called_once()
            for name,value in [('owner','program'),('intent',{'retained':True}),('reset_fault',True),('maintenance',True)]:
                setattr(device,name,value)
                device.media_state = MediaState(camera=True)
                device.render()
                matrix.draw.assert_called_once()
                setattr(device,name,None if name in ('intent','owner') else False)
            device.set_state('working')
            device.render()
            matrix.play_cached.assert_called_with(2,repeat=0)
            device.set_state('standby')
            device.voice_owner,device.voice_state='terminal','listening'
            device.render()
            self.assertNotEqual(device.rendered,'standby-media')
            device.voice_owner=device.voice_state=None
            device.render()
            self.assertEqual(device.rendered,'standby-media')
            device.media_state=QUIET
            device.render()
            matrix.play_cached.assert_called_with(1,repeat=0)
            device.render()
            self.assertEqual(matrix.play_cached.call_count,2)

    def test_probe_separates_direct_pcm_from_pipewire_and_sensor_from_codecs(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            proc,sensors=base/'proc',base/'imx219'
            meter=Mock()
            inputs=MediaInputs(proc,sensors,meter)
            playback=inputs.card/'pcm1p/sub0/status'
            capture=inputs.card/'pcm2c/sub0/status'
            sensor=sensors/'0-0010/power/runtime_status'
            pid=proc/'123/comm'
            for path in (playback,capture,sensor,pid):
                path.parent.mkdir(parents=True,exist_ok=True)
            playback.write_text('state: RUNNING\nowner_pid   : 123\n')
            capture.write_text('state: RUNNING\n')
            sensor.write_text('active\n')
            pid.write_text('aplay\n')
            self.assertEqual(inputs.sample(0),MediaState('activity',mic=True,camera=True))
            meter.sample.assert_not_called()
            pid.write_text('pipewire\n')
            meter.sample.return_value=(2,3,4)
            self.assertEqual(inputs.sample(1),MediaState('signal',(2,3,4),True,True))
            meter.sample.return_value=None
            self.assertEqual(inputs.sample(1.1).speaker,'activity')
            playback.write_text('closed\n')
            capture.write_text('state: PREPARED\n')
            sensor.write_text('suspended\n')
            self.assertEqual(inputs.sample(2),QUIET)

    def test_real_pcm_silence_and_each_amplitude_bucket(self):
        meter=SpeakerMeter()
        meter.process=Mock()
        meter.process.poll.return_value=None
        for i in range(7):
            value=round(32768*10**((-52+i*8)/20)) if i else 0
            with patch('torque.media_status.os.read',return_value=array('h',[-value,value]).tobytes()):
                self.assertEqual(meter.sample(i)[-1],i)
        with patch('torque.media_status.os.read',side_effect=BlockingIOError):
            self.assertEqual(meter.sample(10),(0,0,0))


if __name__ == '__main__':
    unittest.main()
