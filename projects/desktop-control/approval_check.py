"""Controlled native approval/click fixture; no model, audio or MCU actions."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import uuid
from backend import ROOT,environment

def gui():
    sys.path.append('/usr/lib/python3/dist-packages')
    for key in ('DISPLAY','XAUTHORITY'):os.environ[key]=environment()[key]
    import gi
    gi.require_version('Gtk','3.0');gi.require_version('GdkX11','3.0')
    from gi.repository import Gtk,Gdk,GdkX11,GLib
    return Gtk,Gdk,GdkX11,GLib

def fixture(identity):
    Gtk,Gdk,GdkX11,GLib=gui();clicked=False
    window=Gtk.Window(title='Torque owned approval fixture');window.set_default_size(400,260);window.move(80,40)
    area=Gtk.DrawingArea();area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK);window.add(area)
    path=ROOT/'runtime'/('approval-fixture-'+identity+'.json');path.parent.mkdir(exist_ok=True,mode=0o700)
    def status():
        path.write_text(json.dumps({'pid':os.getpid(),'window_id':window.get_window().get_xid(),'clicked':clicked}));path.chmod(0o600)
    def draw(_area,cr):
        cr.set_source_rgb(1,1,1);cr.paint();cr.set_source_rgb(0,.8,0) if clicked else cr.set_source_rgb(0,0,0)
        cr.rectangle(20,20,40,40);cr.fill();return False
    def press(_area,event):
        nonlocal clicked
        clicked=True;status();area.queue_draw();return True
    area.connect('draw',draw);area.connect('button-press-event',press)
    window.show_all();status();signal.signal(signal.SIGTERM,lambda *_:GLib.idle_add(Gtk.main_quit))
    try:Gtk.main()
    finally:window.destroy()

def run(allow=True,cancel_pending=False):
    Gtk,Gdk,GdkX11,GLib=gui()
    sys.path.insert(0,str(ROOT/'native-voice'))
    import main
    from approval_state import ApprovalState
    from desktop_tools import DesktopTools
    from torque.protocol import Connection
    from x11_executor import X11
    with Connection() as conn:state=conn.request('status')
    if state['active'] or state['pending'] or state.get('desktop',{}).get('active_tasks'):raise RuntimeError('Torque is busy; approval fixture not started')
    identity=uuid.uuid4().hex;shared=ApprovalState();main.ApprovalState=lambda:shared
    child=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--fixture',identity],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    status_path=ROOT/'runtime'/('approval-fixture-'+identity+'.json');stopped=threading.Event();approved=False;cancelled=False;captured=threading.Event();result={}
    holder={};worker_done=threading.Event();ui_running=threading.Event()
    def screenshot():
        status=json.loads((ROOT/'native-voice/runtime/status.json').read_text())
        if status['pid']==os.getpid() and status['demo']:
            window=GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(),status['window_id'])
            image=Gdk.pixbuf_get_from_window(window,0,0,status['width'],status['height'])
            name='approval-cancel-card.png' if cancel_pending else 'approval-card.png' if allow else 'approval-denial-card.png'
            image.savev(str(ROOT/'evidence'/name),'png',[],[])
        captured.set();return False
    def bridge():
        nonlocal approved,cancelled
        while not stopped.is_set():
            try:
                with Connection() as conn:
                    for answer in shared.drain():conn.request('approve',**answer)
                    state=conn.request('status')
                pending=next((p for p in state.get('pending',[]) if p['session_id']==identity),None)
                if pending:pending={**pending,'app_name':'Owned test fixture'}
                shared.update(pending)
                if pending and not approved:
                    status=json.loads((ROOT/'native-voice/runtime/status.json').read_text());rect=status.get('approval_controls',{}).get('allow' if allow else 'deny')
                    if rect and status['pid']==os.getpid() and status['demo']:
                        GLib.idle_add(screenshot);captured.wait(2)
                        if cancel_pending:
                            cancelled=bool(holder['runtime'].authority.cancel().get('cancelled'));approved=True;continue
                        # Diagnostic input to this process's own demo control;
                        # production executor focus/freshness checks stay intact.
                        x=status['x']+rect[0]+rect[2]//2;y=status['y']+rect[1]+rect[3]//2
                        with X11() as driver:
                            driver.motion(x,y);driver.t.XTestFakeButtonEvent(driver.display,1,True,0);driver.x.XFlush(driver.display)
                            time.sleep(.08);driver.t.XTestFakeButtonEvent(driver.display,1,False,0);driver.x.XFlush(driver.display)
                        approved=True
            except (RuntimeError,OSError,ValueError):pass
            time.sleep(.05)
    def worker():
        nonlocal result
        try:
            deadline=time.monotonic()+10
            while not status_path.exists():
                if time.monotonic()>deadline:raise RuntimeError('Owned fixture failed to appear')
                time.sleep(.05)
            status=json.loads(status_path.read_text())
            if status['pid']!=child.pid:raise RuntimeError('Fixture process identity mismatch')
            with DesktopTools(identity,1,'Click this owned test window once') as runtime:
                holder['runtime']=runtime
                runtime.call('window_observe',{'window_id':status['window_id']})
                denied=False;answer={}
                try:answer=runtime.call('click',{'point':[.75,.25]})
                except RuntimeError as error:
                    if allow or str(error)!='Desktop task was not approved':raise
                    denied=True
                deadline=time.monotonic()+2
                while allow and not json.loads(status_path.read_text())['clicked'] and time.monotonic()<deadline:time.sleep(.02)
                clicked=json.loads(status_path.read_text())['clicked']
            result={'passed':bool(approved and captured.is_set() and (clicked if allow else denied and not clicked) and (cancelled if cancel_pending else True)),
                'simulated_human_tapped_native_allow':approved and allow and not cancel_pending,'simulated_human_tapped_native_deny':approved and not allow and not cancel_pending,
                'scoped_pending_cancellation_confirmed':cancelled,
                'authorized_click_received_by_fixture':clicked,'result_has_operation_receipt':bool(answer.get('receipt')),
                'denied_before_dispatch':denied,
                'model_calls':0,'microphone_opened':False,'synthetic_only':True}
        except Exception as error:result={'passed':False,'error_type':type(error).__name__,'reason':str(error)[:160]}
        finally:
            stopped.set();worker_done.set()
            def close_ui():
                if ui_running.is_set():os.kill(os.getpid(),signal.SIGTERM)
                return False
            GLib.idle_add(close_ui)
    args=argparse.Namespace(demo=True,live=False,check=False,seconds=30,audio_output='auto',model='gpt-live-1',volume=.35,
        key_file=Path.home()/'.config/torque/openai-live.env.local',python=None,permissions=None,display=':0',xauthority=Path.home()/'.Xauthority',
        manual_start=True,demo_autostart=False,demo_screenshot=None)
    def start():
        threading.Thread(target=bridge,daemon=True).start();threading.Thread(target=worker,daemon=True).start();return False
    GLib.timeout_add(700,start)
    ui_running.set()
    try:main.run(args)
    finally:
        ui_running.clear();stopped.set()
        if not worker_done.is_set() and holder.get('runtime'):
            holder['runtime'].cancel();worker_done.wait(4)
        child.terminate()
        try:child.wait(timeout=3)
        except subprocess.TimeoutExpired:raise RuntimeError('Owned fixture did not close normally')
    result['owned_fixture_closed']=True
    with Connection() as conn:after=conn.request('status')
    result['pending_approvals_after']=len(after.get('pending',[]));result['desktop_leases_after']=after.get('desktop',{}).get('active_tasks')
    name='approval-cancel-check.summary.json' if cancel_pending else 'approval-check.summary.json' if allow else 'approval-denial-check.summary.json'
    (ROOT/'evidence'/name).write_text(json.dumps(result,indent=2)+'\n');return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');parser.add_argument('--fixture');parser.add_argument('--deny',action='store_true');parser.add_argument('--cancel-pending',action='store_true');args=parser.parse_args()
    if args.fixture:fixture(args.fixture)
    elif args.execute:
        result=run(not (args.deny or args.cancel_pending),args.cancel_pending);print(json.dumps(result));raise SystemExit(0 if result['passed'] else 1)
    else:parser.error('--execute opens only the owned synthetic approval fixture')
