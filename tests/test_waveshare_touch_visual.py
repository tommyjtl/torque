import importlib.util
import os
from pathlib import Path
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]/'projects/waveshare-touch-2026-11-06'


def load(name):
    spec = importlib.util.spec_from_file_location('test_touch_' + name, ROOT/(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


visual = load('visual')
trial = load('trial')
bridge = load('visual_bridge')


def point(x, y, ident=1):
    return {'id': ident, 'x': (1-x/639)*479, 'y': (1-y/479)*639}


def tap(model, target, ident=1):
    model.feed([point(*target, ident)], 1)
    model.feed([], 0)


class AlignmentTests(unittest.TestCase):
    def test_inverts_both_axes_without_swap_or_extra_rotation(self):
        self.assertEqual(visual.mapped(0, 0), (639, 479))
        self.assertEqual(visual.mapped(479, 639), (0, 0))
        self.assertAlmostEqual(visual.mapped(239.5, 319.5)[0], 319.5)
        for x, y in ((480, 100), (100, -1)):
            with self.assertRaises(ValueError):
                visual.mapped(x, y)

    def test_tap_advances_only_after_release(self):
        m = visual.Alignment()
        m.feed([point(*visual.TARGETS[0])], 1)
        self.assertEqual(len(m.taps), 0)
        m.feed([], 0)
        self.assertEqual(len(m.taps), 1)
        self.assertFalse(m.done)

    def test_dragging_a_missed_tap_onto_target_cannot_pass(self):
        m = visual.Alignment()
        m.feed([point(300, 220)], 1)
        m.feed([point(*visual.TARGETS[0])], 1)
        m.feed([], 0)
        self.assertEqual(len(m.taps), 0)
        self.assertEqual(len(m.misses), 1)

    def test_multitouch_and_tracking_id_replacement_are_rejected(self):
        m = visual.Alignment()
        p = point(*visual.TARGETS[0])
        m.feed([p, dict(p, id=2)], 2)
        m.feed([p], 1)
        m.feed([], 0)
        self.assertFalse(m.taps)
        m.feed([p], 1)
        m.feed([dict(p, id=3)], 1)
        m.feed([], 0)
        self.assertFalse(m.taps)

    def prepared(self):
        m = visual.Alignment()
        for i, target in enumerate(visual.TARGETS):
            tap(m, target, i)
        self.assertEqual(len(m.taps), 5)
        return m

    def test_five_targets_then_continuous_drag_and_release_pass(self):
        m = self.prepared()
        for i in range(17):
            m.feed([point(128+i*24, 240, 8)], 1)
        self.assertFalse(m.done)
        m.feed([], 0)
        r = m.report()
        self.assertTrue(r['mapping_passed'])
        self.assertFalse(r['active_at_end'])
        self.assertTrue(r['drag_result']['released'])
        self.assertEqual(r['drag_result']['path_bins'], 9)
        self.assertFalse(r['desktop_calibration_changed'])

    def test_teleport_or_lifting_halfway_cannot_pass_drag(self):
        for path in ((visual.START, visual.END), tuple((128+i*24, 240) for i in range(9))):
            m = self.prepared()
            for xy in path:
                m.feed([point(*xy, 8)], 1)
            m.feed([], 0)
            self.assertFalse(m.done)
            self.assertFalse(m.drag['passed'])

    def test_each_evdev_sync_reaches_model_including_release_in_same_read(self):
        frames = trial.TouchFrames()
        states = []
        def event(typ, code, value):
            return trial.EVENT.pack(0, 0, typ, code, value)
        raw = (event(3,0x39,1)+event(3,0x35,100)+event(3,0x36,200)+event(0,0,0)+
               event(3,0x39,-1)+event(0,0,0))
        frames.feed(raw, 'target', on_frame=lambda pts, active: states.append((pts,active)))
        self.assertEqual([s[1] for s in states], [1,0])
        self.assertEqual(states[0][0][0]['x'], 100)
        self.assertEqual(states[1][0], [])


class VisualPipeTests(unittest.TestCase):
    def test_only_stop_control_is_accepted_after_handshake(self):
        v = bridge.VisualBridge()
        v.process = types.SimpleNamespace(poll=lambda: None)
        with patch.object(v, 'receive', return_value=['STOP']):
            self.assertTrue(v.check_stop())
        with patch.object(v, 'receive', return_value=['run anything']):
            with self.assertRaises(RuntimeError):
                v.check_stop()

    def test_large_state_is_rejected_before_any_write(self):
        v = bridge.VisualBridge()
        with patch.object(bridge.os, 'write') as write:
            with self.assertRaises(RuntimeError):
                v.send({'unexpected': 'x'*4096})
            write.assert_not_called()

    def test_visual_process_drops_privilege_and_uses_reviewed_interpreter(self):
        v = bridge.VisualBridge()
        process = types.SimpleNamespace(stdin=types.SimpleNamespace(fileno=lambda: 10),
                                        stdout=types.SimpleNamespace(fileno=lambda: 11))
        ready = '{"ready":true,"uid":1000,"size":[640,480],"video_driver":"x11"}'
        with patch.object(bridge.Path, 'is_file', return_value=True), \
             patch.object(bridge.subprocess, 'Popen', return_value=process) as popen, \
             patch.object(bridge.os, 'set_blocking'), patch.object(v, 'receive', return_value=[ready]):
            v.start()
        args, kwargs = popen.call_args
        self.assertEqual(args[0][:5], ['/usr/sbin/runuser','-u','arduino','--',str(bridge.PYTHON)])
        self.assertEqual(kwargs['env']['SDL_VIDEODRIVER'], 'x11')
        self.assertNotIn('OPENAI_API_KEY', kwargs['env'])
        self.assertTrue(kwargs['start_new_session'])
