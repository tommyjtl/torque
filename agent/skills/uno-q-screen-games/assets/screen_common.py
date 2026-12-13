"""Finite screen-demo setup, explicit project interpreter, and aggregate metrics."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import resource
import sys
import time
from contextlib import nullcontext


def options(kind):
    parser = argparse.ArgumentParser(description=f'Finite Torque {kind} starter')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--play', action='store_true')
    mode.add_argument('--preview', action='store_true')
    parser.add_argument('--seconds', type=float, default=15)
    parser.add_argument('--input', choices=('none', 'keypad'), default='none')
    parser.add_argument('--python', type=Path, help='Reviewed project venv interpreter')
    parser.add_argument('--display')
    parser.add_argument('--xauthority', type=Path)
    parser.add_argument('--width', type=int, default=440)
    parser.add_argument('--height', type=int, default=320)
    parser.add_argument('--windowed', action='store_true',
                        help='Use a debugging window instead of desktop fullscreen')
    parser.add_argument('--objects', type=int, default=25)
    parser.add_argument('--output', type=Path, default=Path('screen-trial'))
    args = parser.parse_args()
    if not 1 <= args.seconds <= 90:
        parser.error('--seconds must be 1..90')
    if not 160 <= args.width <= 1920 or not 120 <= args.height <= 1080:
        parser.error('unsupported window dimensions')
    if not 1 <= args.objects <= 1000:
        parser.error('--objects must be 1..1000')
    args.output = args.output.absolute()
    if not args.play:
        print(json.dumps({'kind': kind, 'preview': True, 'seconds': args.seconds,
                          'input': args.input, 'window': [args.width, args.height],
                          'fullscreen': not args.windowed,
                          'objects': args.objects}))
        return None
    if args.python:
        interpreter = args.python.absolute()
        if not interpreter.is_file() or not os.access(interpreter, os.X_OK):
            parser.error('project interpreter is missing or not executable')
        if interpreter != Path(sys.executable).absolute():
            spec = importlib.util.find_spec('torque')
            env = os.environ.copy()
            if spec and spec.origin:
                env['TORQUE_SCREEN_SDK_ROOT'] = str(Path(spec.origin).resolve().parent.parent)
            os.execve(str(interpreter), [str(interpreter), *sys.argv], env)
    sdk_root = os.environ.get('TORQUE_SCREEN_SDK_ROOT')
    if sdk_root:
        sys.path.append(sdk_root)
    if args.display:
        os.environ['DISPLAY'] = args.display
    if args.xauthority:
        if not args.xauthority.is_file():
            parser.error('desktop authentication file is missing')
        os.environ['XAUTHORITY'] = str(args.xauthority)
    if not os.environ.get('DISPLAY') and not os.environ.get('WAYLAND_DISPLAY'):
        parser.error('no desktop endpoint; pass the discovered --display')
    return args


def raylib_window(r, args, title):
    """Use the current monitor's desktop mode without changing its resolution."""
    if not args.windowed:
        r.set_config_flags(r.FLAG_WINDOW_HIDDEN)
    r.init_window(args.width, args.height, title)
    if not r.is_window_ready():
        raise RuntimeError('Raylib could not create a desktop window')
    if not args.windowed:
        r.toggle_borderless_windowed()
        r.clear_window_state(r.FLAG_WINDOW_HIDDEN)
        if not r.is_window_state(r.FLAG_BORDERLESS_WINDOWED_MODE):
            r.close_window()
            raise RuntimeError('Raylib desktop fullscreen could not be enabled')
    args.width, args.height = r.get_screen_width(), r.get_screen_height()


def input_context(args):
    if args.input == 'none':
        return nullcontext(None)
    from torque.input import Keypad
    return Keypad()


def controls(keypad):
    if keypad is None:
        return 0, 0, False, False
    pause = exit_requested = False
    for event in keypad.poll(timeout=0):
        if event.action == 'press':
            pause ^= event.key in ('KP5', '5', 'KNOB_PRESS')
            exit_requested |= event.key in ('KP0', '0', 'ESC')
    held = keypad.is_down
    horizontal = int(any(held(k) for k in ('KP6', '6', 'RIGHT'))) - int(
        any(held(k) for k in ('KP4', '4', 'LEFT')))
    vertical = int(any(held(k) for k in ('KP8', '8', 'UP'))) - int(
        any(held(k) for k in ('KP2', '2', 'DOWN')))
    return horizontal, vertical, pause, exit_requested


class Metrics:
    def __init__(self, args, framework):
        self.args, self.framework = args, framework
        self.start = self.last = time.perf_counter()
        self.wall = self.cpu = None
        self.intervals = []
        self.actions = dict(horizontal_frames=0, vertical_frames=0, pause=0)

    def tick(self):
        now = time.perf_counter()
        dt = now - self.last
        self.last = now
        if now - self.start >= 2:
            if self.wall is None:
                self.wall, self.cpu = now, time.process_time()
            else:
                self.intervals.append(dt)
        return min(dt, .05), now - self.start < self.args.seconds

    def save(self):
        now = time.perf_counter()
        ordered = sorted(self.intervals)
        result = dict(framework=self.framework, objects=self.args.objects,
                      elapsed_s=now-self.start, window=[self.args.width, self.args.height],
                      fullscreen=not self.args.windowed,
                      input=self.args.input, actions=self.actions,
                      samples=len(ordered),
                      updates_per_second=len(ordered)/sum(ordered) if ordered else None,
                      p95_frame_ms=ordered[int(len(ordered)*.95)]*1000 if ordered else None,
                      cpu_one_core_pct=(time.process_time()-self.cpu)/(now-self.wall)*100
                      if self.wall is not None and now > self.wall else None,
                      peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
        self.args.output.with_suffix('.json').write_text(json.dumps(result, indent=2)+'\n')
        print(json.dumps(result), flush=True)
