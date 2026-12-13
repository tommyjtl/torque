import importlib.util
from pathlib import Path
import struct
import tempfile
import types
import unittest
from unittest.mock import patch
import hashlib
import uuid
import zlib


SOURCE = Path(__file__).resolve().parents[1] / 'projects/waveshare-2-8-dsi/boot_trial.py'
spec = importlib.util.spec_from_file_location('display_variable_store', SOURCE)
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


def record(name, data, guid='8be4df61-93ca-11d2-aa0d-00e098032b8c', attrs=7, timestamp=0):
    payload = (name + '\0').encode('utf-16-le') + data
    padding = b'\xa5' * (-len(payload) % 8)
    return struct.pack('<IIQ16s', len(data), attrs, timestamp, uuid.UUID(guid).bytes_le) + payload + padding


def store(*records):
    payload = b''.join(records)
    return struct.pack('<QQII', 0, trial.STORE_MAGIC, 24 + len(payload), zlib.crc32(payload)) + payload


class VariableStoreTests(unittest.TestCase):
    def test_panel_selection_uses_the_same_preserving_format_and_exact_cancellation(self):
        original = store(record('Other', b'unchanged'))
        selected = trial.with_one_shot(original, trial.PANEL_ID)
        self.assertEqual(trial.stored_one_shot(selected), trial.PANEL_ID)
        with self.assertRaisesRegex(RuntimeError, 'No matching'):
            trial.without_our_one_shot(selected)
        self.assertEqual(trial.without_our_one_shot(selected, trial.PANEL_ID), original)

    def test_selector_cannot_be_used_for_an_unreviewed_boot_entry(self):
        with self.assertRaisesRegex(RuntimeError, 'outside this reviewed trial'):
            trial.with_one_shot(store(record('Other', b'value')), 'unrelated.conf')

    def test_file_backed_finish_refuses_reboot_until_persistent_selection_is_consumed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'synthetic.var'
            path.write_bytes(trial.with_one_shot(store(record('Other', b'value'))))
            receipt = {'phase': 'CONTROL_BOOT_PENDING_FILE', 'initial_boot_id': 'initial',
                       'file_helper_sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest()}
            with patch.object(trial, 'STORE', path), patch.object(trial, 'ROOT', trial.DIRECTORY), \
                    patch.object(trial, 'plan', return_value={}), patch.object(trial, 'protected_files'), \
                    patch.object(trial, 'receipt', return_value=receipt), \
                    patch.object(trial, 'linux_boot_id', return_value='control'), \
                    patch.object(trial, 'marker', return_value=None), \
                    patch.object(trial, 'efi', side_effect=lambda name: trial.CONTROL_ID
                                 if name == 'LoaderEntrySelected' else None), \
                    patch.object(trial, 'save_receipt') as save, patch.object(trial, 'command') as command:
                with self.assertRaisesRegex(RuntimeError, 'Stored one-shot was not consumed'):
                    trial.finish_control()
                save.assert_not_called()
                command.assert_not_called()

    def test_backup_and_recovery_receipt_precede_the_variable_store_write(self):
        calls = []
        original = store(record('Other', b'value'))
        updated = trial.with_one_shot(original)
        with patch.object(trial, 'file_store_plan', return_value=({}, {}, original, updated)), \
                patch.object(trial, 'idle_ready', return_value={}), patch.object(trial, 'protected_files'), \
                patch.object(trial, 'write_new', side_effect=lambda p, data: calls.append(p.name)), \
                patch.object(trial, 'save_receipt', side_effect=lambda r: calls.append(r['phase'])), \
                patch.object(trial, 'replace_store', side_effect=lambda a, b: calls.append('store-write')), \
                patch.object(trial, 'command', side_effect=lambda *args: calls.append(args)):
            trial.rehearse_file_store()
        self.assertEqual(calls, ['original-ubootefi.var', 'boot_trial-file-store.py',
                                'FILE_STORE_PREPARED', 'store-write', 'CONTROL_BOOT_PENDING_FILE',
                                ('/usr/bin/systemctl', 'reboot')])

    def test_matches_the_official_uboot_writer_on_an_independent_synthetic_store(self):
        upstream = SOURCE.parent / 'upstream/efivar.py'
        upstream_spec = importlib.util.spec_from_file_location('official_uboot_efivar', upstream)
        official = importlib.util.module_from_spec(upstream_spec)
        # Signing is unused. The upstream writer itself remains unmodified.
        with patch.dict('sys.modules', {'OpenSSL': types.SimpleNamespace(crypto=object())}):
            upstream_spec.loader.exec_module(official)
        original = store(record('OpaqueVendorRecord', b'payload', attrs=0x27, timestamp=123),
                         record('Other', b'unchanged'))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'synthetic.var'
            path.write_bytes(original)
            reference = official.EfiVariableStore(str(path))
            value = (trial.CONTROL_ID + '\0').encode('utf-16-le')
            reference.set_var(trial.GUID, 'LoaderEntryOneShot', value, len(value), 7)
            reference.save()
            self.assertEqual(trial.with_one_shot(original), path.read_bytes())

    def test_only_the_new_one_shot_record_and_file_header_change(self):
        original = store(record('UnrelatedAuthRecord', b'opaque bytes', attrs=0x27, timestamp=8123),
                         record('LoaderEntryDefault', b'unchanged', guid=trial.GUID))
        updated = trial.with_one_shot(original)
        self.assertEqual(updated[24:len(original)], original[24:])
        rows = trial.store_records(updated)
        self.assertEqual(rows[-1]['name'], 'LoaderEntryOneShot')
        self.assertEqual(rows[-1]['guid'], trial.GUID)
        self.assertEqual(rows[-1]['attrs'], 7)
        self.assertEqual(rows[-1]['timestamp'], 0)
        self.assertEqual(rows[-1]['data'], (trial.CONTROL_ID + '\0').encode('utf-16-le'))
        self.assertEqual(trial.stored_one_shot(updated), trial.CONTROL_ID)

    def test_cancellation_restores_original_bytes_including_padding(self):
        original = store(record('Unicode\u00e9', bytes(range(23))), record('Other', b'unchanged'))
        self.assertEqual(trial.without_our_one_shot(trial.with_one_shot(original)), original)

    def test_an_existing_foreign_one_shot_is_never_overwritten_or_cancelled(self):
        original = store(record('LoaderEntryOneShot', 'foreign.conf\0'.encode('utf-16-le'), guid=trial.GUID))
        with self.assertRaisesRegex(RuntimeError, 'already exists'):
            trial.with_one_shot(original)
        with self.assertRaisesRegex(RuntimeError, 'No matching'):
            trial.without_our_one_shot(original)

    def test_readding_our_own_selection_also_refuses_a_duplicate_operation(self):
        selected = trial.with_one_shot(store(record('Other', b'value')))
        with self.assertRaisesRegex(RuntimeError, 'already exists'):
            trial.with_one_shot(selected)

    def test_wrong_checksum_magic_size_reserved_or_truncated_data_is_rejected(self):
        valid = store(record('Other', b'value'))
        variants = [valid[:-1], valid + b'extra', valid[:30] + b'X' + valid[31:]]
        for offset in (0, 8, 16, 20):
            data = bytearray(valid)
            data[offset] ^= 1
            variants.append(bytes(data))
        for data in variants:
            with self.subTest(size=len(data)), self.assertRaises(RuntimeError):
                trial.with_one_shot(data)

    def test_record_bounds_and_duplicate_identities_are_checked_even_with_valid_crc(self):
        duplicate = store(record('Same', b'first'), record('Same', b'second'))
        with self.assertRaisesRegex(RuntimeError, 'Duplicate'):
            trial.with_one_shot(duplicate)
        broken = bytearray(record('Other', b'value'))
        struct.pack_into('<I', broken, 0, 100000)
        with self.assertRaisesRegex(RuntimeError, 'bounds'):
            trial.with_one_shot(store(bytes(broken)))

    def test_same_variable_name_in_another_namespace_is_preserved(self):
        original = store(record('LoaderEntryOneShot', b'opaque vendor data'))
        updated = trial.with_one_shot(original)
        self.assertEqual(updated[24:len(original)], original[24:])
        self.assertEqual(len(trial.store_records(updated)), 2)


if __name__ == '__main__':
    unittest.main()
