"""Non-activating UNO Q voice card, reusing the installed native voice clients."""
import argparse
from functools import lru_cache
import ctypes
import ctypes.util
import fcntl
import importlib.util
import json
import math
import os
from pathlib import Path
import signal
import stat
import sys
import time
from overlay_state import view,geometry,contains,OutputClient,select_output,start_on_open,text_layout
from mini_orb import MiniOrb
from voice_exit import VoiceExit
from conversation_context import ConversationContext
from approval_state import ApprovalState

if os.environ.get('TORQUE_LIVE_SDK_ROOT'):sys.path.insert(0,os.environ['TORQUE_LIVE_SDK_ROOT'])

ROOT=Path(__file__).resolve().parent
VOICE=ROOT.parent.parent/'live-voice-orb-2026-11-06'


def arguments():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--live',action='store_true');mode.add_argument('--demo',action='store_true');mode.add_argument('--check',action='store_true')
    parser.add_argument('--seconds',type=int,default=300,choices=range(10,301))
    parser.add_argument('--audio-output',choices=('auto','headset','line-out','bluetooth'),default='line-out')
    parser.add_argument('--model',choices=('gpt-live-1','gpt-realtime-2.1-mini'),default='gpt-live-1')
    parser.add_argument('--volume',type=float,default=1.0)
    parser.add_argument('--permissions',choices=('auto','ask','full'),default='full',help='Desktop task policy; default: full (always allow); ask and auto are explicit overrides')
    parser.add_argument('--desktop-backend',choices=('legacy','hybrid'),default='hybrid',help='Desktop backend; default: hybrid accessibility with scoped X11 drawing/capture; legacy is available for rollback')
    parser.add_argument('--key-file',type=Path,default=Path.home()/'.config/torque/openai-live.env.local')
    parser.add_argument('--display',default=':0');parser.add_argument('--xauthority',type=Path,default=Path.home()/'.Xauthority')
    parser.add_argument('--python',type=Path);parser.add_argument('--demo-autostart',action='store_true')
    parser.add_argument('--manual-start',action='store_true',help='Wait for a tap instead of connecting when opened')
    parser.add_argument('--demo-screenshot',type=Path)
    args=parser.parse_args()
    if not math.isfinite(args.volume) or not 0<=args.volume<=1:parser.error('Volume must be 0..1')
    if not args.demo and (args.demo_autostart or args.demo_screenshot):parser.error('Synthetic start/capture requires --demo')
    if args.python and args.python.absolute()!=Path(sys.executable).absolute():
        if not args.python.is_file():parser.error('Existing voice interpreter is unavailable')
        spec=importlib.util.find_spec('torque');env=os.environ.copy()
        if spec and spec.origin:env['TORQUE_LIVE_SDK_ROOT']=str(Path(spec.origin).resolve().parent.parent)
        os.execve(str(args.python),[str(args.python),*sys.argv],env)
    os.environ['DISPLAY']=args.display;os.environ['XAUTHORITY']=str(args.xauthority)
    return args


def gtk():
    # The existing voice venv and system GI use the same Python 3.13 ABI on the
    # validation board. Add the installed distribution path, without installing.
    if importlib.util.find_spec('gi') is None and sys.platform=='linux':sys.path.append('/usr/lib/python3/dist-packages')
    import gi
    for name,version in (('Gtk','3.0'),('Gdk','3.0'),('GdkX11','3.0'),('Pango','1.0'),('PangoCairo','1.0')):gi.require_version(name,version)
    from gi.repository import Gtk,Gdk,GdkX11,GLib,Pango,PangoCairo
    import cairo
    if not Gtk.init_check()[0]:raise RuntimeError('The authorized graphical display is unavailable')
    return Gtk,Gdk,GdkX11,GLib,Pango,PangoCairo,cairo


def private_font():
    font=VOICE/'assets/fonts/StackSansText-Regular.ttf'
    if not font.is_file():raise RuntimeError('The existing Stack Sans Text font is unavailable')
    library=ctypes.CDLL(ctypes.util.find_library('fontconfig'))
    library.FcConfigAppFontAddFile.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
    library.FcConfigAppFontAddFile.restype=ctypes.c_int
    if not library.FcConfigAppFontAddFile(None,os.fsencode(font)):raise RuntimeError('Could not load the process-local font')


def claim():
    folder=ROOT/'runtime';folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(folder/'overlay.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    info=os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        os.close(fd);raise RuntimeError('Unsafe overlay lease')
    try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:os.close(fd);raise RuntimeError('The voice overlay is already open') from None
    for path in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            if os.fsencode(VOICE/'main.py') in path.read_bytes().split(b'\0'):
                os.close(fd);raise RuntimeError('Close the existing full-screen voice app before opening the overlay')
        except OSError:pass
    return fd


def run(args):
    sys.path.insert(0,str(VOICE))
    from controls import VoiceControls,OrbGesture
    Gtk,Gdk,GdkX11,GLib,Pango,PangoCairo,cairo=gtk();private_font()
    def selected_output():
        from echo_audio import check_echo
        if args.live and args.model=='gpt-live-1':
            from torque.protocol import Connection
            with Connection() as connection:capability=connection.request('desktop',action='capabilities')
            if capability.get('schema_version')!=1:raise RuntimeError('The Torque desktop runtime is unavailable')
        return select_output(args.audio_output,check_echo)
    if args.check:
        from credentials import load_key,CredentialError
        from echo_audio import check_echo
        try:load_key(args.key_file);credential=True
        except CredentialError:credential=False
        try:
            output=selected_output();audio={**check_echo(output),'selected_output':output}
        except Exception as error:audio={'available':False,'error':str(error)[:240]}
        print(json.dumps({'gtk':True,'composited':Gdk.Screen.get_default().is_composited(),
            'credential_ready':credential,'audio':audio,'microphone_opened':False,'model_session_started':False}))
        return 0 if credential and audio.get('available') else 1
    lease=claim();voice_exit=VoiceExit();conversation=ConversationContext() if args.model=='gpt-live-1' else None
    approvals=ApprovalState();service=None
    if args.live:
        from model_client import ModelClient
        from live_client import LiveClient
        from realtime_client import RealtimeClient
        from desktop_info import desktop_connector
        if conversation:
            sys.path.insert(0,str(ROOT.parent))
            from desktop_service import DesktopService
            service=DesktopService(conversation,voice_exit,approvals,permissions=args.permissions,backend_mode=args.desktop_backend)
        connector=lambda *values,**options:desktop_connector(*values,exit_control=voice_exit,conversation=conversation,service=service,**options)
        engines={'1':lambda *values,**options:LiveClient(*values,connector=connector,**options),'2':RealtimeClient}
        initial='line-out' if args.audio_output=='auto' else args.audio_output
        factory=lambda output:ModelClient(args.key_file,args.seconds,args.volume,audio_output=output,model=args.model,automatic=True,factories=engines)
        client=OutputClient(factory,selected_output,initial=initial,conversation=conversation)
    else:
        from demo_client import DemoClient
        output='line-out' if args.audio_output=='auto' else args.audio_output
        client=OutputClient(lambda output:DemoClient(args.key_file,args.seconds,args.volume,audio_output=output,model=args.model,automatic=True),lambda:output,initial=output)
        conversation=None
    controls=VoiceControls(client,automatic=True);gesture=OrbGesture(controls)
    from geometry import Orb
    GLib.set_prgname('torque-voice-overlay')

    class Overlay(Gtk.Window):
        def __init__(self):
            super().__init__(title='Torque Voice')
            self.set_wmclass('torque-voice-overlay','TorqueVoiceOverlay')
            self.set_decorated(False);self.set_resizable(False);self.set_keep_above(True)
            self.set_accept_focus(False);self.set_focus_on_map(False)
            self.set_skip_taskbar_hint(True);self.set_skip_pager_hint(True)
            self.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION);self.set_app_paintable(True)
            rgba=self.get_screen().get_rgba_visual()
            if rgba:self.set_visual(rgba)
            self.area=Gtk.DrawingArea();self.add(self.area)
            self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.BUTTON_RELEASE_MASK|
                Gdk.EventMask.POINTER_MOTION_MASK|Gdk.EventMask.LEAVE_NOTIFY_MASK|Gdk.EventMask.SCROLL_MASK|Gdk.EventMask.SMOOTH_SCROLL_MASK)
            self.area.connect('draw',self.draw);self.area.connect('button-press-event',self.press)
            self.area.connect('button-release-event',self.release);self.area.connect('motion-notify-event',self.motion)
            self.area.connect('leave-notify-event',lambda *_:gesture.move(False));self.area.connect('scroll-event',self.scroll)
            self.connect('delete-event',lambda *_:self.close_request() or True)
            self.connect('realize',self.realized);self.connect('size-allocate',lambda *_:self.input_shape())
            self.began=time.monotonic();self.closing=None;self.frames=0;self.last_draw=0.;self.last_status=0.
            self.scroll_offset=0.;self.pressed=None;self.drag_y=0.;self.drag_offset=0.;self.last_content=None
            self.current=view(client.snapshot(),False,time.monotonic());self.plan=None
            self.orb=MiniOrb(Orb)
            self.update_geometry();self.show_all();GLib.timeout_add(33,self.tick)
            if start_on_open(args.live,args.manual_start,args.demo_autostart):GLib.timeout_add(400,lambda:controls.start() or False)
        @lru_cache(maxsize=64)
        def layout(self,value,width,size,max_lines=None):
            return text_layout(self.area.create_pango_layout(value),Pango,width,size,max_lines)
        def measure(self,value,width,size):return self.layout(value,width,size).get_pixel_size()[1]
        def update_geometry(self):
            monitor=Gdk.Display.get_default().get_primary_monitor() or Gdk.Display.get_default().get_monitor(0)
            rect=monitor.get_geometry();self.monitor=rect
            plan=geometry(self.current,rect.width,rect.height,self.measure)
            old=self.plan;following=old is None or self.scroll_offset>=old['scroll_max']-8
            if following:self.scroll_offset=plan['scroll_max']
            self.scroll_offset=max(0,min(plan['scroll_max'],self.scroll_offset));self.plan=plan
            if old is None or (old['width'],old['height'])!=(plan['width'],plan['height']):
                self.area.set_size_request(plan['width'],plan['height']);self.resize(plan['width'],plan['height'])
                self.move(rect.x+plan['x'],rect.y+plan['y']);self.input_shape()
        def input_shape(self):
            window=self.get_window()
            if not window or not self.plan:return
            region=cairo.Region()
            for key in ('ring','close'):region.union(cairo.RectangleInt(*self.plan[key]))
            for key in ('allow','deny'):
                if self.plan.get(key):region.union(cairo.RectangleInt(*self.plan[key]))
            if self.plan['scroll_max']:
                region.union(cairo.RectangleInt(64,8,self.plan['width']-120,self.plan['height']-16))
            window.input_shape_combine_region(region,0,0)
        def realized(self,*_):
            self.get_window().set_cursor(None)
            self.input_shape();self.status()
        def status(self):
            if not self.get_window():return
            p=self.plan
            data={'pid':os.getpid(),'window_id':self.get_window().get_xid(),'demo':args.demo,'phase':self.current['phase'],
                'connected':bool(client.snapshot().get('connected')),'running':client.running(),
                'x':self.monitor.x+p['x'],'y':self.monitor.y+p['y'],'width':p['width'],'height':p['height'],
                'ring':p['ring'],'close':p['close'],'scrollable':bool(p['scroll_max']),'frames':self.frames}
            data['audio_output']=client.snapshot().get('audio_output')
            data['desktop_shortcut_info']=args.live and args.model=='gpt-live-1'
            data['voice_exit_pending']=voice_exit.pending()
            data['approval_controls']={key:p.get(key) for key in ('allow','deny')}
            if conversation:data['conversation']=conversation.metadata()
            if service:data['desktop_backend']=service.snapshot()
            data.update(orb_mode=self.current['orb_mode'],microphone_level=round(self.current['energy'],3),input_active=self.current['input_active'])
            target=ROOT/'runtime/status.json';temporary=target.with_suffix('.new')
            temporary.write_text(json.dumps(data));temporary.chmod(0o600);temporary.replace(target)
        def tick(self):
            now=time.monotonic();gesture.tick(now)
            if voice_exit.ready(client.snapshot(),now):
                if voice_exit.close_app():self.close_request()
                else:controls.stop();voice_exit.reset()
            snapshot=client.snapshot()
            if service:snapshot.update(desktop_working=service.snapshot()['active'])
            snapshot['desktop_approval']=approvals.snapshot()
            self.current=view(snapshot,client.running(),now);self.update_geometry()
            self.orb.update(self.current['orb_mode'],self.current['energy'],now)
            self.area.get_accessible().set_name('Torque voice. '+self.current['phase']+'. Output: '+client.snapshot().get('audio_output','line-out'))
            hz=5 if self.current['mood']=='idle' else 20
            if now-self.last_draw>=1/hz:self.area.queue_draw();self.last_draw=now
            if now-self.last_status>=1:self.status();self.last_status=now
            if args.demo and now-self.began>=args.seconds:self.close_request()
            if self.closing is not None and not client.running():Gtk.main_quit();return False
            return True
        def close_request(self):
            if self.closing is None:self.closing=time.monotonic();controls.stop()
            return False
        def press(self,_area,event):
            if event.button!=1:return False
            if self.plan.get('allow') and contains(self.plan['allow'],event.x,event.y):self.pressed='allow'
            elif self.plan.get('deny') and contains(self.plan['deny'],event.x,event.y):self.pressed='deny'
            elif contains(self.plan['ring'],event.x,event.y):self.pressed='ring';gesture.press(time.monotonic())
            elif contains(self.plan['close'],event.x,event.y):self.pressed='close'
            elif self.plan['scroll_max']:
                self.pressed='scroll';self.drag_y=event.y;self.drag_offset=self.scroll_offset
            return True
        def motion(self,_area,event):
            if self.pressed=='ring':gesture.move(contains(self.plan['ring'],event.x,event.y))
            if self.pressed=='scroll':
                self.scroll_offset=max(0,min(self.plan['scroll_max'],self.drag_offset+self.drag_y-event.y));self.area.queue_draw()
            return True
        def release(self,_area,event):
            if event.button!=1:return False
            if self.pressed=='ring':gesture.release(time.monotonic(),contains(self.plan['ring'],event.x,event.y))
            elif self.pressed=='close' and contains(self.plan['close'],event.x,event.y):self.close_request()
            elif self.pressed in ('allow','deny') and self.plan.get(self.pressed) and contains(self.plan[self.pressed],event.x,event.y):approvals.answer(self.pressed=='allow')
            self.pressed=None;return True
        def scroll(self,_area,event):
            if not self.plan['scroll_max']:return False
            delta=event.delta_y*24 if event.direction==Gdk.ScrollDirection.SMOOTH else 32 if event.direction==Gdk.ScrollDirection.DOWN else -32
            self.scroll_offset=max(0,min(self.plan['scroll_max'],self.scroll_offset+delta));self.area.queue_draw();return True
        def rounded(self,cr,x,y,width,height,radius):
            cr.new_sub_path()
            for cx,cy,start in ((x+width-radius,y+radius,-math.pi/2),(x+width-radius,y+height-radius,0),
                (x+radius,y+height-radius,math.pi/2),(x+radius,y+radius,math.pi)):
                cr.arc(cx,cy,radius,start,start+math.pi/2)
            cr.close_path()
        def draw_text(self,cr,value,x,y,width,size,color,max_lines=None):
            cr.set_source_rgb(*color);cr.move_to(x,y);PangoCairo.show_layout(cr,self.layout(value,width,size,max_lines))
        def draw(self,_area,cr):
            self.frames+=1;now=time.monotonic();p=self.plan;width,height=p['width'],p['height']
            cr.set_operator(cairo.OPERATOR_SOURCE);cr.set_source_rgba(0,0,0,0);cr.paint();cr.set_operator(cairo.OPERATOR_OVER)
            self.rounded(cr,.5,.5,width-1,height-1,27 if self.current['compact'] else 15)
            cr.set_source_rgb(25/255,26/255,35/255);cr.fill_preserve();cr.set_source_rgb(69/255,66/255,82/255);cr.set_line_width(1);cr.stroke()
            color=(.91,.65,.61) if self.current['mood']=='error' else (175/255,135/255,1.)
            cx=32;cy=height/2
            self.orb.paint(cr,cx,cy,now,color,self.current['running'] and self.current['phase'] in ('ready','listening'))
            progress=gesture.progress(now)
            if progress:cr.set_source_rgb(*color);cr.set_line_width(2);cr.arc(cx,cy,22,-math.pi/2,-math.pi/2+progress*math.tau);cr.stroke()
            x=p['close'][0]+22;cr.set_source_rgb(.56,.54,.63);cr.set_line_width(1.3)
            cr.move_to(x-4,cy-4);cr.line_to(x+4,cy+4);cr.move_to(x+4,cy-4);cr.line_to(x-4,cy+4);cr.stroke()
            if p['rows']:
                cr.save();cr.rectangle(64,10,width-120,height-20-p['footer_height']);cr.clip()
                top=11 if p['scroll_max'] else max(11,(height-p['footer_height']-p['content_height'])/2)
                for row in p['rows']:
                    y=top+row['y']-self.scroll_offset
                    if row['label']:self.draw_text(cr,row['label'],68,y+2,40,11,(.59,.57,.66))
                    cr.save();cr.rectangle(110,y,p['text_width'],row['height']);cr.clip()
                    self.draw_text(cr,row['display_text'],110,y,p['text_width'],row['size'],
                        (.67,.65,.74) if row['key']=='user' else (.91,.65,.61) if row['key']=='error' else (.89,.87,.92),row['max_lines'])
                    cr.restore()
                cr.restore()
                if p['scroll_max']:
                    travel=height-28-p['footer_height'];thumb=max(20,travel*(height-22-p['footer_height'])/p['content_height']);y=14+(travel-thumb)*self.scroll_offset/p['scroll_max']
                    cr.set_source_rgba(.65,.61,.74,.55);cr.rectangle(width-55,y,2,thumb);cr.fill()
            allow_label='Run once' if (self.current.get('approval') or {}).get('tool')=='shell' else 'Allow task'
            for key,label in (('allow',allow_label),('deny','Not now')):
                rect=p.get(key)
                if not rect:continue
                x,y,w,h=rect;self.rounded(cr,x,y,w,h,8)
                cr.set_source_rgb(*((.66,.52,.9) if key=='allow' else (.19,.18,.24)));cr.fill()
                self.draw_text(cr,label,x+10,y+8,w-20,12,(.1,.08,.15) if key=='allow' else (.85,.82,.9))
            return False

    window=Overlay();handlers={}
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):handlers[sig]=signal.signal(sig,lambda *_:GLib.idle_add(window.close_request))
    try:
        Gtk.main()
        if args.demo_screenshot:
            from gi.repository import GdkPixbuf
            args.demo_screenshot.parent.mkdir(parents=True,exist_ok=True)
            pixbuf=Gdk.pixbuf_get_from_window(window.get_window(),0,0,window.plan['width'],window.plan['height'])
            pixbuf.savev(str(args.demo_screenshot),'png',[],[])
    finally:
        controls.stop()
        if getattr(client,'thread',None):client.thread.join(timeout=20)
        state=client.snapshot();summary={'demo':args.demo,'model':args.model,'audio_output':state.get('audio_output'),
            'running_after_cleanup':client.running(),'final_usage_confirmed':bool(state.get('final_usage_confirmed')),
            'voice_exit_requested':voice_exit.pending(),
            'audio_saved':False,'transcripts_saved':False,'frames':window.frames}
        if service:summary.update(session_log=service.journal.metadata(),last_live_error=service.last_live_error)
        folder=ROOT/'evidence';folder.mkdir(exist_ok=True,mode=0o700)
        (folder/'last-run.summary.json').write_text(json.dumps(summary,indent=2)+'\n')
        window.destroy()
        for sig,handler in handlers.items():signal.signal(sig,handler)
        os.close(lease)
    return 0


if __name__=='__main__':
    try:raise SystemExit(run(arguments()))
    except Exception as error:print('Voice overlay: '+str(error),file=sys.stderr);raise SystemExit(1)
