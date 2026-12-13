import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / 'projects/waveshare-2-8-dsi/boot_trial.py'
spec = importlib.util.spec_from_file_location('display_boot_trial', SOURCE)
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


class DisplayRecoveryTests(unittest.TestCase):
    def setUp(self):
        writable = patch.object(trial, 'direct_efi_writable', return_value=True)
        writable.start()
        self.addCleanup(writable.stop)
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(trial, 'STORE', Path(directory) / 'ubootefi.var'))

    def value(self, default='normal-*'):
        return {'trial_id': trial.TRIAL_ID, 'kernel': trial.KERNEL,
                'entry_ids': {'control': trial.CONTROL_ID, 'panel': trial.PANEL_ID},
                'checks': {'offline': True}, 'baseline_unchanged': True,
                'original_entry': 'normal-kernel.conf', 'default_pattern': default}

    def test_default_glob_cannot_select_a_new_trial_implicitly(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'build').mkdir()
            (root / 'build/tree-plan.json').write_text(json.dumps(self.value('*')))
            with patch.object(trial, 'ROOT', root), patch.object(trial, 'DIRECTORY', root / 'staged'):
                with self.assertRaisesRegex(RuntimeError, 'default pattern'):
                    trial.plan()

    def test_read_only_efi_is_detected_before_staging_anything(self):
        with patch.object(trial, 'direct_efi_writable', return_value=False), \
                patch.object(trial, 'plan') as plan, patch.object(trial, 'write_new') as write, \
                patch.object(trial, 'command') as command:
            with self.assertRaisesRegex(RuntimeError, 'read-only'):
                trial.rehearse()
            plan.assert_not_called()
            write.assert_not_called()
            command.assert_not_called()

    def test_changed_original_boot_entry_stops_before_any_command(self):
        with tempfile.TemporaryDirectory() as temp:
            esp = Path(temp)
            (esp / 'loader/entries').mkdir(parents=True)
            original = esp / 'loader/entries/normal-kernel.conf'
            loader = esp / 'loader/loader.conf'
            original.write_bytes(b'linux original\n')
            loader.write_bytes(b'default normal-*\n')
            value = self.value()
            value['baseline'] = {'protected_file_hashes': {
                str(original): trial.digest(original.read_bytes()),
                str(loader): trial.digest(loader.read_bytes()),
            }}
            original.write_bytes(b'linux changed\n')
            with patch.object(trial, 'ESP', esp), patch.object(trial, 'command') as command:
                with self.assertRaisesRegex(RuntimeError, 'Protected baseline differs'):
                    trial.protected_files(value)
                command.assert_not_called()

    def test_existing_one_shot_is_preserved_without_staging(self):
        with patch.object(trial, 'plan', return_value=self.value()), \
                patch.object(trial, 'protected_files'), patch.object(trial, 'receipt', return_value=None), \
                patch.object(trial.os, 'uname') as uname, patch.object(trial, 'write_new') as write, \
                patch.object(trial, 'command') as command, \
                patch.object(trial, 'efi', side_effect=lambda name: {
                    'LoaderEntrySelected': 'normal-kernel.conf', 'LoaderEntryOneShot': 'someone-elses.conf'
                }.get(name)):
            uname.return_value.release = trial.KERNEL
            with self.assertRaisesRegex(RuntimeError, 'one-shot selection is pending'):
                trial.rehearse()
            write.assert_not_called()
            command.assert_not_called()

    def test_modified_control_artifact_stops_before_boot_files_are_created(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'build').mkdir()
            (root / 'build/control.dtb').write_bytes(b'unreviewed tree')
            (root / 'build/control-entry.conf').write_bytes(b'unreviewed entry')
            with patch.object(trial, 'ROOT', root), patch.object(trial, 'plan', return_value=self.value()), \
                    patch.object(trial, 'protected_files'), patch.object(trial, 'receipt', return_value=None), \
                    patch.object(trial.os, 'uname') as uname, patch.object(trial, 'idle_ready'), \
                    patch.object(trial, 'write_new') as write, patch.object(trial, 'command') as command, \
                    patch.object(trial, 'efi', side_effect=lambda name: 'normal-kernel.conf'
                                 if name == 'LoaderEntrySelected' else None):
                uname.return_value.release = trial.KERNEL
                with self.assertRaisesRegex(RuntimeError, 'checksum differs'):
                    trial.rehearse()
                write.assert_not_called()
                command.assert_not_called()

    def test_busy_agent_or_owned_device_prevents_reboot(self):
        for field in ('active', 'pending', 'maintenance', 'owner', 'ready'):
            value = {'active': False, 'pending': [], 'maintenance': None,
                     'device': {'owner': None, 'ready': True}}
            if field in value:
                value[field] = True
            else:
                value['device'][field] = False if field == 'ready' else 'another program'
            with self.subTest(field=field), patch.object(trial, 'command', return_value=json.dumps(value)):
                with self.assertRaisesRegex(RuntimeError, 'no reboot'):
                    trial.idle_ready()

    def test_repeating_rehearsal_never_arms_or_reboots_again(self):
        with patch.object(trial, 'plan', return_value=self.value()), \
                patch.object(trial, 'protected_files'), \
                patch.object(trial.os, 'uname') as uname, \
                patch.object(trial, 'receipt', return_value={'phase': 'CONTROL_BOOT_PENDING'}), \
                patch.object(trial, 'command') as command:
            uname.return_value.release = trial.KERNEL
            with self.assertRaisesRegex(RuntimeError, 'already has a receipt'):
                trial.rehearse()
            command.assert_not_called()

    def test_changed_arduino_boot_default_is_reported_without_repair(self):
        status = {'active': False, 'pending': [], 'maintenance': None,
                  'device': {'owner': None, 'ready': True}}
        with patch.object(trial, 'command', side_effect=[json.dumps(status),
                          json.dumps({'app': {'FullPath': '/someone-elses-app'}})]) as command:
            with self.assertRaisesRegex(RuntimeError, 'Arduino boot default changed'):
                trial.idle_ready()
            self.assertEqual(command.call_count, 2)
            self.assertIn('get', command.call_args.args)

    def test_an_existing_unexpected_file_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'entry.conf'
            path.write_bytes(b'original')
            with self.assertRaisesRegex(RuntimeError, 'Refusing to replace'):
                trial.write_new(path, b'different')
            self.assertEqual(path.read_bytes(), b'original')

    def test_original_tree_and_consumed_one_shot_are_required(self):
        stored = {'phase': 'CONTROL_BOOT_PENDING', 'initial_boot_id': 'first',
                  'helper_sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest()}
        for marker, oneshot in (('unexpected-custom-tree', None), (None, trial.CONTROL_ID)):
            with self.subTest(marker=marker, oneshot=oneshot), \
                    patch.object(trial, 'ROOT', trial.DIRECTORY), \
                    patch.object(trial, 'plan', return_value=self.value()), patch.object(trial, 'protected_files'), \
                    patch.object(trial, 'receipt', return_value=dict(stored)), \
                    patch.object(trial, 'linux_boot_id', return_value='control'), \
                    patch.object(trial, 'marker', return_value=marker), \
                    patch.object(trial, 'efi', side_effect=lambda name: trial.CONTROL_ID
                                 if name == 'LoaderEntrySelected' else oneshot), \
                    patch.object(trial, 'save_receipt') as save, patch.object(trial, 'command') as command:
                with self.assertRaisesRegex(RuntimeError, 'was not verified'):
                    trial.finish_control()
                save.assert_not_called()
                command.assert_not_called()

    def test_return_reboot_is_recorded_before_execution_without_setting_a_default(self):
        stored = {'phase': 'CONTROL_BOOT_PENDING', 'initial_boot_id': 'first',
                  'helper_sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest()}
        calls = []
        with patch.object(trial, 'ROOT', trial.DIRECTORY), \
                patch.object(trial, 'plan', return_value=self.value()), patch.object(trial, 'protected_files'), \
                patch.object(trial, 'receipt', return_value=stored), \
                patch.object(trial, 'linux_boot_id', return_value='control'), \
                patch.object(trial, 'marker', return_value=None), \
                patch.object(trial, 'efi', side_effect=lambda name: trial.CONTROL_ID
                             if name == 'LoaderEntrySelected' else None), \
                patch.object(trial, 'idle_ready', return_value={'device_ready': True}), \
                patch.object(trial, 'save_receipt', side_effect=lambda value: calls.append(value['phase'])), \
                patch.object(trial, 'command', side_effect=lambda *args: calls.append(args)):
            trial.finish_control()
        self.assertEqual(calls, ['AWAITING_NORMAL_BOOT', ('/usr/bin/systemctl', 'reboot')])

    def test_recovery_requires_observed_return_to_original_entry_in_a_new_boot(self):
        stored = {'phase': 'AWAITING_NORMAL_BOOT', 'initial_boot_id': 'first', 'control_boot_id': 'control'}
        for boot_id, selected, kernel, expected in (
                ('control', 'normal-kernel.conf', trial.KERNEL, 'AWAITING_NORMAL_BOOT'),
                ('third', trial.CONTROL_ID, trial.KERNEL, 'AWAITING_NORMAL_BOOT'),
                ('third', 'normal-kernel.conf', 'different-kernel', 'AWAITING_NORMAL_BOOT'),
                ('third', 'normal-kernel.conf', trial.KERNEL, 'RECOVERY_REHEARSAL_PASSED')):
            with self.subTest(boot_id=boot_id, selected=selected), \
                    patch.object(trial, 'plan', return_value=self.value()), patch.object(trial, 'protected_files'), \
                    patch.object(trial, 'receipt', return_value=stored), patch.object(trial, 'idle_ready'), \
                    patch.object(trial, 'linux_boot_id', return_value=boot_id), \
                    patch.object(trial.os, 'uname') as uname, \
                    patch.object(trial, 'marker', return_value=None), \
                    patch.object(trial, 'efi', side_effect=lambda name: selected
                                 if name == 'LoaderEntrySelected' else None):
                uname.return_value.release = kernel
                self.assertEqual(trial.inspect()['state'], expected)

    def test_mutating_command_requires_explicit_reboot_flag(self):
        with patch('sys.argv', ['boot_trial.py', 'rehearse']), \
                patch.object(trial.os, 'geteuid', return_value=0), \
                patch.object(trial, 'rehearse') as rehearse:
            with self.assertRaises(SystemExit):
                trial.main()
            rehearse.assert_not_called()


if __name__ == '__main__':
    unittest.main()
