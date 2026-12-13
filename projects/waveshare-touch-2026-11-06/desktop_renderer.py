"""Fullscreen ordinary-user SDL input test. No raw coordinates arrive over IPC."""
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location('desktop_' + name, ROOT/(name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def emit(kind, **values):
    print(json.dumps(dict(kind=kind, **values), separators=(',', ':')), flush=True)


def run():
    if os.geteuid() != 1000:
        raise PermissionError('Desktop renderer must run as arduino, UID 1000')
    os.environ.update(PYGAME_HIDE_SUPPORT_PROMPT='1', SDL_MOUSE_TOUCH_EVENTS='0', SDL_TOUCH_MOUSE_EVENTS='0')
    import pygame as pg
    import pygame._sdl2.touch as sdl_touch
    visual, desktop = load('visual'), load('desktop_input')
    model = visual.Alignment()
    events = desktop.DesktopEvents(model)
    config = None
    armed = stopped = restored = False
    remaining = 60
    buffer = b''
    started = last_update = time.monotonic()
    pg.display.init()
    pg.font.init()
    try:
        if pg.display.get_desktop_sizes()[0] != (640, 480):
            raise RuntimeError('Expected existing 640x480 desktop; display settings were not changed')
        screen = pg.display.set_mode((0, 0), pg.FULLSCREEN)
        if screen.get_size() != (640, 480):
            raise RuntimeError('Unexpected desktop fullscreen size')
        pg.display.set_caption('Torque desktop touch check')
        pg.mouse.set_visible(False)
        fonts = (pg.font.Font(None,34), pg.font.Font(None,26), pg.font.Font(None,20))
        state = model.state(remaining)
        state['desktop_input'] = True
        state['waiting'] = True
        state['message'] = 'Waiting for temporary desktop input setup.'
        visual.draw(pg, screen, state, fonts)
        pg.display.flip()
        print(json.dumps({'ready': True, 'uid': os.geteuid(), 'size': screen.get_size(),
                          'video_driver': pg.display.get_driver(), 'input_mode': 'desktop-sdl-finger'}), flush=True)
        os.set_blocking(sys.stdin.fileno(), False)
        clock = pg.time.Clock()

        def stop(reason):
            nonlocal armed, stopped
            if stopped:
                return
            # Disable just this ephemeral device before yielding focus or closing.
            if config is not None:
                config.disable()
            armed = False
            stopped = True
            emit('result', reason=reason, visual=model.report(), desktop_events=events.report())

        while time.monotonic() - started < 80:
            for e in pg.event.get():
                if e.type == pg.QUIT or (e.type == pg.KEYDOWN and e.key in (pg.K_0, pg.K_KP0, pg.K_ESCAPE)):
                    stop('exit-key-or-close')
                elif armed and e.type == pg.WINDOWFOCUSLOST:
                    stop('window-lost-focus')
                elif armed and e.type in (pg.FINGERDOWN, pg.FINGERUP, pg.FINGERMOTION):
                    kind = {pg.FINGERDOWN:'down', pg.FINGERUP:'up', pg.FINGERMOTION:'motion'}[e.type]
                    previous = (model.phase, len(model.misses))
                    events.finger(kind, e.touch_id, e.finger_id, e.x, e.y)
                    if previous != (model.phase, len(model.misses)):
                        emit('progress', phase=model.phase)
                    if model.done:
                        stop('desktop-targets-and-drag-passed')
                # MOUSE* and raw-helper messages deliberately cannot score targets.
            if select.select([sys.stdin], [], [], 0)[0]:
                raw = os.read(sys.stdin.fileno(), 16384)
                if not raw:
                    return
                buffer += raw
                if len(buffer) > 16384:
                    raise RuntimeError('Desktop command pipe exceeded bound')
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n',1)
                    command = json.loads(line)
                    action = command['desktop_action']
                    last_update = time.monotonic()
                    try:
                        if action == 'configure' and config is None and not stopped:
                            if not pg.key.get_focused():
                                raise RuntimeError('Fullscreen test does not have keyboard focus')
                            config = desktop.XInput(command['node'])
                            configuration = config.configure()
                            emit('configured', configuration=configuration)
                        elif action == 'arm' and config is not None and not armed and not stopped:
                            if not pg.key.get_focused():
                                raise RuntimeError('Fullscreen test lost focus before activation')
                            pg.event.clear([pg.FINGERDOWN,pg.FINGERUP,pg.FINGERMOTION])
                            config.arm()
                            readiness = desktop.ensure_sdl_touch_ready(sdl_touch,config.device,pg.event.pump,lambda:pg.set_error(''))
                            events.expected_touch_id = int(config.device)
                            armed = True
                            emit('armed', enabled=True, sdl_touch_ready=readiness)
                        elif action == 'heartbeat':
                            remaining = command['remaining']
                        elif action == 'disarm':
                            armed = False
                            stopped = True
                            restoration = config.restore_disabled() if config is not None else {'restored':False}
                            restored = bool(restoration['restored'])
                            emit('disarmed', restoration=restoration)
                        else:
                            raise RuntimeError('Unexpected desktop command or state')
                    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                        armed = False
                        stopped = True
                        disable_error = None
                        if config is not None:
                            try:
                                config.disable()
                            except (OSError, RuntimeError, subprocess.SubprocessError) as failure:
                                disable_error = str(failure)[:500]
                        error_type = type(error).__module__ + '.' + type(error).__name__
                        emit('error', operation=action, error=(str(error) or error_type + ' (no message)')[:1000],
                             error_type=error_type, sdl_error=pg.get_error()[:500],
                             xinput_before=getattr(config,'before',None), disable_error=disable_error)
            if time.monotonic() - last_update > 10:
                stop('helper-heartbeat-timeout')
            state = model.state(remaining)
            state['desktop_input'] = True
            state['waiting'] = not armed and not stopped
            if not armed and not model.done:
                state['message'] = 'Closing test.' if stopped else 'Wait for SSH READY before touching.'
            visual.draw(pg, screen, state, fonts)
            pg.display.flip()
            clock.tick(30)
    finally:
        if config is not None and not restored:
            try:
                config.restore_disabled()
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                print('Desktop input cleanup: ' + str(error)[:500], file=sys.stderr, flush=True)
        pg.quit()
