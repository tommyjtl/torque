"""Acceptance defaults must not cause inference or reset an active user's work."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'packages/session/src'), str(ROOT / 'packages/device/src')]
spec = importlib.util.spec_from_file_location('verify_controls', ROOT / 'install/verify-controls.py')
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


class VerifierTests(unittest.TestCase):
    def state(self, active=False):
        return {'active': active, 'pending': [], 'device': {'ready': True, 'owner': None, 'display_mode': 'status'},
                'model': 'fixture', 'session_id': 'history', 'default_permission_mode': 'auto'}

    def test_busy_guard_prevents_every_effectful_acceptance_step(self):
        with patch.object(verify, 'command', return_value=self.state(True)) as command:
            with self.assertRaisesRegex(RuntimeError, 'idle'):
                verify.verify(models=True, reset=True)
            command.assert_called_once_with('status', '--json')

    def test_default_is_read_only_and_preserves_configuration(self):
        board = Mock()
        board.__enter__ = Mock(return_value=board)
        board.__exit__ = Mock()
        board.info.return_value = {'boot_id': 7}
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / '.config/torque/settings.json'
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({'release_root': str(home), 'model': 'fixture'}))
            before = config.read_bytes()
            with patch.object(verify, 'command', return_value=self.state()) as command, \
                 patch.object(verify.subprocess, 'run', return_value=Mock(stdout='model reset')), \
                 patch('torque.installation.verify_python_sources', return_value={'matched': True, 'modules': 12}), \
                 patch('torque.Board', return_value=board), patch.object(verify.Path, 'home', return_value=home):
                result = verify.verify()
            self.assertTrue(result['passed'])
            self.assertEqual(config.read_bytes(), before)
            self.assertTrue(all(call.args == ('status', '--json') for call in command.call_args_list))
            board.snapshot.assert_not_called()

    def test_standby_acceptance_waits_for_matching_heart_pulse_motion(self):
        from torque.media_status import standby_clip
        frames = standby_clip()
        first = {'playing': True, 'preset': 1, 'bits': 3, 'frame_count': len(frames),
                 'frame_index': 0, 'frame_hex': frames[0].to_hex()}
        second = {**first, 'frame_index': 5, 'frame_hex': frames[5].to_hex()}
        board = Mock()
        board.snapshot.side_effect = [{'matrix': {'playing': False}}, {'matrix': first}, {'matrix': second}]
        with patch.object(verify.time, 'sleep'):
            self.assertTrue(verify.standby_readback(board))
        self.assertEqual(board.snapshot.call_count, 3)

    def test_standby_acceptance_rejects_static_or_wrong_clip_readback(self):
        from torque.media_status import standby_clip
        frame = standby_clip()[0]
        base = {'playing': True, 'preset': 1, 'bits': 3, 'frame_count': 28,
                'frame_index': 0, 'frame_hex': frame.to_hex()}
        for changes in ({}, {'playing': False}, {'preset': 2}, {'frame_count': 24},
                        {'frame_hex': '00' * 39}, {'frame_index': -1}, {'frame_index': 28}):
            with self.subTest(changes=changes), patch.object(verify.time, 'sleep'), \
                 patch.object(verify.time, 'monotonic', side_effect=[0, .1, .2, 1]):
                board = Mock()
                board.snapshot.return_value = {'matrix': {**base, **changes}}
                self.assertFalse(verify.standby_readback(board, timeout=.5))


if __name__ == '__main__':
    unittest.main()
