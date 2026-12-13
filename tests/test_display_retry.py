import importlib.util
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'projects/waveshare-2-8-dsi/retry_after_reseat.py'
spec = importlib.util.spec_from_file_location('display_retry', SOURCE)
retry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retry)


class RetryTests(unittest.TestCase):
    def values(self):
        return ({'phase': 'BINDING_NOT_READY', 'load_boot_id': retry.PREVIOUS_BOOT, 'initial_boot_id': 'old-normal'},
                {'protected_files_unchanged': True, 'live': {'selected_entry': 'normal.conf', 'linux_boot_id': 'new-normal',
                 'module_loaded': False, 'trial_marker': None, 'runtime_one_shot': None, 'stored_one_shot': None}},
                {'state': 'RECOVERY_REHEARSAL_PASSED', 'selected_entry': 'normal.conf'})

    def test_new_normal_boot_accepts_the_specific_failed_attempt(self):
        retry.check_previous(*self.values())

    def test_live_or_pending_trial_cannot_be_archived_for_retry(self):
        for key, value in (('linux_boot_id', retry.PREVIOUS_BOOT), ('module_loaded', True),
                           ('trial_marker', 'trial'), ('stored_one_shot', 'trial.conf'),
                           ('runtime_one_shot', 'trial.conf'), ('selected_entry', 'trial.conf')):
            previous, state, recovery = self.values()
            state['live'][key] = value
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                retry.check_previous(previous, state, recovery)

    def test_a_different_or_successful_attempt_cannot_use_this_retry(self):
        for key, value in (('phase', 'DRIVER_BOUND'), ('load_boot_id', 'different')):
            previous, state, recovery = self.values()
            previous[key] = value
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                retry.check_previous(previous, state, recovery)
