"""Ordinary-user XInput configuration and SDL finger event accounting."""
import importlib.util
import json
import math
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parent
TOOL = ROOT/'tools/usr/bin/xinput'
NAME = 'Torque GT911 trial'
CTM = 'Coordinate Transformation Matrix'
CAL = 'libinput Calibration Matrix'
IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1]
INVERT = [-1, 0, 1, 0, -1, 1, 0, 0, 1]


def properties(text):
    values = {}
    for line in text.splitlines():
        m = re.fullmatch(r'\s*(.*?)\s+\([0-9]+\):\s*(.*?)\s*', line)
        if m:
            if m[1] in values:
                raise RuntimeError('Duplicate XInput property')
            values[m[1]] = m[2]
    return values


def matrix(text):
    values = [float(v.strip()) for v in text.split(',')]
    if len(values) != 9 or not all(math.isfinite(v) for v in values):
        raise RuntimeError('Unexpected XInput matrix')
    return values


def ensure_sdl_touch_ready(api, touch_id, pump=lambda:None, clear_error=lambda:None):
    """Refresh an unknown XI2 ID with a public query, never a synthetic contact.

    SDL 2.32 X11 discovers hotplugged touch IDs lazily. SDL_GetTouch resets its
    registry for an unknown ID but returns NULL to that first caller. A finger-
    count query triggers the same refresh without sacrificing a real touch.
    """
    touch_id = int(touch_id)
    if touch_id <= 0:
        raise RuntimeError('Expected a real XInput touchscreen ID')
    pump()
    clear_error()
    def checked_call(label, operation):
        try:
            return operation()
        except Exception as error:
            reason = str(error) or '<empty error message>'
            raise RuntimeError('SDL readiness ' + label + ': ' + type(error).__name__ + ': ' + reason) from error
    def registered_ids():
        count = checked_call('get_num_devices', api.get_num_devices)
        if not isinstance(count,int) or not 0 <= count <= 64:
            raise RuntimeError('Unexpected SDL touch registry size')
        return [checked_call('get_device(' + str(i) + ')',lambda i=i:api.get_device(i)) for i in range(count)]
    before = registered_ids()
    queried = touch_id not in before
    query_exception = None
    if queried:
        try:
            api.get_num_fingers(touch_id)
        except Exception as error:
            # pygame exposes SDL's unknown-ID refresh as pygame.error. It is
            # only acceptable if enumeration below proves registration happened.
            query_exception = type(error).__name__ + ': ' + str(error)[:400]
        finally:
            clear_error()
    pump()
    after = registered_ids()
    if touch_id not in after:
        raise RuntimeError('SDL did not register the matched XInput touch device')
    clear_error()
    # pygame-ce 2.5.8 raises pygame.error for a zero finger COUNT. Its finger
    # lookup correctly returns None for an empty, registered device. Do not
    # reinterpret an arbitrary blank exception as zero.
    try:
        first = checked_call('get_finger(' + str(touch_id) + ',0)',lambda:api.get_finger(touch_id,0))
    finally:
        clear_error()
    if first is not None:
        raise RuntimeError('Lift fingers before READY; SDL already sees an active contact')
    return {'touch_id':touch_id, 'registered_ids_before':before, 'registered_ids_after':after,
            'refreshed_by_finger_count_query':queried, 'active_fingers':0,
            'idle_probe':'registered ID + get_finger(id,0) is None',
            'synthetic_touch_sent':False, 'unknown_id_query_exception':query_exception}


class XInput:
    def __init__(self, node, command=None):
        if not re.fullmatch(r'/dev/input/event[0-9]{1,3}', node):
            raise ValueError('Only the helper-identified event node may be configured')
        self.node = node
        self.device = None
        self.before = None
        self.after = None
        self.command = command or self.run

    @staticmethod
    def run(*args):
        r = subprocess.run([str(TOOL), *args], text=True, capture_output=True, timeout=2)
        if r.returncode:
            raise RuntimeError('Private xinput: ' + r.stderr.strip()[:400])
        return r.stdout

    def find(self):
        ids = self.command('list', '--id-only', NAME).split()
        if len(ids) != 1 or not re.fullmatch(r'[0-9]{1,3}', ids[0]):
            raise RuntimeError('Expected exactly one uniquely named trial XInput device')
        props = properties(self.command('list-props', ids[0]))
        if props.get('Device Node') != json.dumps(self.node):
            raise RuntimeError('XInput event node does not match the helper-owned client')
        return ids[0], props

    def checked(self):
        device, props = self.find()
        if self.device is not None and self.device != device:
            raise RuntimeError('Trial XInput identity changed')
        return device, props

    def snapshot(self, props):
        if CTM not in props or CAL not in props:
            raise RuntimeError('Expected X11 transform and libinput calibration properties')
        if props.get('Device Enabled') not in ('0', '1'):
            raise RuntimeError('Unexpected enabled state')
        return {'device_id': self.device, 'node': self.node,
                'enabled': int(props['Device Enabled']), 'ctm': matrix(props[CTM]),
                'libinput_calibration': matrix(props[CAL])}

    def set_matrix(self, prop, values):
        if prop != CTM:
            raise ValueError('This trial writes only the X11 coordinate transform, never libinput driver properties')
        self.checked()
        self.command('set-prop', '--type=float', self.device, prop, *[str(v) for v in values])

    def disable(self):
        if self.device is not None:
            device, _ = self.checked()
            self.command('disable', device)

    def configure(self):
        deadline = time.monotonic() + 4
        while True:
            try:
                self.device, props = self.find()
                break
            except RuntimeError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.05)
        self.before = self.snapshot(props)
        if self.before['enabled'] != 1:
            raise RuntimeError('New trial device is disabled by the desktop; no override performed')
        if self.before['libinput_calibration'] != IDENTITY:
            raise RuntimeError('Expected identity libinput calibration; no transform applied. Review the saved properties.')
        self.disable()
        # Driver properties cannot be written while disabled. Identity is already
        # correct here; leave it untouched and use only the X server's CTM.
        if self.before['ctm'] != INVERT:
            self.set_matrix(CTM, INVERT)
        _, props = self.checked()
        self.after = self.snapshot(props)
        if self.after['ctm'] != INVERT or self.after['libinput_calibration'] != IDENTITY or self.after['enabled']:
            raise RuntimeError('Desktop transform readback did not match the requested temporary values')
        return {'before': self.before, 'configured': self.after}

    def arm(self):
        device, props = self.checked()
        if matrix(props[CTM]) != INVERT or matrix(props[CAL]) != IDENTITY:
            raise RuntimeError('Desktop transform changed before activation')
        self.command('enable', device)
        _, props = self.checked()
        if props.get('Device Enabled') != '1':
            raise RuntimeError('Trial XInput device did not enable')

    def restore_disabled(self):
        if self.before is None:
            return {'restored': False, 'reason': 'configuration-not-started'}
        self.disable()
        _, props = self.checked()
        if matrix(props[CAL]) != self.before['libinput_calibration']:
            raise RuntimeError('Libinput calibration changed concurrently; leaving it untouched for client removal')
        if matrix(props[CTM]) != self.before['ctm']:
            self.set_matrix(CTM, self.before['ctm'])
        _, props = self.checked()
        current = self.snapshot(props)
        ok = current['ctm'] == self.before['ctm'] and current['libinput_calibration'] == self.before['libinput_calibration'] and not current['enabled']
        if not ok:
            raise RuntimeError('Temporary property restoration did not verify')
        return {'restored': True, 'disabled_for_client_removal': True, 'properties': current}


def load_alignment():
    spec = importlib.util.spec_from_file_location('desktop_alignment', ROOT/'visual.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.Alignment()


class DesktopEvents:
    """Only SDL FINGER events score the test. Mouse/VNC clicks cannot pass it."""
    def __init__(self, model):
        self.model = model
        self.points = {}
        self.downs = self.ups = self.motions = 0
        self.contact_events = []
        self.expected_touch_id = None

    def finger(self, kind, touch_id, finger_id, x, y):
        if self.expected_touch_id is not None and touch_id != self.expected_touch_id:
            raise RuntimeError('SDL finger event belongs to another touch device')
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in (x, y)):
            raise RuntimeError('SDL touch coordinates outside the window')
        key = (touch_id, finger_id)
        if kind == 'down':
            if key in self.points:
                raise RuntimeError('Duplicate SDL finger down')
            self.downs += 1
            self.points[key] = {'id': str(key), 'x': x*639, 'y': y*479}
        elif kind == 'motion':
            if key not in self.points:
                raise RuntimeError('SDL motion without finger down')
            self.motions += 1
            self.points[key].update(x=x*639, y=y*479)
        elif kind == 'up':
            if key not in self.points:
                raise RuntimeError('SDL release without finger down')
            self.ups += 1
            self.points[key].update(x=x*639, y=y*479)
            self.model.feed_display(list(self.points.values()), len(self.points))
            self.points.pop(key)
        else:
            raise ValueError('Unknown finger event')
        if kind in ('down','up') and len(self.contact_events) < 48:
            self.contact_events.append({'event':kind,'touch_id':touch_id,'finger_id':finger_id,
                                        'received_monotonic':time.monotonic(),'display_xy':[x*639,y*479]})
        # Coordinates are ALREADY transformed by X11. Never invert them again.
        self.model.feed_display(list(self.points.values()), len(self.points))

    def report(self):
        return {'input_path': 'X11/libinput -> SDL FINGER events',
                'finger_downs': self.downs, 'finger_ups': self.ups,
                'finger_motions': self.motions, 'active_fingers': len(self.points),
                'ordinary_mouse_events_score': False, 'expected_touch_id':self.expected_touch_id,
                'contact_events':self.contact_events,
                'contact_events_truncated':self.downs+self.ups > len(self.contact_events)}
