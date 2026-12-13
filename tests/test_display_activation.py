import copy
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / 'projects/waveshare-2-8-dsi/display_trial.py'
spec = importlib.util.spec_from_file_location('display_activation', SOURCE)
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


def state(loaded=False, bound=False):
    return {'kernel': trial.KERNEL, 'selected_entry': trial.PANEL_ID,
            'trial_marker': 'waveshare-2-8-image-v1', 'linux_boot_id': 'display-boot',
            'runtime_one_shot': None, 'stored_one_shot': None, 'module_loaded': loaded,
            'panel_clients': ([{'driver': 'ws_touchscreen', 'module': 'panel_waveshare_dsi'}]
                              if bound else []),
            'dsi_connectors': ([{'status': 'connected', 'modes': ['480x640']}]
                               if bound else []), 'backlights': ([{'name': 'panel'}] if bound else [])}


class DisplayActivationTests(unittest.TestCase):
    def test_changed_core_source_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'boot_trial.py').write_text("raise AssertionError('executed')\n")
            with patch.object(trial, 'ROOT', root):
                with self.assertRaisesRegex(RuntimeError, 'checksum differs'):
                    trial.core_module()

    def test_module_presence_does_not_establish_binding_or_visible_image(self):
        self.assertFalse(trial.binding_passes(state(loaded=True)))
        self.assertTrue(trial.binding_passes(state(loaded=True, bound=True)))
        for field in ('panel_clients', 'dsi_connectors', 'backlights'):
            value = state(loaded=True, bound=True)
            value[field] = []
            with self.subTest(field=field):
                self.assertFalse(trial.binding_passes(value))
        value = state(loaded=True, bound=True)
        value['dsi_connectors'][0]['modes'] = ['800x480']
        self.assertFalse(trial.binding_passes(value))

    def test_wrong_tree_or_unconsumed_selection_prevents_any_module_command(self):
        for field, bad in (('trial_marker', None), ('selected_entry', 'original.conf'),
                           ('stored_one_shot', trial.PANEL_ID), ('runtime_one_shot', trial.PANEL_ID)):
            value = state()
            value[field] = bad
            core = types.SimpleNamespace(command=Mock(), idle_ready=Mock())
            with self.subTest(field=field), patch.object(trial, 'core_module', return_value=core), \
                    patch.object(trial, 'plan', return_value=({}, b'')), \
                    patch.object(trial, 'protected_trial', return_value={'initial_boot_id': 'normal'}), \
                    patch.object(trial, 'live_state', return_value=value):
                with self.assertRaisesRegex(RuntimeError, 'no module load'):
                    trial.load()
                core.command.assert_not_called()
                core.idle_ready.assert_not_called()

    def test_failed_insmod_is_recorded_once_without_retry_or_service_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b'synthetic module'
            (root / 'panel-waveshare-dsi.ko').write_bytes(payload)
            health = {'daemon_epoch': 'same', 'mcu_boot_id': 1, 'release_id': 'same'}
            core = types.SimpleNamespace(command=Mock(side_effect=[trial.KERNEL + ' SMP', RuntimeError('load failed')]),
                                         idle_ready=Mock(return_value=health), protected_files=Mock())
            receipts = []
            with patch.object(trial, 'DIRECTORY', root), patch.object(trial, 'MODULE_HASH', hashlib.sha256(payload).hexdigest()), \
                    patch.object(trial, 'core_module', return_value=core), patch.object(trial, 'plan', return_value=({}, b'')), \
                    patch.object(trial, 'protected_trial', return_value={'phase': 'PANEL_BOOT_PENDING', 'initial_boot_id': 'normal'}), \
                    patch.object(trial, 'live_state', return_value=state()), patch.object(trial, 'kernel_messages', return_value=[]), \
                    patch.object(trial, 'save', side_effect=lambda value: receipts.append(copy.deepcopy(value))):
                with self.assertRaisesRegex(RuntimeError, 'load failed'):
                    trial.load()
            self.assertEqual([r['phase'] for r in receipts], ['MODULE_LOAD_REQUESTED', 'MODULE_LOAD_FAILED'])
            self.assertEqual(core.command.call_count, 2)
            self.assertEqual(core.command.call_args.args[0], '/usr/sbin/insmod')

    def test_an_already_loaded_module_does_not_hide_a_prior_controller_reset(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b'synthetic module'
            (root / 'panel-waveshare-dsi.ko').write_bytes(payload)
            before = {'daemon_epoch': 'same', 'mcu_boot_id': 1, 'release_id': 'same'}
            after = {**before, 'mcu_boot_id': 2}
            core = types.SimpleNamespace(command=Mock(return_value=trial.KERNEL + ' SMP'),
                                         idle_ready=Mock(return_value=after), protected_files=Mock())
            receipts = []
            stored = {'phase': 'MODULE_LOAD_REQUESTED', 'initial_boot_id': 'normal',
                      'load_boot_id': 'display-boot', 'load_health': before}
            with patch.object(trial, 'DIRECTORY', root), patch.object(trial, 'MODULE_HASH', hashlib.sha256(payload).hexdigest()), \
                    patch.object(trial, 'core_module', return_value=core), patch.object(trial, 'plan', return_value=({}, b'')), \
                    patch.object(trial, 'protected_trial', return_value=stored), \
                    patch.object(trial, 'live_state', return_value=state(loaded=True, bound=True)), \
                    patch.object(trial, 'kernel_messages', return_value=[]), patch('builtins.print'), \
                    patch.object(trial, 'save', side_effect=lambda value: receipts.append(copy.deepcopy(value))):
                with self.assertRaisesRegex(RuntimeError, 'binding gate is incomplete'):
                    trial.load()
            self.assertFalse(receipts[-1]['load_continuity'])
            self.assertEqual(receipts[-1]['phase'], 'BINDING_NOT_READY')
            core.command.assert_called_once()  # Metadata only, no second insmod.

    def test_a_failed_prior_load_is_not_replayed_when_the_module_is_absent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = b'synthetic module'
            (root / 'panel-waveshare-dsi.ko').write_bytes(payload)
            core = types.SimpleNamespace(command=Mock(return_value=trial.KERNEL + ' SMP'), idle_ready=Mock())
            with patch.object(trial, 'DIRECTORY', root), patch.object(trial, 'MODULE_HASH', hashlib.sha256(payload).hexdigest()), \
                    patch.object(trial, 'core_module', return_value=core), patch.object(trial, 'plan', return_value=({}, b'')), \
                    patch.object(trial, 'protected_trial', return_value={'phase': 'MODULE_LOAD_FAILED', 'initial_boot_id': 'normal'}), \
                    patch.object(trial, 'live_state', return_value=state()), patch.object(trial, 'save') as save:
                with self.assertRaisesRegex(RuntimeError, 'earlier load attempt'):
                    trial.load()
                save.assert_not_called()
                core.command.assert_called_once()

    def test_a_new_display_boot_requires_the_actual_recovery_pass(self):
        core = types.SimpleNamespace(protected_files=Mock(), inspect=Mock(return_value={'state': 'CONTROL_STAGED'}),
                                     write_new=Mock(), command=Mock())
        with patch.object(trial, 'core_module', return_value=core), patch.object(trial, 'plan', return_value=({}, b'')), \
                patch.object(trial, 'receipt', return_value=None), patch.object(trial, 'save') as save:
            with self.assertRaisesRegex(RuntimeError, 'baseline is not verified'):
                trial.boot()
            core.write_new.assert_not_called()
            core.command.assert_not_called()
            save.assert_not_called()

    def test_repeating_a_display_boot_refuses_another_selection_or_reboot(self):
        core = types.SimpleNamespace(protected_files=Mock(), command=Mock())
        with patch.object(trial, 'core_module', return_value=core), patch.object(trial, 'plan', return_value=({}, b'')), \
                patch.object(trial, 'receipt', return_value={'phase': 'PANEL_BOOT_PENDING'}):
            with self.assertRaisesRegex(RuntimeError, 'already has a receipt'):
                trial.boot()
            core.command.assert_not_called()


if __name__ == '__main__':
    unittest.main()
