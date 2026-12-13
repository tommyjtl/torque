import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]/'projects/waveshare-touch-2026-11-06'
SPEC = importlib.util.spec_from_file_location('touch_trial', ROOT/'trial.py')
trial = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trial)


def event(typ, code, value):
    return trial.EVENT.pack(0, 0, typ, code, value)


class TouchEventTests(unittest.TestCase):
    def test_fragmented_real_abi_frames_track_down_motion_release(self):
        f = trial.TouchFrames()
        raw = (event(3, 0x39, 10) + event(3, 0x35, 100) + event(3, 0x36, 200) +
               event(0, 0, 0) + event(3, 0x35, 120) + event(0, 0, 0) +
               event(3, 0x39, -1) + event(0, 0, 0))
        for i in range(0, len(raw), 7):
            f.feed(raw[i:i+7], 'center')
        r = f.report()
        self.assertEqual((r['frames'], r['downs_seen'], r['releases_seen'], r['active_at_end']), (3, 1, 1, 0))
        self.assertEqual(r['native_bounds_xyxy'], [100, 200, 120, 200])
        self.assertEqual(r['partial_bytes_at_end'], 0)

    def test_slot_coordinates_persist_when_kernel_omits_unchanged_axis(self):
        f = trial.TouchFrames()
        f.feed(event(3, 0x39, 1)+event(3, 0x35, 50)+event(3, 0x36, 60)+event(0, 0, 0), 'first')
        f.feed(event(3, 0x39, -1)+event(0, 0, 0), 'first')
        f.feed(event(3, 0x39, 2)+event(0, 0, 0), 'second')
        self.assertEqual(f.samples[-1]['points'][0]['x'], 50)
        self.assertEqual(f.samples[-1]['points'][0]['y'], 60)

    def test_simultaneous_contacts_and_releases(self):
        f = trial.TouchFrames()
        f.feed(event(3, 0x39, 4)+event(3, 0x2f, 3)+event(3, 0x39, 5)+event(0, 0, 0), 'center')
        self.assertEqual(f.report()['max_contacts'], 2)
        f.feed(event(3, 0x39, -1)+event(3, 0x2f, 0)+event(3, 0x39, -1)+event(0, 0, 0), 'center')
        self.assertEqual(f.report()['releases_seen'], 2)

    def test_dropped_input_discards_unknown_state_without_fake_release(self):
        f = trial.TouchFrames()
        f.feed(event(3, 0x39, 7)+event(3, 0x35, 10)+event(0, 3, 0)+
               event(3, 0x39, -1)+event(0, 0, 0), 'center')
        self.assertEqual(f.report()['dropped_reports'], 1)
        self.assertEqual(f.report()['releases_seen'], 0)
        self.assertEqual(f.axes, {})

    def test_invalid_slot_and_coordinates_stop_capture(self):
        for code, value in ((0x2f, 5), (0x35, 480), (0x36, -1)):
            with self.assertRaises(RuntimeError):
                trial.TouchFrames().feed(event(3, code, value), 'center')

    def test_samples_are_bounded_per_phase_so_later_targets_remain_visible(self):
        f = trial.TouchFrames()
        f.feed(event(3, 0x39, 1)+event(3, 0x35, 10)+event(3, 0x36, 20), 'top-left')
        for phase in trial.PHASES:
            f.feed(event(0, 0, 0)*100, phase)
        self.assertEqual(len(f.samples), 240)
        self.assertEqual({s['phase'] for s in f.samples}, set(trial.PHASES))


class TouchResourceTests(unittest.TestCase):
    def fixture(self, root):
        (root/'i2c-0').mkdir()
        client = root/'0-0014'
        client.mkdir()
        (client/'name').write_text(trial.CLIENT)
        driver = root/trial.DRIVER
        driver.mkdir()
        (client/'driver').symlink_to(driver)
        return client

    def test_cleanup_deletes_own_client_before_closing_grab_then_unloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = self.fixture(root)
            log = []
            o = trial.OwnedTrial(0, root/'module.ko', root, lambda *a: log.append(a))
            o.attempted = o.loaded = True
            o.inode = client.stat().st_ino
            o.fd = 123
            original = Path.write_text
            original_close = trial.os.close
            def close(fd):
                if fd == 123:
                    log.append(('close', fd))
                else:
                    original_close(fd)
            def write(path, text, *a, **kw):
                if path == o.adapter/'delete_device':
                    log.append('delete')
                    self.assertEqual(text, '0x14\n')
                    shutil.rmtree(client)
                    return len(text)
                return original(path, text, *a, **kw)
            with patch.object(Path, 'write_text', write), patch.object(trial.os, 'close', close):
                self.assertEqual(o.cleanup(), [])
            self.assertEqual(log, ['delete', ('close', 123), ('/usr/sbin/rmmod', trial.MODULE)])

    def test_never_deletes_a_preexisting_client_or_unloads_unowned_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = self.fixture(root)
            commands = []
            o = trial.OwnedTrial(0, root/'module.ko', root, lambda *a: commands.append(a))
            with self.assertRaises(RuntimeError):
                o.open()
            self.assertEqual(o.cleanup(), [])
            self.assertTrue(client.exists())
            self.assertEqual(commands, [])

    def test_replaced_client_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = self.fixture(root)
            commands = []
            o = trial.OwnedTrial(0, root/'module.ko', root, lambda *a: commands.append(a))
            o.attempted = o.loaded = True
            o.inode = client.stat().st_ino + 1
            self.assertEqual(len(o.cleanup()), 2)
            self.assertTrue(client.exists())
            self.assertEqual(commands, [])

    def test_unbound_owned_client_is_still_deleted_after_probe_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = self.fixture(root)
            (client/'driver').unlink()
            o = trial.OwnedTrial(0, root/'module.ko', root)
            o.attempted = True
            o.cleanup()
            self.assertEqual((root/'i2c-0/delete_device').read_text(), '0x14\n')

    def test_default_preflight_cannot_load_or_register_input(self):
        with patch.object(trial, 'reviewed_files', return_value={'module_sha256': 'fixture'}), \
             patch.object(trial, 'load_probe', return_value=object()), \
             patch.object(trial, 'snapshot', return_value={'metadata': True}), \
             patch.object(trial, 'OwnedTrial') as owned, \
             patch.object(trial, 'guard') as guard, \
             patch.object(trial.sys, 'argv', ['trial.py']), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(trial.main(), 0)
            self.assertEqual(json.loads(out.getvalue())['phase'], 'preflight')
            owned.assert_not_called()
            guard.assert_not_called()

    def test_capture_stops_when_other_torque_work_starts(self):
        from types import SimpleNamespace
        busy = SimpleNamespace(torque_status=lambda: {'ready': True, 'active': True})
        with self.assertRaisesRegex(RuntimeError, 'Other Torque work started'):
            trial.capture(SimpleNamespace(fd=123), busy, 30)

    def test_changed_module_and_source_receipts_are_rejected(self):
        names = ('driver/Makefile', 'driver/torque_goodix_trial.c', 'driver/gt911_protocol.h',
                 'probe.py', 'trial.py', 'build_trial.py', 'visual.py', 'visual_bridge.py',
                 'desktop_input.py', 'desktop_renderer.py', 'desktop_bridge.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (*names, 'build/torque_goodix_trial.ko'):
                p = root/name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('fixture')
            r = {'schema': 1, 'sources': {n: trial.digest(root/n) for n in names},
                 'module': 'build/torque_goodix_trial.ko', 'module_sha256': trial.digest(root/'build/torque_goodix_trial.ko'),
                 'aliases': ['i2c:torque_gt911_trial'], 'dependencies': ''}
            resource = root/'tools/usr/bin/xinput'
            resource.parent.mkdir(parents=True)
            resource.write_text('fixture-tool')
            resource_sha = '4b5a38570075530c3b79f3b55c766af70761c22fc7b3e5da31802a6de8899be7'
            r['resources'] = {'tools/usr/bin/xinput':resource_sha}
            (root/'build-receipt.json').write_text(json.dumps(r))
            original_digest = trial.digest
            def fake_resource_digest(path):
                return resource_sha if path == resource and resource.read_text() == 'fixture-tool' else original_digest(path)
            with patch.object(trial, 'digest', side_effect=fake_resource_digest):
                self.assertEqual(trial.reviewed_files(root), r)
                resource.write_text('changed-tool')
                with self.assertRaisesRegex(RuntimeError, 'XInput utility'):
                    trial.reviewed_files(root)
                resource.write_text('fixture-tool')
                (root/'trial.py').write_text('changed')
                with self.assertRaisesRegex(RuntimeError, 'source changed'):
                    trial.reviewed_files(root)
                (root/'trial.py').write_text('fixture')
                (root/r['module']).write_text('changed')
                with self.assertRaisesRegex(RuntimeError, 'module changed'):
                    trial.reviewed_files(root)


HARNESS = r'''
#include <assert.h>
#include <errno.h>
#include <string.h>
#include "gt911_protocol.h"
struct context { int calls, offset, fail_at, positive; unsigned short start; };
static int fake(void *ctx, unsigned short reg, unsigned char *buf, int len) {
    struct context *c = ctx;
    assert(len > 0 && len <= 12);
    assert(reg == c->start + c->offset);
    c->calls++;
    if (c->calls == c->fail_at) return c->positive ? 1 : -ENXIO;
    for (int i = 0; i < len; i++) buf[i] = (reg+i) & 255;
    c->offset += len;
    return 0;
}
int main(void) {
    unsigned char buf[186];
    for (int len = 1; len <= 186; len++) {
        struct context c = { .start = 0x8047 };
        assert(trial_read_chunks(&c, c.start, buf, len, fake) == 0);
        assert(c.calls == (len+11)/12 && c.offset == len);
        for (int i=0; i<len; i++) assert(buf[i] == ((c.start+i)&255));
    }
    struct context c = { .start = 0x8140, .fail_at = 2 };
    assert(trial_read_chunks(&c, c.start, buf, 40, fake) == -ENXIO);
    assert(c.calls == 2 && c.offset == 12);
    c.calls = c.offset = 0; c.positive = 1;
    assert(trial_read_chunks(&c, c.start, buf, 40, fake) == -EIO);
    assert(c.calls == 2);
    assert(trial_read_chunks(&c, 65535, buf, 2, fake) == -EINVAL);
    assert(trial_read_chunks(&c, 0, buf, -1, fake) == -EINVAL);
    assert(trial_read_chunks(&c, 0, NULL, 1, fake) == -EINVAL);
    unsigned char data[42] = { 0x82, 0, 100, 0, 200, 0, 1, 0, 0, 4, 223, 1, 127, 2, 1, 0, 0, 0 };
    struct trial_contact points[5];
    assert(trial_decode(data, 18, points) == 2);
    assert(points[1].id == 4 && points[1].x == 479 && points[1].y == 639);
    assert(trial_decode(data, 17, points) == -EPROTO);
    data[9] = 0; assert(trial_decode(data, 18, points) == -EPROTO);
    data[9] = 5; assert(trial_decode(data, 18, points) == -EPROTO);
    data[9] = 4; data[1] = 0x80; assert(trial_decode(data, 18, points) == -EPROTO);
    data[1] = 0; data[10] = 224; assert(trial_decode(data, 18, points) == -EPROTO);
    data[0] = 0x86; assert(trial_decode(data, 42, points) == -EPROTO);
    data[0] = 0; assert(trial_decode(data, 42, points) == -EPROTO);
    data[0] = 0x80; assert(trial_decode(data, 2, points) == 0);
    return 0;
}
'''


class TouchProtocolCTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'Native C compiler unavailable')
    def test_actual_driver_core_chunking_failures_and_malformed_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/'harness.c'
            binary = Path(tmp)/'harness'
            source.write_text(HARNESS)
            result = subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                                     '-I', str(ROOT/'driver'), str(source), '-o', str(binary)],
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
