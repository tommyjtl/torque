"""Owned synthetic X11 fixture for overlay-exclusion verification; no input/API."""
import argparse
import json
import os
from pathlib import Path
import sys
from backend import ROOT,environment

def run():
    for key in ('DISPLAY','XAUTHORITY'):os.environ[key]=environment()[key]
    if '/usr/lib/python3/dist-packages' not in sys.path:sys.path.append('/usr/lib/python3/dist-packages')
    import gi
    gi.require_version('Gtk','3.0');gi.require_version('GdkX11','3.0')
    from gi.repository import Gtk,Gdk,GdkX11,GLib
    from x11_executor import X11
    from window_capture import WindowCapture
    from scene import decode
    window=Gtk.Window(title='Torque owned capture fixture');window.set_default_size(400,280);window.move(80,70)
    area=Gtk.DrawingArea();window.add(area)
    def white(_area,cr):
        cr.set_source_rgb(1,1,1);cr.paint();cr.set_source_rgb(0,0,0);cr.rectangle(30,30,60,30);cr.fill();return False
    area.connect('draw',white)
    overlay=Gtk.Window();overlay.set_decorated(False);overlay.set_accept_focus(False);overlay.set_focus_on_map(False)
    overlay.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION);overlay.set_keep_above(True);overlay.set_default_size(240,40);overlay.move(130,160)
    label=Gtk.DrawingArea();overlay.add(label)
    def magenta(_area,cr):cr.set_source_rgb(1,0,1);cr.paint();return False
    label.connect('draw',magenta);result={}
    def check():
        nonlocal result
        try:
            with X11() as driver:
                identity=window.get_window().get_xid();x,y,w,h=driver.geometry(identity)
                ox,oy,ow,oh=driver.geometry(overlay.get_window().get_xid());px,py=ox+ow//2,oy+oh//2
                sample=Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(),px,py,1,1)
                visible=list(sample.get_pixels()[:3]);target=ROOT/'evidence/capture-privacy.png';target.parent.mkdir(exist_ok=True,mode=0o700)
                WindowCapture(driver).screenshot(identity,target);frame=decode(target)
                offset=((py-y)*frame.width+(px-x))*3;captured=list(frame.rgb[offset:offset+3])
                marker=list(frame.rgb[(45*frame.width+60)*3:(45*frame.width+60)*3+3])
                result={'passed':visible==[255,0,255] and captured==[255,255,255] and marker==[0,0,0],
                    'overlay_visible_on_display':visible==[255,0,255],'overlay_absent_from_app_capture':captured==[255,255,255],
                    'application_pixels_preserved':marker==[0,0,0],
                    'capture_source':'xcomposite-client-pixmap','input_events_sent':0,'model_calls':0,'synthetic_only':True}
        except Exception as error:result={'passed':False,'error_type':type(error).__name__,'reason':str(error)[:160]}
        finally:Gtk.main_quit()
        return False
    window.show_all();overlay.show_all();GLib.timeout_add(1000,check)
    try:Gtk.main()
    finally:overlay.destroy();window.destroy()
    result['owned_fixture_closed']=True
    (ROOT/'evidence/capture-privacy.summary.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');args=parser.parse_args()
    if not args.execute:parser.error('--execute opens two owned synthetic fixture windows')
    result=run();print(json.dumps(result));raise SystemExit(0 if result['passed'] else 1)
