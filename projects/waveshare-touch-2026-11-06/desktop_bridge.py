"""Temporary desktop-input trial; raw evdev is an observer, never the UI source."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import select
import time

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('desktop_visual_bridge', ROOT/'visual_bridge.py')
BASE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BASE)


def idle(status):
    return status['ready'] and not any(status[k] for k in ('active','pending','owner','maintenance'))


def healthy_stats(text):
    values = dict(part.split('=',1) for part in text.split())
    if set(values) != {'polls','reports','errors','ack_errors','halted'}:
        return False
    return all(values[k].isdigit() for k in values) and int(values['polls']) > 0 and int(values['reports']) > 0 and all(int(values[k]) == 0 for k in ('errors','ack_errors','halted'))


class DesktopBridge(BASE.VisualBridge):
    def __init__(self):
        super().__init__(desktop=True)
        self.configuration = None
        self.restoration = None
        self.result = None
        self.setup_error = None
        self.phase = 'top-left'
        self.sdl_readiness = None
        self.activation_snapshot = None

    def messages(self):
        records = []
        for line in self.receive():
            if line == 'STOP':
                raise InterruptedError('Desktop window closed')
            record = json.loads(line)
            if record.get('kind') == 'error':
                self.setup_error = record
                raise RuntimeError('Desktop ' + record.get('operation','input') + ' failed: ' + record.get('error','unknown error'))
            if record.get('kind') not in ('configured','armed','progress','result','disarmed'):
                raise RuntimeError('Unexpected desktop response')
            records.append(record)
        return records

    def wait(self, kind, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for record in self.messages():
                if record['kind'] == kind:
                    return record
                if record['kind'] == 'result':
                    raise InterruptedError('Desktop check stopped: ' + record.get('reason','unknown'))
                raise RuntimeError('Unexpected desktop setup response')
            if self.stopped or self.process.poll() is not None:
                raise RuntimeError('Desktop renderer disconnected')
            time.sleep(.02)
        raise RuntimeError('Desktop ' + kind + ' response timed out')

    def activate(self, owned, probe, frame_type, event_device):
        self.send({'desktop_action':'configure','node':'/dev/input/' + event_device})
        self.configuration = self.wait('configured', 8)['configuration']
        if not idle(probe.torque_status()):
            raise RuntimeError('Other Torque work started before desktop activation')
        self.send({'desktop_action':'arm'})
        armed = self.wait('armed', 3)
        self.sdl_readiness = armed.get('sdl_touch_ready',{})
        expected = int(self.configuration['before']['device_id'])
        if (self.sdl_readiness.get('touch_id') != expected or
            expected not in self.sdl_readiness.get('registered_ids_after',[]) or
            self.sdl_readiness.get('active_fingers') != 0 or
            self.sdl_readiness.get('synthetic_touch_sent') is not False):
            raise RuntimeError('SDL readiness did not verify the matched, idle touchscreen')
        # Reject a held finger before activation. Discard no unobserved active contact.
        initial = frame_type()
        for _ in range(64):
            try:
                raw = os.read(owned.fd, 24 * 64)
            except BlockingIOError:
                break
            if not raw:
                raise RuntimeError('Trial input disconnected before desktop activation')
            initial.feed(raw, 'setup')
        else:
            raise RuntimeError('Input did not become quiet before desktop activation')
        if initial.slots or initial.dropped or initial.buffer:
            raise RuntimeError('Lift fingers before READY and retry the desktop test')
        self.activation_snapshot = initial.report()
        # The UI has registered this ID before any physical contact can reach it.
        owned.set_grab(False)

    def disarm(self):
        if self.process is None or self.process.poll() is not None:
            if self.configuration is not None:
                raise RuntimeError('Desktop renderer exited before restoration acknowledgement')
            return
        self.send({'desktop_action':'disarm'})
        # A result may already be queued when a signal or timeout begins cleanup.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            for record in self.messages():
                if record['kind'] == 'disarmed':
                    self.restoration = record['restoration']
                    if self.configuration is not None and not self.restoration.get('restored'):
                        raise RuntimeError('Desktop properties did not restore')
                    return
            if self.stopped:
                break
            time.sleep(.02)
        raise RuntimeError('Desktop restoration acknowledgement timed out')

    def capture(self, owned, probe, seconds, frame_type):
        frames = frame_type()
        started = time.monotonic()
        send_at = check_at = started
        completed_at = None
        executor = ThreadPoolExecutor(max_workers=1)
        future = None
        try:
            while (elapsed := time.monotonic() - started) < seconds:
                for record in self.messages():
                    if record['kind'] == 'progress':
                        self.phase = record['phase']
                    elif record['kind'] == 'result' and self.result is None:
                        self.result = record
                        completed_at = time.monotonic()
                    else:
                        raise RuntimeError('Unexpected response during desktop capture')
                if self.stopped or self.process.poll() is not None:
                    raise RuntimeError('Desktop window disconnected during capture')
                if future is not None and future.done():
                    if not idle(future.result()):
                        raise RuntimeError('Other Torque work started; ending only the desktop trial')
                    future = None
                if future is None and time.monotonic() >= check_at:
                    future = executor.submit(probe.torque_status)
                    check_at = time.monotonic() + 1
                if time.monotonic() >= send_at:
                    self.send({'desktop_action':'heartbeat','remaining':max(0,int(seconds-elapsed))})
                    send_at = time.monotonic() + .2
                if select.select([owned.fd], [], [], .02)[0]:
                    raw = os.read(owned.fd, 24 * 64)
                    if not raw:
                        raise RuntimeError('Trial input disconnected')
                    frames.feed(raw, self.phase)  # NO callback to the display/model.
                    if frames.dropped:
                        raise RuntimeError('Raw observer dropped reports; desktop trial incomplete')
                if completed_at is not None and time.monotonic()-completed_at >= 2:
                    break
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        result = frames.report()
        ui = self.result or {'visual':{'mapping_passed':False}, 'desktop_events':{}, 'reason':'time-limit'}
        e = ui['desktop_events']
        correlated = (frames.downs == e.get('finger_downs') == e.get('finger_ups') == frames.releases
                      and frames.downs >= 6 and not frames.slots and e.get('active_fingers') == 0)
        driver_stats = (owned.client/'trial_stats').read_text().strip()
        healthy = healthy_stats(driver_stats)
        result.update(elapsed_seconds=time.monotonic()-started,
                      driver_stats=driver_stats, driver_health_passed=healthy,
                      visual=ui['visual'], desktop_events=e, xinput_configuration=self.configuration,
                      sdl_readiness=self.sdl_readiness,
                      raw_before_activation=self.activation_snapshot,
                      visual_process=self.ready, stop_reason=ui['reason'],
                      raw_sdl_contact_counts_match=correlated,
                      desktop_input_passed=bool(ui['visual'].get('mapping_passed') and correlated and healthy),
                      raw_coordinates_fed_to_ui=False)
        return result
