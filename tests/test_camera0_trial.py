"""Offline camera tree and one-boot selection checks; no real hardware access."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zlib


SOURCE = Path(__file__).resolve().parents[1] / 'projects/camera0-imx219-2026-11-08/trial.py'
spec = importlib.util.spec_from_file_location('camera0_trial', SOURCE)
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


def fdt(nodes):
    """Small independent FDT writer for synthetic test descriptions only."""
    names = sorted({p for props in nodes.values() for p in props})
    strings, offsets = b'', {}
    for name in names:
        offsets[name] = len(strings)
        strings += name.encode() + b'\0'
    def aligned(value):
        return value + b'\0' * (-len(value) % 4)
    def emit(path):
        name = '' if path == '/' else path.rsplit('/', 1)[1]
        out = struct.pack('>I', 1) + aligned(name.encode() + b'\0')
        for key, value in nodes[path].items():
            out += struct.pack('>III', 3, len(value), offsets[key]) + aligned(value)
        for child in sorted(nodes):
            if child != '/' and (child.rsplit('/', 1)[0] or '/') == path:
                out += emit(child)
        return out + struct.pack('>I', 2)
    body = emit('/') + struct.pack('>I', 9)
    start, string_start = 56, 56 + len(body)
    header = struct.pack('>10I', 0xD00DFEED, string_start + len(strings), start,
                         string_start, 40, 17, 16, 0, len(strings), len(body))
    return header + b'\0' * 16 + body + strings


def sample_trees():
    base = {'/': {'model': b'Camera trial synthetic board\0'}, '/__symbols__': {
        'pm4125_l5': b'/regulators/phy\0', 'pm4125_l13': b'/regulators/pll\0'},
        '/regulators': {}, '/regulators/phy': {'phandle': struct.pack('>I', 0x71)},
        '/regulators/pll': {'phandle': struct.pack('>I', 0x24)}}
    paths = set(trial.NEW_NODES) | {
        '/soc@0/cci@5c1b000/i2c-bus@0/panel@45',
        '/soc@0/cci@5c1b000/i2c-bus@0/goodix@14', '/chosen'}
    for path in paths:
        parent = path.rsplit('/', 1)[0]
        while parent:
            if parent not in trial.NEW_NODES:
                base.setdefault(parent, {})
            parent = parent.rsplit('/', 1)[0]
    base['/chosen'] = {'torque,dsi-trial': b'frozen-display\0'}
    base[trial.CAMSS] = {'status': b'disabled\0'}
    base['/soc@0/cci@5c1b000/i2c-bus@0/panel@45'] = {'compatible': b'waveshare,2.8inch\0'}
    base['/soc@0/cci@5c1b000/i2c-bus@0/goodix@14'] = {'compatible': b'goodix,gt911\0', 'status': b'disabled\0'}
    new = {p: dict(v) for p, v in base.items()}
    for path in trial.NEW_NODES:
        new[path] = {}
    new[trial.SENSOR] = {'compatible': b'sony,imx219\0', 'status': b'okay\0'}
    new[trial.ENDPOINT] = {'data-lanes': struct.pack('>II', 1, 2),
                           'phandle': struct.pack('>I', 101),
                           'remote-endpoint': struct.pack('>I', 102)}
    new[trial.CSI_ENDPOINT] = {'phandle': struct.pack('>I', 102),
                              'remote-endpoint': struct.pack('>I', 101)}
    new[trial.CAMSS] = {'status': b'okay\0',
                       'vdda-csiphy-1p2-supply': struct.pack('>I', 0x71),
                       'vdda-pll-1p8-supply': struct.pack('>I', 0x24)}
    return base, new


def record(name, value, vendor=trial.GUID, attrs=7, timestamp=0):
    body = name.encode('utf-16-le') + b'\0\0' + value
    body += b'\0' * (-len(body) % 8)
    return struct.pack('<IIQ16s', len(value), attrs, timestamp, uuid.UUID(vendor).bytes_le) + body


def store(payload=b''):
    return struct.pack('<QQII', 0, trial.STORE_MAGIC, len(payload) + 24, zlib.crc32(payload)) + payload


class CameraTreeTests(unittest.TestCase):
    def test_camera_addition_preserves_existing_properties_except_reviewed_host(self):
        old, new = sample_trees()
        result = trial.review_trees(fdt(old), fdt(new))
        self.assertTrue(result['all_non_camera_host_nodes_and_properties_unchanged'])
        self.assertEqual(len(result['added_nodes']), 8)
        self.assertEqual(len(result['camera_host_changes']), 3)

    def test_camera_host_supply_or_unrelated_property_change_is_rejected(self):
        for key, value in [('vdda-csiphy-1p2-supply', struct.pack('>I', 999)),
                           ('status', b'disabled\0'), ('unrelated', b'bad')]:
            old, new = sample_trees()
            new[trial.CAMSS][key] = value
            with self.assertRaisesRegex(RuntimeError, 'existing node/property'):
                trial.review_trees(fdt(old), fdt(new))

    def test_screen_or_touch_change_is_rejected(self):
        for node, key, value in [('/chosen', 'torque,dsi-trial', b'changed\0'),
                                 ('/soc@0/cci@5c1b000/i2c-bus@0/goodix@14', 'status', b'okay\0')]:
            with self.subTest(node=node):
                old, new = sample_trees()
                new[node][key] = value
                with self.assertRaisesRegex(RuntimeError, 'existing node/property'):
                    trial.review_trees(fdt(old), fdt(new))

    def test_foreign_node_is_rejected(self):
        old, new = sample_trees()
        new['/unrelated-device'] = {}
        with self.assertRaisesRegex(RuntimeError, 'unexpected set'):
            trial.review_trees(fdt(old), fdt(new))

    def test_wrong_sensor_or_lanes_is_rejected(self):
        for node, key, value in [(trial.SENSOR, 'compatible', b'sony,imx355\0'),
                                 (trial.ENDPOINT, 'data-lanes', struct.pack('>IIII', 1, 2, 3, 4))]:
            old, new = sample_trees()
            new[node][key] = value
            with self.assertRaises(RuntimeError):
                trial.review_trees(fdt(old), fdt(new))

    def test_missing_and_nonreciprocal_graph_is_rejected(self):
        for key in ['phandle', 'remote-endpoint']:
            old, new = sample_trees()
            del new[trial.ENDPOINT][key]
            with self.assertRaisesRegex(RuntimeError, 'not reciprocal'):
                trial.review_trees(fdt(old), fdt(new))

    def test_truncated_fdt_is_rejected(self):
        old, _ = sample_trees()
        data = fdt(old)
        for length in [0, 30, len(data) - 1]:
            with self.assertRaises(RuntimeError):
                trial.fdt_tree(data[:length])


class CameraSelectionTests(unittest.TestCase):
    entry = 'torque-camera0-0123456789abcdef.conf'

    def test_unknown_records_survive_and_cancellation_is_exact(self):
        opaque = record('SyntheticOpaque', b'\x00\xff\x10payload',
                        vendor='12345678-1234-1234-1234-123456789abc', attrs=19, timestamp=123)
        before = store(opaque)
        after = trial.change_selection(before, self.entry)
        self.assertEqual(trial.stored(after, 'LoaderEntryOneShot'), self.entry)
        self.assertEqual(trial.store_records(after)[0]['raw'], opaque)
        self.assertEqual(trial.change_selection(after, self.entry, remove=True), before)

    def test_foreign_one_shot_is_never_overwritten_or_removed(self):
        data = store(record('LoaderEntryOneShot', 'foreign.conf\0'.encode('utf-16-le')))
        for remove in [True, False]:
            with self.assertRaises(RuntimeError):
                trial.change_selection(data, self.entry, remove=remove)

    def test_persistent_efi_default_is_preserved(self):
        data = store(record('LoaderEntryDefault', 'saved.conf\0'.encode('utf-16-le')))
        with self.assertRaisesRegex(RuntimeError, 'default override'):
            trial.change_selection(data, self.entry)

    def test_corrupt_store_is_rejected(self):
        data = bytearray(store(record('Synthetic', b'value')))
        data[-1] ^= 1
        with self.assertRaisesRegex(RuntimeError, 'checksum'):
            trial.change_selection(bytes(data), self.entry)

    def test_arbitrary_entry_is_rejected(self):
        for value in ['torque-display.conf', '../escape.conf', 'torque-camera0-abc.conf']:
            with self.assertRaises(RuntimeError):
                trial.change_selection(store(), value)


class CameraBootGuards(unittest.TestCase):
    def setUp(self):
        esp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        base = esp / trial.BASE.relative_to(trial.ESP)
        base.parent.mkdir()
        base.touch()
        self.enterContext(patch.object(trial, 'ESP', esp))
        self.enterContext(patch.object(trial, 'BASE', base))

    def test_entry_changes_only_title_and_tree(self):
        text = ('title Working display\nlinux /kernel/linux\ninitrd /kernel/initrd\n'
                'options root=UUID=test unchanged=1\ndevicetree /torque-display/waveshare-2-8.dtb\n')
        result = trial.make_entry(text, '0123456789abcdef').decode()
        self.assertIn('linux /kernel/linux\n', result)
        self.assertIn('initrd /kernel/initrd\n', result)
        self.assertIn('options root=UUID=test unchanged=1\n', result)
        self.assertIn('/torque-camera0/0123456789abcdef/display-camera0.dtb', result)

    def test_duplicate_boot_field_and_path_escape_are_rejected(self):
        with self.assertRaisesRegex(RuntimeError, 'Duplicate'):
            trial.entry_fields('linux /a\nlinux /b\n')
        with self.assertRaises(RuntimeError):
            trial.safe_esp_path('/../outside')

    def test_activation_requires_root_and_reviewed_hash(self):
        with patch.object(trial.os, 'geteuid', return_value=1000), patch.object(trial, 'command') as cmd:
            with self.assertRaisesRegex(RuntimeError, 'Administrator'):
                trial.install_and_boot('a' * 64)
            cmd.assert_not_called()
        with patch.object(trial.os, 'geteuid', return_value=0), patch.object(trial, 'command') as cmd:
            with self.assertRaisesRegex(RuntimeError, 'expect-plan'):
                trial.install_and_boot(None)
            cmd.assert_not_called()

    def test_busy_torque_prevents_boot_and_app_commands(self):
        state = dict(active=False, pending=False, maintenance=None, owner=None, ready=True)
        for key, value in [('active', True), ('pending', True), ('maintenance', 'test'),
                           ('owner', 'another-agent'), ('ready', False)]:
            with self.subTest(key=key), patch.object(trial, 'runtime', return_value={**state, key: value}), \
                    patch.object(trial, 'user_command') as cmd:
                with self.assertRaisesRegex(RuntimeError, 'no reboot'):
                    trial.idle_ready()
                cmd.assert_not_called()

    def test_default_inspection_does_not_write_or_run_commands(self):
        with tempfile.TemporaryDirectory() as td, patch.object(trial, 'ROOT', Path(td)), \
                patch.object(trial, 'command') as cmd, contextlib.redirect_stdout(io.StringIO()) as buf:
            trial.inspect()
            self.assertTrue(json.loads(buf.getvalue())['source_only'])
            self.assertEqual(list(Path(td).iterdir()), [])
            cmd.assert_not_called()


class CameraActivationTransaction(unittest.TestCase):
    """Exercise writes only in a temporary filesystem; never invoke systemctl."""
    def run_transaction(self, failure=None):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            root = Path(td)
            bundle, esp, state = root / 'bundle', root / 'esp', root / 'state'
            bundle.mkdir()
            (esp / 'loader/entries').mkdir(parents=True)
            loader = esp / 'loader/loader.conf'
            loader.write_bytes(b'default torque-display.conf\n')
            store_path = esp / 'ubootefi.var'
            original_store = store(record('SyntheticOpaque', b'unchanged'))
            store_path.write_bytes(original_store)
            ident = '0123456789abcdef'
            files = {'trial.py': b'# frozen test helper\n', 'display-camera0.dtb': b'candidate',
                     'camera-test.conf': b'title test\n', 'camera-host.dts': b'host',
                     'camera-host.dtbo': b'compiled host'}
            for name, value in files.items():
                (bundle / name).write_bytes(value)
            plan = {'trial_id': ident, 'entry_id': trial.trial_entry_id(ident),
                    'prepared_boot_id': 'before', 'store_before_sha256': trial.sha(original_store),
                    'files': {k: trial.sha(v) for k, v in files.items()}}
            (bundle / 'manifest.json').write_text(json.dumps(plan))
            for name, value in [('ROOT', bundle), ('ESP', esp), ('STATE', state), ('STORE', store_path)]:
                stack.enter_context(patch.object(trial, name, value))
            stack.enter_context(patch.object(trial.os, 'geteuid', return_value=0))
            stack.enter_context(patch.object(trial.os, 'sync'))
            stack.enter_context(patch.object(trial, 'load_plan', return_value=plan))
            stack.enter_context(patch.object(trial, 'verify_baseline'))
            stack.enter_context(patch.object(trial, 'boot_id', return_value='before'))
            stack.enter_context(patch.object(trial, 'efi', side_effect=lambda n:
                                             trial.ORIGINAL_ENTRY if n == 'LoaderEntrySelected' else None))
            stack.enter_context(patch.object(trial, 'root_directory',
                                             side_effect=lambda p, mode=0o755: p.mkdir(mode=mode, parents=True, exist_ok=True)))
            def replace(before, after):
                self.assertEqual(store_path.read_bytes(), before)
                store_path.write_bytes(after)
            stack.enter_context(patch.object(trial, 'replace_store', side_effect=replace))
            calls = []
            def command(*args):
                calls.append(args)
                if args[-1] == 'reboot' and failure == 'reboot':
                    raise RuntimeError('synthetic reboot request failure')
                return 'active\n'
            stack.enter_context(patch.object(trial, 'command', side_effect=command))
            ready_calls = []
            def ready():
                ready_calls.append(True)
                if failure == 'busy-after-arm' and len(ready_calls) == 3:
                    raise RuntimeError('synthetic busy state')
                return {'ready': True}
            stack.enter_context(patch.object(trial, 'idle_ready', side_effect=ready))
            with contextlib.redirect_stdout(io.StringIO()):
                if failure:
                    with self.assertRaises(RuntimeError):
                        trial.install_and_boot('reviewed-hash')
                else:
                    trial.install_and_boot('reviewed-hash')
            self.assertEqual(loader.read_bytes(), b'default torque-display.conf\n')
            receipt = json.loads((state / ident / 'receipt.json').read_text())
            backup = state / ident / 'private/ubootefi-before.var'
            self.assertEqual(backup.read_bytes(), original_store)
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
            self.assertEqual((esp / 'torque-camera0' / ident / 'display-camera0.dtb').read_bytes(), b'candidate')
            if failure:
                self.assertEqual(store_path.read_bytes(), original_store)
            else:
                self.assertEqual(trial.stored(store_path.read_bytes(), 'LoaderEntryOneShot'), plan['entry_id'])
                before_calls = len(calls)
                with self.assertRaisesRegex(RuntimeError, 'stored boot selection'):
                    trial.install_and_boot('reviewed-hash')
                self.assertEqual(len(calls), before_calls)
            return receipt, calls

    def test_one_boot_selection_keeps_default_and_refuses_repeat(self):
        receipt, calls = self.run_transaction()
        self.assertEqual(receipt['phase'], 'ARMED')
        self.assertEqual(sum(c[-1] == 'reboot' for c in calls), 1)

    def test_failed_reboot_request_cancels_only_own_selection(self):
        receipt, _ = self.run_transaction('reboot')
        self.assertEqual(receipt['phase'], 'REBOOT_REQUEST_FAILED_CANCELLED')

    def test_new_busy_work_after_arming_cancels_without_reboot(self):
        receipt, calls = self.run_transaction('busy-after-arm')
        self.assertEqual(receipt['phase'], 'CANCELLED_BEFORE_REBOOT')
        self.assertFalse(any(c[-1] == 'reboot' for c in calls))


if __name__ == '__main__':
    unittest.main()
