"""Temporary GT911 input capture. Default checks metadata; --trial requires root."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
MODULE = 'torque_goodix_trial'
DRIVER = 'torque-goodix-trial'
CLIENT = 'torque_gt911_trial'
NAME = 'Torque GT911 trial'
CCI_SHA = '287ac01694f5c56b1a5bc7ac167495fe288922cb8230386cddf89e5b6eabee93'
EVENT = struct.Struct('@llHHi')
EVIOCGRAB = 0x40044590
PHASES = ('top-left', 'top-right', 'bottom-right', 'bottom-left', 'center', 'drag-and-lift')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def reviewed_files(root=ROOT):
    r = json.loads((root/'build-receipt.json').read_text())
    expected = {'driver/Makefile', 'driver/torque_goodix_trial.c', 'driver/gt911_protocol.h',
                'probe.py', 'trial.py', 'build_trial.py', 'visual.py', 'visual_bridge.py',
                'desktop_input.py', 'desktop_renderer.py', 'desktop_bridge.py'}
    if r['schema'] != 1 or set(r['sources']) != expected or r['module'] != 'build/torque_goodix_trial.ko':
        raise RuntimeError('Unexpected build receipt layout')
    if r['aliases'] != ['i2c:torque_gt911_trial'] or r['dependencies']:
        raise RuntimeError('Unexpected module bindings/dependencies')
    for name, sha in r['sources'].items():
        if digest(root/name) != sha:
            raise RuntimeError('Reviewed source changed: ' + name)
    if digest(root/r['module']) != r['module_sha256']:
        raise RuntimeError('Compiled module changed')
    expected_tools = {'tools/usr/bin/xinput':'4b5a38570075530c3b79f3b55c766af70761c22fc7b3e5da31802a6de8899be7'}
    if r.get('resources') != expected_tools or any(digest(root/n) != sha for n,sha in expected_tools.items()):
        raise RuntimeError('Private reviewed XInput utility differs from the receipt')
    return r


def load_probe():
    # Works with Python -I, without adding the project to global sys.path.
    spec = importlib.util.spec_from_file_location('touch_identity_probe', ROOT/'probe.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def snapshot(probe):
    state = probe.preflight()
    cci = Path('/lib/modules')/probe.KERNEL/'kernel/drivers/i2c/busses/i2c-qcom-cci.ko'
    state['cci_module_sha256'] = digest(cci)
    state['trial_loaded'] = (Path('/sys/module')/MODULE).exists()
    state['stock_goodix_loaded'] = Path('/sys/module/goodix_ts').exists()
    state['kernel_tainted'] = Path('/proc/sys/kernel/tainted').read_text().strip()
    return state


def guard(probe, state, receipt):
    probe.guard(state)
    if receipt['kernel'] != probe.KERNEL or state['cci_module_sha256'] != CCI_SHA:
        raise RuntimeError('Kernel/CCI differs from reviewed build baseline')
    if state['trial_loaded'] or state['stock_goodix_loaded']:
        raise RuntimeError('A touch module is already loaded; leave it alone')
    if EVENT.size != 24 or os.uname().machine != 'aarch64':
        raise RuntimeError('This capture is pinned to the inspected 64-bit ARM ABI')


def preserved(before, after):
    # Kernel taint is reported separately: external modules can taint until reboot.
    keys = ('kernel', 'linux_boot_id', 'bus', 'touch_status', 'touch_compatible',
            'touch_clients_present', 'panel_driver', 'goodix_module_sha256',
            'cci_module_sha256', 'protected_hashes', 'trial_loaded', 'stock_goodix_loaded')
    return all(before[k] == after[k] for k in keys) and all(
        before['torque'][k] == after['torque'][k]
        for k in ('release', 'daemon_epoch', 'mcu_boot_id', 'ready'))


def run(*args):
    result = subprocess.run(args, text=True, capture_output=True, timeout=10)
    if result.returncode:
        raise RuntimeError(Path(args[0]).name + ': ' + result.stderr.strip()[:1000])


class OwnedTrial:
    """Only delete a client/load owned by this invocation; never force removal."""
    def __init__(self, bus, module, devices=Path('/sys/bus/i2c/devices'), command=run):
        self.adapter = devices/f'i2c-{bus}'
        self.client = devices/f'{bus}-0014'
        self.module = module
        self.command = command
        self.loaded = self.attempted = False
        self.fd = None
        self.inode = None
        self.grabbed = False

    def set_grab(self, grab):
        if self.fd is None:
            raise RuntimeError('Trial event fd is not open')
        if grab != self.grabbed:
            fcntl.ioctl(self.fd, EVIOCGRAB, int(grab))
            self.grabbed = grab

    def open(self):
        if self.client.exists():
            raise RuntimeError('Touch client already exists; no changes made')
        self.command('/usr/sbin/insmod', str(self.module))
        self.loaded = True
        # Mark BEFORE the write so normal signal/error cleanup can handle a bound client.
        self.attempted = True
        (self.adapter/'new_device').write_text(CLIENT + ' 0x14\n')
        self.inode = self.client.stat().st_ino
        if (self.client/'name').read_text().strip() != CLIENT:
            raise RuntimeError('Unexpected I2C client identity')
        if not (self.client/'driver').exists() or (self.client/'driver').resolve().name != DRIVER:
            raise RuntimeError('Trial driver did not bind; see kernel log for its probe error')
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            nodes = list((self.client/'input').glob('input*/event*'))
            if len(nodes) == 1 and (Path('/dev/input')/nodes[0].name).exists():
                node = nodes[0]
                break
            time.sleep(.05)
        else:
            raise RuntimeError('One trial event device did not appear')
        if (node.parent/'name').read_text().strip() != NAME:
            raise RuntimeError('Unexpected input device name')
        fd = os.open(Path('/dev/input')/node.name, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        self.fd = fd
        # Confirm the fd is the event device identified beneath our own I2C client.
        if os.fstat(fd).st_rdev != os.makedev(*map(int, (node/'dev').read_text().strip().split(':'))):
            raise RuntimeError('Event-device identity changed')
        name = bytearray(256)
        fcntl.ioctl(fd, 0x81004506, name, True)  # EVIOCGNAME(256)
        if name.split(b'\0')[0].decode() != NAME:
            raise RuntimeError('Event fd belongs to another input device')
        self.set_grab(True)
        return node.name

    def cleanup(self):
        errors = []
        if self.attempted and self.client.exists():
            try:
                if (self.client/'name').read_text().strip() != CLIENT:
                    raise RuntimeError('Client identity changed; refusing to delete it')
                if self.inode is not None and self.client.stat().st_ino != self.inode:
                    raise RuntimeError('Client was replaced; refusing to delete it')
                driver = self.client/'driver'
                if driver.exists() and driver.resolve().name != DRIVER:
                    raise RuntimeError('Client driver changed; refusing to delete it')
                # Keep the grab until input_unregister_device has disconnected users.
                (self.adapter/'delete_device').write_text('0x14\n')
            except (OSError, RuntimeError) as error:
                errors.append(str(error))
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
            self.grabbed = False
        if self.loaded:
            try:
                if self.client.exists():
                    raise RuntimeError('Client remains; trial module left loaded for review')
                self.command('/usr/sbin/rmmod', MODULE)
                self.loaded = False
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                errors.append(str(error))
        return errors


class TouchFrames:
    def __init__(self):
        self.slot = 0
        self.slots = {}
        self.axes = {}
        self.buffer = b''
        self.dropping = False
        self.frames = self.downs = self.releases = self.dropped = self.max_contacts = 0
        self.bounds = None
        self.samples = []
        self.contact_events = []

    def feed(self, raw, phase, on_frame=None):
        self.buffer += raw
        while len(self.buffer) >= EVENT.size:
            seconds, micros, typ, code, value = EVENT.unpack(self.buffer[:EVENT.size])
            self.buffer = self.buffer[EVENT.size:]
            if typ == 0 and code == 3:  # SYN_DROPPED: discard unknown state, don't invent releases.
                self.dropped += 1
                self.dropping = True
                self.slots.clear()
                self.axes.clear()
                continue
            if self.dropping:
                if typ == 0 and code == 0:
                    self.dropping = False
                    self.slot = 0
                continue
            if typ == 3 and code == 0x2f:
                if not 0 <= value < 5:
                    raise RuntimeError('Unexpected MT slot')
                self.slot = value
            elif typ == 3 and code == 0x39:
                ident = value if value >= 0 else self.slots.get(self.slot,{}).get('id')
                if len(self.contact_events) < 128:
                    self.contact_events.append({'event':'down' if value >= 0 else 'up',
                                                'id':ident,'slot':self.slot,'phase':phase,
                                                'kernel_event_seconds':seconds+micros/1000000,
                                                'received_monotonic':time.monotonic()})
                if value < 0:
                    if self.slot in self.slots:
                        self.releases += 1
                    self.slots.pop(self.slot, None)
                else:
                    self.downs += 1
                    old = self.axes.get(self.slot, {})
                    self.slots[self.slot] = {'id': value, 'x': old.get('x'), 'y': old.get('y')}
            elif typ == 3 and code in (0x35, 0x36):
                if not 0 <= value < (480 if code == 0x35 else 640):
                    raise RuntimeError('Unexpected native touch coordinate')
                axis = 'x' if code == 0x35 else 'y'
                self.axes.setdefault(self.slot, {})[axis] = value
                if self.slot in self.slots:
                    self.slots[self.slot][axis] = value
            elif typ == 0 and code == 0:
                self.frames += 1
                self.max_contacts = max(self.max_contacts, len(self.slots))
                points = [dict(slot=k, **v) for k, v in self.slots.items()
                          if v['x'] is not None and v['y'] is not None]
                for p in points:
                    if self.bounds is None:
                        self.bounds = [p['x'], p['y'], p['x'], p['y']]
                    self.bounds = [min(self.bounds[0], p['x']), min(self.bounds[1], p['y']),
                                   max(self.bounds[2], p['x']), max(self.bounds[3], p['y'])]
                if points and sum(s['phase'] == phase for s in self.samples) < 40:
                    self.samples.append({'phase': phase, 'points': points})
                if on_frame is not None:
                    on_frame(points, len(self.slots))

    def report(self):
        return {'frames': self.frames, 'downs_seen': self.downs, 'releases_seen': self.releases,
                'dropped_reports': self.dropped, 'max_contacts': self.max_contacts,
                'active_at_end': len(self.slots), 'native_bounds_xyxy': self.bounds,
                'samples': self.samples, 'partial_bytes_at_end': len(self.buffer),
                'contact_events':self.contact_events,
                'contact_events_truncated':self.downs+self.releases > len(self.contact_events)}


def capture(owned, probe, seconds):
    frames = TouchFrames()
    started = time.monotonic()
    previous = None
    check_at = started
    while (elapsed := time.monotonic() - started) < seconds:
        phase = PHASES[min(5, int(elapsed / seconds * 6))]
        if phase != previous:
            print('TOUCH: ' + phase + ' (lift between targets)', file=sys.stderr, flush=True)
            previous = phase
        if time.monotonic() >= check_at:
            s = probe.torque_status()
            if not s['ready'] or s['active'] or s['pending'] or s['owner'] or s['maintenance']:
                raise RuntimeError('Other Torque work started; ending only the touch trial')
            check_at = time.monotonic() + 1
        readable, _, _ = select.select([owned.fd], [], [], min(.2, max(0, seconds - elapsed)))
        if readable:
            raw = os.read(owned.fd, EVENT.size * 64)
            if not raw:
                raise RuntimeError('Trial input disconnected')
            frames.feed(raw, phase)
    result = frames.report()
    result['elapsed_seconds'] = time.monotonic() - started
    result['driver_stats'] = (owned.client/'trial_stats').read_text().strip()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trial', action='store_true')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--visual', action='store_true', help='Fullscreen raw-coordinate alignment; requires --trial')
    mode.add_argument('--desktop', action='store_true', help='Fullscreen X11/libinput/SDL input test; requires --trial')
    parser.add_argument('--seconds', type=int, default=30, choices=range(12, 61), metavar='12..60')
    args = parser.parse_args()
    if (args.visual or args.desktop) and not args.trial:
        parser.error('--visual/--desktop require --trial')
    receipt = reviewed_files()
    probe = load_probe()
    before = snapshot(probe)
    report = {'phase': 'preflight', 'before': before, 'module_sha256': receipt['module_sha256'],
              'module_loaded_by_this_command': False}
    if not args.trial:
        print(json.dumps(report, indent=2))
        return 0
    if os.geteuid() != 0:
        raise PermissionError('Live input registration requires sudo in your own SSH terminal')
    guard(probe, before, receipt)
    lock = os.open('/run/torque-gt911-trial.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    owned = OwnedTrial(before['bus'], ROOT/receipt['module'])
    visual = None
    old_handlers = {}
    def stop(signum, frame):
        raise InterruptedError('Touch trial interrupted by signal ' + str(signum))
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        old_handlers[sig] = signal.signal(sig, stop)
    report['phase'] = 'temporary-input-trial'
    try:
        # Complete ownership bookkeeping before delivering a pending signal.
        previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, set(old_handlers))
        try:
            if args.visual or args.desktop:
                spec = importlib.util.spec_from_file_location('touch_visual_bridge', ROOT/('desktop_bridge.py' if args.desktop else 'visual_bridge.py'))
                bridge = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(bridge)
                visual = bridge.DesktopBridge() if args.desktop else bridge.VisualBridge()
                visual.start()
                guard(probe, snapshot(probe), receipt)
            report['event_device'] = owned.open()
            report['module_loaded_by_this_command'] = True
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
        if args.desktop:
            visual.activate(owned, probe, TouchFrames, report['event_device'])
        print('READY: desktop touch is active; follow the fullscreen targets.' if args.desktop else
              'READY: touch input is grabbed; follow the fullscreen targets.' if args.visual else
              'READY: touch input is grabbed for this diagnostic; follow the six targets below.',
              file=sys.stderr, flush=True)
        report['capture'] = visual.capture(owned, probe, args.seconds, TouchFrames) if visual else capture(owned, probe, args.seconds)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        report['trial_error'] = str(error)[:1500]
    finally:
        # A second normal termination signal must not interrupt resource cleanup.
        for sig in old_handlers:
            signal.signal(sig, signal.SIG_IGN)
        desktop_errors = []
        if args.desktop and owned.fd is not None:
            try:
                owned.set_grab(True)
            except (OSError, RuntimeError) as error:
                desktop_errors.append('Regrab: ' + str(error)[:500])
        if args.desktop and visual is not None:
            report['desktop_setup'] = {'configuration':visual.configuration, 'error':visual.setup_error,
                                       'sdl_readiness':visual.sdl_readiness}
            try:
                visual.disarm()
                report['desktop_restoration'] = visual.restoration
            except (OSError, ValueError, RuntimeError) as error:
                desktop_errors.append('Desktop restoration: ' + str(error)[:500])
        report['cleanup_errors'] = desktop_errors + owned.cleanup()
        if visual is not None:
            try:
                visual.close()
            except (OSError, subprocess.SubprocessError) as error:
                report['cleanup_errors'].append('Visual cleanup: ' + str(error)[:500])
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)
        os.close(lock)
    after = snapshot(probe)
    report['after'] = after
    report['protected_baseline_preserved'] = preserved(before, after)
    report['kernel_taint_changed'] = before['kernel_tainted'] != after['kernel_tainted']
    report['trial_removed'] = not after['trial_loaded'] and not after['touch_clients_present']
    print(json.dumps(report, indent=2))
    c = report.get('capture', {})
    summary = {k: c.get(k) for k in ('frames', 'downs_seen', 'releases_seen', 'dropped_reports',
                                   'active_at_end', 'native_bounds_xyxy', 'driver_stats')}
    summary.update(trial_error=report.get('trial_error'), cleanup_errors=report['cleanup_errors'],
                   trial_removed=report['trial_removed'],
                   protected_baseline_preserved=report['protected_baseline_preserved'])
    if args.visual or args.desktop:
        summary['mapping_passed'] = c.get('visual', {}).get('mapping_passed', False)
        summary['stop_reason'] = c.get('stop_reason')
    if args.desktop:
        summary['desktop_input_passed'] = c.get('desktop_input_passed', False)
        summary['raw_sdl_contact_counts_match'] = c.get('raw_sdl_contact_counts_match', False)
    print('RESULT: ' + json.dumps(summary), file=sys.stderr, flush=True)
    return int(bool(report.get('trial_error') or report['cleanup_errors'] or
                    not report['protected_baseline_preserved'] or not report['trial_removed'] or
                    (args.visual and not summary['mapping_passed']) or
                    (args.desktop and not summary['desktop_input_passed'])))


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({'phase': 'refused', 'error': str(error)[:1500]}, indent=2))
        print('REFUSED: ' + str(error)[:1500], file=sys.stderr, flush=True)
        raise SystemExit(1)
