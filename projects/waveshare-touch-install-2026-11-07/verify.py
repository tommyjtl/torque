"""Ordinary-user live verification; leaves the installed touchscreen running."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
PYTHON=Path('/home/arduino/torque/projects/framework-lab-2026-11-01/venv/bin/python')


def load(name):
    spec=importlib.util.spec_from_file_location('verify_touch_'+name,ROOT/(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def run(seconds):
    if os.geteuid()!=1000:raise PermissionError('Run the verification window as arduino, without sudo')
    service=load('service');m=service.load_manifest();s=service.read_state(m)
    if s is None or not service.owned_client(s) or not service.loaded_matches(m):
        raise RuntimeError('Installed touch ownership is not ready')
    client=service.client_for(s)
    baseline=load('baseline');before=baseline.preflight()
    q=before['torque']
    if not q['ready'] or q['active'] or q['pending'] or q['maintenance'] or q['owner']:
        raise RuntimeError('Torque is busy/unavailable; no window opened')
    os.environ.update(DISPLAY=':0',PYGAME_HIDE_SUPPORT_PROMPT='1',SDL_MOUSE_TOUCH_EVENTS='0',SDL_TOUCH_MOUSE_EVENTS='0')
    import pygame as pg
    import pygame._sdl2.touch as touch
    ui=load('ui_common');inputs=load('input_common');model=ui.Alignment();events=inputs.DesktopEvents(model)
    # The kernel already inverts X/Y. The application consumes display coordinates.
    pg.display.init();pg.font.init()
    try:
        if pg.display.get_desktop_sizes()[0]!=(640,480):raise RuntimeError('Expected the validated 640x480 landscape desktop')
        screen=pg.display.set_mode((0,0),pg.FULLSCREEN);pg.display.set_caption('Installed UNO Q touch check')
        fonts=(pg.font.Font(None,34),pg.font.Font(None,26),pg.font.Font(None,20))
        ids=[touch.get_device(i) for i in range(touch.get_num_devices())]
        # Created after permanent driver startup: exactly one real touchscreen is expected.
        real=[v for v in ids if v>0]
        if len(real)!=1:raise RuntimeError('Expected one real SDL touchscreen; no device was changed')
        readiness=inputs.ensure_sdl_touch_ready(touch,real[0],pg.event.pump,lambda:pg.set_error(''))
        events.expected_touch_id=real[0]
        first=service.stats(client)
        if first['active'] or first['degraded'] or first['wait_release']:raise RuntimeError('Touch must be idle before verification')
        print('READY: installed touch check; five targets, then drag and lift. 0 exits.',flush=True)
        started=time.monotonic();finished=None;clock=pg.time.Clock();reason='time-limit'
        while (elapsed:=time.monotonic()-started)<seconds:
            for e in pg.event.get():
                if e.type==pg.QUIT or (e.type==pg.KEYDOWN and e.key in (pg.K_0,pg.K_KP0,pg.K_ESCAPE)):
                    reason='exit';return {'passed':False,'reason':reason,'touch_left_running':True}
                if e.type==pg.WINDOWFOCUSLOST:raise RuntimeError('Verification window lost focus')
                if e.type in (pg.FINGERDOWN,pg.FINGERUP,pg.FINGERMOTION):
                    kind={pg.FINGERDOWN:'down',pg.FINGERUP:'up',pg.FINGERMOTION:'motion'}[e.type]
                    events.finger(kind,e.touch_id,e.finger_id,e.x,e.y)
            state=model.state(seconds-elapsed);state['desktop_input']=True
            state['persistent_input']=True
            ui.draw(pg,screen,state,fonts);pg.display.flip();clock.tick(30)
            if model.done:
                if finished is None:finished=time.monotonic()
                elif time.monotonic()-finished>=1:reason='targets-and-drag-passed';break
        last=service.stats(client)
        counts=(last['downs']-first['downs']==events.downs==events.ups==last['ups']-first['ups'] and events.downs>=6 and not last['active'])
        healthy=all(last[k]==first[k] for k in ('errors','ack_errors')) and not any(last[k] for k in ('degraded','wait_release','suspended'))
        return {'passed':bool(model.done and counts and healthy),'reason':reason,'mapping':model.report(),
                'sdl':events.report(),'readiness':readiness,'kernel_before':first,'kernel_after':last,
                'counts_match':counts,'healthy':healthy,'touch_left_running':True,'calibration_location':'kernel'}
    finally:pg.quit()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--seconds',type=int,default=60,choices=range(15,91));args=p.parse_args()
    if not args.run:print(json.dumps({'window_opened':False,'requires_installation':True,'touch_modified':False}));return
    if not importlib.util.find_spec('pygame'):
        if not PYTHON.is_file():raise RuntimeError('Existing pygame project interpreter is missing')
        os.execv(PYTHON,[str(PYTHON),'-B','-I',str(Path(__file__).resolve()),*sys.argv[1:]])
    result=run(args.seconds)
    out=Path('/home/arduino/torque/projects/waveshare-touch-install-2026-11-07/evidence/installed-ui-result.json')
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2)+'\n')
    print('RESULT: '+json.dumps({k:result.get(k) for k in ('passed','counts_match','healthy','reason','touch_left_running')}),flush=True)
    if not result.get('passed'):raise SystemExit(1)


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        print('Verification: '+str(error),file=sys.stderr);raise SystemExit(1)
