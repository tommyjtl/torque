"""Root-side bridge: only the evdev helper is privileged, never the pygame UI."""
import importlib.util
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import time

ROOT = Path(__file__).resolve().parent
PYTHON = Path('/home/arduino/torque/projects/framework-lab-2026-11-01/venv/bin/python')


def load_model():
    spec = importlib.util.spec_from_file_location('touch_alignment_model', ROOT/'visual.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Alignment()


class VisualBridge:
    def __init__(self, desktop=False):
        self.desktop = desktop
        self.process = None
        self.buffer = b''
        self.stopped = False
        self.ready = None

    def receive(self):
        if not select.select([self.process.stdout], [], [], 0)[0]:
            return []
        raw = os.read(self.process.stdout.fileno(), 4096)
        if not raw:
            self.stopped = True
            return []
        self.buffer += raw
        if len(self.buffer) > (16384 if self.desktop else 4096):
            raise RuntimeError('Visual control pipe exceeded bound')
        lines = []
        while b'\n' in self.buffer:
            line, self.buffer = self.buffer.split(b'\n', 1)
            lines.append(line.decode('utf-8'))
        return lines

    def start(self):
        if not PYTHON.is_file():
            raise RuntimeError('Reviewed pygame project interpreter is missing')
        command = ['/usr/sbin/runuser', '-u', 'arduino', '--', str(PYTHON),
                   '-B', '-I', str(ROOT/'visual.py'), '--desktop-stdio' if self.desktop else '--render-stdio']
        # No credential files/environment copied into the graphics child.
        env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'DISPLAY': ':0',
               'XDG_RUNTIME_DIR': '/run/user/1000', 'PYGAME_HIDE_SUPPORT_PROMPT': '1',
               'SDL_VIDEODRIVER': 'x11', 'SDL_AUDIODRIVER': 'dummy'}
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        bufsize=0, env=env, start_new_session=True)
        os.set_blocking(self.process.stdin.fileno(), False)
        os.set_blocking(self.process.stdout.fileno(), False)
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and not self.stopped:
            for line in self.receive():
                if line == 'STOP':
                    raise InterruptedError('Visual check closed before touch activation')
                ready = json.loads(line)
                if ready.get('ready') is not True or ready.get('uid') != 1000 or ready.get('size') != [640, 480] or ready.get('video_driver') != 'x11':
                    raise RuntimeError('Unexpected graphics identity, size or backend')
                if self.desktop and ready.get('input_mode') != 'desktop-sdl-finger':
                    raise RuntimeError('Desktop renderer did not select the ordinary SDL input path')
                self.ready = ready
                return
            time.sleep(.02)
        raise RuntimeError('Unprivileged fullscreen display did not become ready')

    def send(self, state):
        data = (json.dumps(state, separators=(',', ':')) + '\n').encode()
        if len(data) > 4096:
            raise RuntimeError('Visual state exceeded atomic pipe bound')
        try:
            if os.write(self.process.stdin.fileno(), data) != len(data):
                raise RuntimeError('Partial visual state write')
        except BlockingIOError as error:
            raise RuntimeError('Visual display stopped consuming states') from error

    def check_stop(self):
        for line in self.receive():
            if line != 'STOP':
                raise RuntimeError('Unexpected visual control command')
            self.stopped = True
        return self.stopped or self.process.poll() is not None

    def close(self):
        if self.process is None:
            return
        try:
            self.process.stdin.close()  # EOF closes the ordinary user's own window.
            self.process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            if self.process.poll() is None:
                os.killpg(self.process.pid, signal.SIGTERM)
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(self.process.pid, signal.SIGKILL)
                    self.process.wait(timeout=2)
        finally:
            self.process.stdout.close()

    def capture(self, owned, probe, seconds, frame_type):
        model = load_model()
        frames = frame_type()
        started = time.monotonic()
        check_at = send_at = started
        completed_at = None
        stop_reason = 'time-limit'
        while (elapsed := time.monotonic() - started) < seconds:
            if self.check_stop():
                stop_reason = 'window-closed-or-exit-key'
                break
            if time.monotonic() >= check_at:
                s = probe.torque_status()
                if not s['ready'] or s['active'] or s['pending'] or s['owner'] or s['maintenance']:
                    raise RuntimeError('Other Torque work started; ending only the touch trial')
                check_at = time.monotonic() + 1
            if time.monotonic() >= send_at:
                self.send(model.state(seconds - elapsed))
                send_at = time.monotonic() + .03
            readable, _, _ = select.select([owned.fd], [], [], .02)
            if readable:
                raw = os.read(owned.fd, 24 * 64)
                if not raw:
                    raise RuntimeError('Trial input disconnected')
                frames.feed(raw, model.phase, on_frame=model.feed)
                if frames.dropped:
                    raise RuntimeError('Input dropped events; visual check is incomplete')
            if model.done:
                if completed_at is None:
                    completed_at = time.monotonic()
                elif time.monotonic() - completed_at >= 2:
                    stop_reason = 'targets-and-drag-passed'
                    break
        result = frames.report()
        result.update(elapsed_seconds=time.monotonic() - started,
                      driver_stats=(owned.client/'trial_stats').read_text().strip(),
                      visual=model.report(), visual_process=self.ready, stop_reason=stop_reason)
        return result
