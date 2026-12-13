"""Pure alignment model and an unprivileged, pipe-fed pygame display."""
import argparse
import json
import math
import os
import select
import statistics
import sys
import time

SIZE = (640, 480)
TARGETS = ((96, 120), (544, 120), (544, 360), (96, 360), (320, 240))
LABELS = ('top-left', 'top-right', 'bottom-right', 'bottom-left', 'center')
START, END = (128, 240), (512, 240)
RADIUS = 28


def mapped(x, y):
    if not 0 <= x <= 479 or not 0 <= y <= 639:
        raise ValueError('Native touch point outside reviewed range')
    return ((1 - x / 479) * 639, (1 - y / 639) * 479)


def distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


class Alignment:
    def __init__(self):
        self.taps = []
        self.misses = []
        self.gesture = []
        self.active_id = None
        self.invalid = False
        self.active = False
        self.marker = None
        self.drag = None
        self.done = False
        self.message = 'Tap the target with one finger, then lift.'

    @property
    def phase(self):
        return LABELS[len(self.taps)] if len(self.taps) < 5 else 'drag-and-lift'

    def feed(self, points, active):
        self.feed_display([dict(p, x=mapped(p['x'], p['y'])[0], y=mapped(p['x'], p['y'])[1])
                           for p in points], active)

    def feed_display(self, points, active):
        """Display-pixel input has already been transformed; do not map it twice."""
        if self.done:
            return
        if active:
            self.active = True
            if active != 1 or len(points) != 1:
                self.invalid = True
                self.message = 'One finger only. Lift and try again.'
                return
            p = points[0]
            point = (p['x'], p['y'])
            if not (0 <= point[0] <= 639 and 0 <= point[1] <= 479):
                raise ValueError('Display touch point outside the reviewed surface')
            self.marker = point
            if self.active_id is None:
                self.active_id = p['id']
            if p['id'] != self.active_id:
                self.invalid = True
            if len(self.gesture) < 512:
                self.gesture.append(point)
            else:
                self.invalid = True
            return
        if not self.active:
            return
        self.active = False
        path = self.gesture
        self.gesture = []
        valid = bool(path) and not self.invalid
        self.invalid = False
        self.active_id = None
        if len(self.taps) < 5:
            target = TARGETS[len(self.taps)]
            median = tuple(statistics.median(p[i] for p in path) for i in (0, 1)) if path else None
            error = distance(median, target) if median else None
            # Do not let a touch starting elsewhere become a passing tap by dragging.
            valid &= bool(path) and distance(path[0], target) <= RADIUS
            valid &= error is not None and error <= RADIUS
            valid &= bool(path) and max(distance(p, path[0]) for p in path) <= 35
            record = {'target': self.phase, 'target_xy': target, 'median_xy': median,
                      'error_pixels': error, 'samples': len(path)}
            if valid:
                self.taps.append(record)
                self.message = 'Good. Tap the next target.' if len(self.taps) < 5 else 'Press START, drag along the line, then lift at END.'
            else:
                if len(self.misses) < 20:
                    self.misses.append(record)
                self.message = 'Miss. Lift and tap the same target again.'
        else:
            bins = {min(8, max(0, int((p[0] - START[0]) / (END[0] - START[0]) * 8))) for p in path}
            max_step = max((distance(a, b) for a, b in zip(path, path[1:])), default=0)
            valid &= len(path) >= 8 and len(bins) >= 7
            valid &= bool(path) and distance(path[0], START) <= RADIUS and distance(path[-1], END) <= RADIUS
            valid &= bool(path) and max(abs(p[1] - START[1]) for p in path) <= 50 and max_step <= 128
            record = {'samples': len(path), 'path_bins': len(bins), 'max_step_pixels': max_step,
                      'start_error_pixels': distance(path[0], START) if path else None,
                      'end_error_pixels': distance(path[-1], END) if path else None,
                      'released': True, 'passed': bool(valid)}
            self.drag = record
            self.done = bool(valid)
            self.message = 'Alignment check passed. Closing and removing trial driver.' if self.done else 'Try again: start inside START, drag slowly to END, then lift.'

    def state(self, remaining=60):
        drag = len(self.taps) == 5
        return {'phase': self.phase, 'tap_count': len(self.taps), 'done': self.done,
                'message': self.message, 'target': START if drag else TARGETS[len(self.taps)],
                'drag': drag, 'marker': self.marker if self.active else None,
                'trace': self.gesture[-64:] if drag else [], 'remaining': max(0, int(remaining))}

    def report(self):
        return {'mapping_passed': self.done, 'tap_results': self.taps, 'missed_taps': self.misses,
                'drag_result': self.drag, 'active_at_end': self.active,
                'normalized_matrix': [-1, 0, 1, 0, -1, 1, 0, 0, 1],
                'tap_tolerance_pixels': RADIUS, 'desktop_calibration_changed': False}


def draw(pg, surface, state, fonts):
    title, body, small = fonts
    bg, grid, ink, muted, accent, cyan = '#131722', '#202635', '#f1f3fa', '#a4aec2', '#b59cff', '#65e5cc'
    surface.fill(bg)
    for x in range(0, 640, 40):
        pg.draw.line(surface, grid, (x, 96), (x, 410))
    for y in range(120, 411, 40):
        pg.draw.line(surface, grid, (0, y), (639, y))
    heading = 'Alignment passed' if state['done'] else ('Drag check' if state['drag'] else f"Touch check {state['tap_count'] + 1}/5")
    if state.get('desktop_input'):
        heading = 'Desktop touch passed' if state['done'] else ('Desktop drag check' if state['drag'] else f"Desktop touch {state['tap_count'] + 1}/5")
        if state.get('waiting'):
            heading = 'Preparing desktop touch'
    surface.blit(title.render(heading, True, ink), (24, 20))
    surface.blit(small.render('0 / ESC EXIT', True, muted), (514, 30))
    subtitle = 'Press START, drag to END, then lift.' if state['drag'] else 'Tap the glowing target, then lift.'
    if state['done']:
        subtitle = 'Done. Keep fingers lifted while the test closes.'
    elif state.get('waiting'):
        subtitle = 'Wait for SSH READY. Keep fingers lifted.'
    surface.blit(body.render(subtitle, True, ink), (24, 62))
    if state['drag']:
        pg.draw.line(surface, '#3f4961', START, END, 10)
        for point, label in ((START, 'START'), (END, 'END')):
            pg.draw.circle(surface, accent, point, RADIUS, 3)
            text = small.render(label, True, ink)
            surface.blit(text, text.get_rect(center=(point[0], point[1] - 46)))
        if len(state['trace']) > 1:
            pg.draw.lines(surface, cyan, False, state['trace'], 3)
    elif not state['done'] and not state.get('waiting'):
        point = state['target']
        pg.draw.circle(surface, accent, point, RADIUS + 6, 1)
        pg.draw.circle(surface, accent, point, RADIUS, 3)
        pg.draw.line(surface, ink, (point[0]-8, point[1]), (point[0]+8, point[1]), 2)
        pg.draw.line(surface, ink, (point[0], point[1]-8), (point[0], point[1]+8), 2)
    if state['marker']:
        point = tuple(round(v) for v in state['marker'])
        pg.draw.circle(surface, cyan, point, 9, 3)
        pg.draw.circle(surface, ink, point, 2)
    if state['done']:
        text = title.render('5 targets + drag + release', True, cyan)
        surface.blit(text, text.get_rect(center=(320, 240)))
    # Keep each line short enough for the fixed 640-pixel diagnostic surface.
    footer = 'Temporary test. No desktop calibration saved.'
    if state.get('desktop_input'):
        footer = 'Temporary desktop mapping. Restored on exit.'
    surface.blit(small.render(footer, True, muted), (24, 420))
    surface.blit(small.render('Closing test...' if state['done'] else f"{state['remaining']}s remaining", True, muted), (24, 449))
    message = state['message']
    if len(message) > 67:
        message = message[:64] + '...'
    surface.blit(small.render(message, True, accent), (24, 394))


def run_renderer():
    if os.geteuid() == 0:
        raise PermissionError('The visual window must run as the ordinary arduino user')
    os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
    import pygame as pg
    pg.display.init()
    pg.font.init()
    try:
        if pg.display.get_desktop_sizes()[0] != SIZE:
            raise RuntimeError('Expected the reviewed 640x480 desktop; no rotation/resolution changes made')
        surface = pg.display.set_mode((0, 0), pg.FULLSCREEN)
        if surface.get_size() != SIZE:
            raise RuntimeError('Unexpected fullscreen surface size')
        pg.display.set_caption('Torque touch alignment')
        pg.mouse.set_visible(False)
        fonts = (pg.font.Font(None, 34), pg.font.Font(None, 26), pg.font.Font(None, 20))
        state = Alignment().state()
        draw(pg, surface, state, fonts)
        pg.display.flip()
        print(json.dumps({'ready': True, 'uid': os.geteuid(), 'size': surface.get_size(),
                          'video_driver': pg.display.get_driver()}), flush=True)
        os.set_blocking(sys.stdin.fileno(), False)
        started = time.monotonic()
        last_update = started
        buffer = b''
        clock = pg.time.Clock()
        while time.monotonic() - started < 75:
            for e in pg.event.get():
                if e.type == pg.QUIT or (e.type == pg.KEYDOWN and e.key in (pg.K_0, pg.K_KP0, pg.K_ESCAPE)):
                    print('STOP', flush=True)
                    return
            if select.select([sys.stdin], [], [], 0)[0]:
                raw = os.read(sys.stdin.fileno(), 16384)
                if not raw:
                    return
                buffer += raw
                if len(buffer) > 32768:
                    raise RuntimeError('Display pipe exceeded bound')
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    state = json.loads(line)
                    last_update = time.monotonic()
            if time.monotonic() - last_update > 3:
                raise RuntimeError('Touch helper stopped updating the display')
            draw(pg, surface, state, fonts)
            pg.display.flip()
            clock.tick(30)
    finally:
        pg.quit()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--render-stdio', action='store_true')
    mode.add_argument('--desktop-stdio', action='store_true')
    mode.add_argument('--preview', help='Save an offscreen PNG; opens no display or input')
    args = p.parse_args()
    if args.render_stdio:
        run_renderer()
    elif args.desktop_stdio:
        import importlib.util
        from pathlib import Path
        spec = importlib.util.spec_from_file_location('touch_desktop_renderer', Path(__file__).with_name('desktop_renderer.py'))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.run()
    elif args.preview:
        os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
        import pygame as pg
        pg.font.init()
        surface = pg.Surface(SIZE)
        draw(pg, surface, Alignment().state(), (pg.font.Font(None,34), pg.font.Font(None,26), pg.font.Font(None,20)))
        pg.image.save(surface, args.preview)
        pg.quit()
    else:
        print(json.dumps({'size': SIZE, 'targets': TARGETS, 'exit_keys': ['0','KP0','Escape'],
                          'mapping': [-1,0,1,0,-1,1,0,0,1], 'opens_input': False}))


if __name__ == '__main__':
    main()
