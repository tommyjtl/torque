import importlib.util
from pathlib import Path
import types
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[1]/'projects/desktop-touch-click-2026-11-07/desktop_compat.py'
SPEC=importlib.util.spec_from_file_location('desktop_click_compat',SOURCE)
compat=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(compat)


class DesktopClickTests(unittest.TestCase):
    def test_pid_reuse_does_not_count_as_confirmed_session(self):
        with patch.object(compat,'start_tick',return_value=200):
            self.assertTrue(compat.known([12],{'pid':12,'start_tick':200,'backend':'core'}))
            self.assertFalse(compat.known([12],{'pid':12,'start_tick':199,'backend':'core'}))
            self.assertFalse(compat.known([12,13],{'pid':12,'start_tick':200,'backend':'core'}))

    def test_normal_backend_does_not_inherit_compat_flag(self):
        with patch.dict(compat.os.environ,{'GDK_CORE_DEVICE_EVENTS':'1'}):
            self.assertNotIn('GDK_CORE_DEVICE_EVENTS',compat.environment(False))
            self.assertEqual(compat.environment(True)['GDK_CORE_DEVICE_EVENTS'],'1')

    def test_existing_desktop_that_does_not_quit_is_never_force_killed(self):
        with patch.object(compat,'pids',return_value=[12]),patch.object(compat.subprocess,'run') as run, \
             patch.object(compat.time,'monotonic',side_effect=[0,6]),patch.object(compat,'launch') as launch:
            with self.assertRaisesRegex(RuntimeError,'no forced kill'):compat.switch(True)
        launch.assert_not_called()
        self.assertEqual(run.call_args.args[0],['/usr/bin/xfdesktop','--quit'])

    def test_failed_compat_start_relaunches_normal_desktop(self):
        dead=types.SimpleNamespace(pid=15,poll=lambda:1)
        with patch.object(compat,'pids',return_value=[]),patch.object(compat,'launch',return_value=dead) as launch:
            with self.assertRaisesRegex(RuntimeError,'default backend relaunched'):compat.switch(True)
        self.assertEqual([c.args for c in launch.call_args_list],[(True,),(False,)])
