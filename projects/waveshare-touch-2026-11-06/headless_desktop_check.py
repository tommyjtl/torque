"""Synthetic SDL/IPC smoke check; never opens real X11, evdev or XInput."""
import importlib.util
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent


def child(exit_only, error_only=False):
    os.environ.update(SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',PYGAME_HIDE_SUPPORT_PROMPT='1')
    import pygame as pg
    spec=importlib.util.spec_from_file_location('desktop_smoke_renderer',ROOT/'desktop_renderer.py')
    renderer=importlib.util.module_from_spec(spec);spec.loader.exec_module(renderer)
    original_load=renderer.load
    real_mode=pg.display.set_mode
    pg.display.set_mode=lambda size,flags:real_mode((640,480),0)
    pg.display.get_desktop_sizes=lambda:[(640,480)]
    pg.key.get_focused=lambda:True
    def load(name):
        module=original_load(name)
        if name=='visual':
            real_draw=module.draw
            def draw(pg,surface,state,fonts):
                real_draw(pg,surface,state,fonts)
                if state['done']:
                    pg.image.save(surface,ROOT/'evidence/desktop-headless-passed.png')
            module.draw=draw
        if name=='desktop_input':
            class FakeTouchAPI:
                ids=[]
                def get_num_devices(self):return len(self.ids)
                def get_device(self,index):return self.ids[index]
                def get_num_fingers(self,ident):
                    if ident not in self.ids:
                        self.ids.append(ident)
                        raise RuntimeError('Synthetic unknown touch ID refreshed')
                    raise RuntimeError('')  # Match pygame-ce 2.5.8's zero-count behavior.
                def get_finger(self,ident,index):return None
            fake_api=FakeTouchAPI()
            real_ready=module.ensure_sdl_touch_ready
            module.ensure_sdl_touch_ready=lambda api,ident,pump,clear_error:real_ready(fake_api,ident,pump,clear_error)
            class FakeInput:
                def __init__(self,node):
                    self.device='7'
                    self.before={'node':node,'device_id':self.device,'enabled':1,'simulated':True}
                def configure(self):
                    if error_only:raise RuntimeError('Synthetic setup refusal')
                    return {'simulated':True,'before':self.before}
                def disable(self):pass
                def restore_disabled(self):return {'restored':True,'simulated':True}
                def arm(self):
                    if exit_only:
                        pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_0))
                        return
                    def emit(typ,ident,x,y):
                        pg.event.post(pg.event.Event(typ,touch_id=7,finger_id=ident,x=x/639,y=y/479,dx=0,dy=0,pressure=1))
                    for i,(x,y) in enumerate(((96,120),(544,120),(544,360),(96,360),(320,240))):
                        emit(pg.FINGERDOWN,i,x,y);emit(pg.FINGERUP,i,x,y)
                    for i in range(17):emit(pg.FINGERDOWN if i==0 else pg.FINGERMOTION,99,128+i*24,240)
                    emit(pg.FINGERUP,99,512,240)
            module.XInput=FakeInput
        return module
    renderer.load=load
    renderer.run()


def check(exit_only, error_only=False):
    env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','SDL_VIDEODRIVER':'dummy',
         'SDL_AUDIODRIVER':'dummy','PYGAME_HIDE_SUPPORT_PROMPT':'1'}
    p=subprocess.Popen([sys.executable,'-B','-I',str(Path(__file__).resolve()),
                        '--child-error' if error_only else '--child-exit' if exit_only else '--child'],
                       stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0,env=env)
    records=queue.Queue()
    def read():
        for line in p.stdout:
            records.put(json.loads(line))
        records.put(None)
    threading.Thread(target=read,daemon=True).start()
    def receive(kind=None):
        while True:
            value=records.get(timeout=4)
            if value is None:raise RuntimeError('Synthetic renderer disconnected')
            if kind is None or value.get('kind')==kind:return value
    def send(**value):p.stdin.write((json.dumps(value)+'\n').encode())
    try:
        ready=receive()
        assert ready['uid']==1000 and ready['video_driver']=='dummy'
        send(desktop_action='configure',node='/dev/input/event7')
        if error_only:
            result=receive('error')
            assert result['operation']=='configure' and result['error']=='Synthetic setup refusal'
            assert result['xinput_before']['simulated']
        else:
            assert receive('configured')['configuration']['simulated']
            send(desktop_action='arm');receive('armed')
            result=receive('result')
            assert result['visual']['mapping_passed'] is (not exit_only)
            assert result['desktop_events']['finger_downs']==(0 if exit_only else 6)
            assert result['desktop_events']['active_fingers']==0
        time.sleep(.15)
        send(desktop_action='disarm')
        assert receive('disarmed')['restoration']['restored']
        p.stdin.close();p.wait(timeout=3)
        assert p.returncode==0
        return {'case':'setup-error-cleanup' if error_only else 'zero-exit' if exit_only else 'targets-and-drag',
                'passed':True,'result':result}
    finally:
        if p.poll() is None:p.kill();p.wait(timeout=2)
        p.stdout.close()


if __name__=='__main__':
    if any(arg in sys.argv for arg in ('--child','--child-exit','--child-error')):
        child('--child-exit' in sys.argv,'--child-error' in sys.argv)
    else:
        assert os.geteuid()==1000,'Run only as the normal arduino account'
        report={'synthetic_input':True,'real_display_opened':False,'real_xinput_used':False,
                'physical_touch_tested':False,'cases':[check(False),check(True),check(False,True)]}
        (ROOT/'evidence/desktop-headless-check.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({'headless_cases_passed':3,'physical_touch_tested':False}))
