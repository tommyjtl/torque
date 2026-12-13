"""Missing/exited sessions can be restarted; failed panes keep their error."""
import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import preview


class LauncherTests(unittest.TestCase):
    def test_voice_preview_stays_separate_and_restarts_after_exit(self):
        with tempfile.TemporaryDirectory(prefix='torque-voice-launcher-') as directory:
            root=Path(directory);base=['tmux','-S',str(root/'tmux.sock')]
            with patch.object(preview,'BASE',base),patch.object(preview,'TMUX_CONFIG',root/'tmux.conf'),contextlib.redirect_stdout(io.StringIO()):
                try:
                    self.assertEqual(preview.main(['--session','activity','--color','never']),0)
                    activity=subprocess.check_output([*base,'capture-pane','-p','-t','activity:0.0'],text=True)
                    self.assertEqual(preview.main(['--voice','--color','never']),0)
                    voice=subprocess.check_output([*base,'capture-pane','-p','-t','voice:0.0'],text=True)
                    self.assertIn('Voice paused',voice)
                    self.assertEqual(subprocess.check_output([*base,'capture-pane','-p','-t','activity:0.0'],text=True),activity)
                    subprocess.run([*base,'send-keys','-t','voice','C-d'],check=True)
                    deadline=time.monotonic()+3
                    while not preview.ended_at_shell('voice') and time.monotonic()<deadline:time.sleep(.03)
                    self.assertTrue(preview.ended_at_shell('voice'))
                    self.assertEqual(preview.main(['--voice','--color','never']),0)
                    self.assertTrue(preview.pane_state('voice').startswith('0:'))
                finally:subprocess.run([*base,'kill-server'],capture_output=True)

    def test_start_after_normal_exit_and_recover_a_retained_failure(self):
        with tempfile.TemporaryDirectory(prefix='torque-launcher-test-') as directory:
            root=Path(directory);base=['tmux','-S',str(root/'tmux.sock')]
            with patch.object(preview,'BASE',base),patch.object(preview,'TMUX_CONFIG',root/'tmux.conf'),contextlib.redirect_stdout(io.StringIO()):
                try:
                    args=['--session','activity','--color','never']
                    self.assertEqual(preview.main(args),0)
                    subprocess.run([*base,'send-keys','-t','activity','C-d'],check=True)
                    deadline=time.monotonic()+3
                    while not preview.ended_at_shell('activity') and time.monotonic()<deadline:time.sleep(.03)
                    self.assertTrue(preview.ended_at_shell('activity'))
                    self.assertEqual(preview.main(args),0)
                    subprocess.run([*base,'kill-session','-t','activity'],check=True)
                    self.assertEqual(preview.main(args),0)
                    subprocess.run([*base,'respawn-pane','-k','-t','activity:0.0',
                        preview.shell_command('/bin/sh -c \'printf "fixture failure\\n"; exit 7\'')],check=True)
                    deadline=time.monotonic()+3
                    while not preview.ended_at_shell('activity') and time.monotonic()<deadline:time.sleep(.03)
                    self.assertTrue(preview.ended_at_shell('activity'))
                    capture=subprocess.check_output([*base,'capture-pane','-p','-t','activity:0.0'],text=True)
                    self.assertIn('fixture failure',capture)
                    self.assertIn('[Preview ended: exit 7]',capture)
                    self.assertEqual(preview.main(args),0)
                    self.assertTrue(preview.pane_state('activity').startswith('0:'))
                finally:subprocess.run([*base,'kill-server'],capture_output=True)


if __name__=='__main__':unittest.main()
