"""Model-free open/draw/save/verify benchmark in the small native rgbPaint app."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time
import uuid
from backend import Backend,ROOT
from desktop_runtime import DesktopSession,InputLease,StaleObservation,InputCancelled,WindowIdentity,process_identity
from inkscape_workflow import HOUSE,wait_window
from launch_rgbpaint import launch
from registry import AppRegistry
from scene import decode,normalized_points


def verify_house(frame):
    """Verify saved fixture pixels along every side, rather than file existence."""
    if (frame.width,frame.height)!=(360,240):raise RuntimeError('Saved canvas dimensions changed')
    raw=frame.rgb;ink=[]
    for y in range(frame.height):
        for x in range(frame.width):
            if min(raw[(y*frame.width+x)*3:(y*frame.width+x+1)*3])<180:ink.append((x,y))
    if not 100<=len(ink)<=frame.width*frame.height*.25:raise RuntimeError('Saved drawing is empty or overfilled')
    points=normalized_points((0,0,frame.width,frame.height),HOUSE);matched=total=0
    for (ax,ay),(bx,by) in zip(points,points[1:]):
        for i in range(31):
            x=round(ax+(bx-ax)*i/30);y=round(ay+(by-ay)*i/30);total+=1
            if any(min(raw[(yy*frame.width+xx)*3:(yy*frame.width+xx+1)*3])<180
                   for yy in range(max(0,y-9),min(frame.height,y+10))
                   for xx in range(max(0,x-9),min(frame.width,x+10))):matched+=1
    coverage=matched/total
    if coverage<.9:raise RuntimeError('Saved pixels do not cover the expected house outline')
    return {'ink_pixels':len(ink),'path_sample_coverage':round(coverage,4),'width':frame.width,'height':frame.height}


def run(close=True):
    status=json.loads(subprocess.check_output(['/usr/local/bin/torque','status','--json'],text=True,timeout=10))
    if status['active'] or status['pending'] or status.get('maintenance') or status['device'].get('owner'):
        raise RuntimeError('Torque is busy; no desktop experiment started')
    identifier=uuid.uuid4().hex;folder=ROOT/'evidence'/('paint-'+identifier);folder.mkdir(mode=0o700)
    report={'run_id':identifier,'status':'started','prototype_model_calls':0,'voice_capture':False,
            'manual_coordinate_selection':False,'app_id':'project:rgbpaint','actions':[],'closed':False}
    began=time.monotonic()
    try:
        with InputLease(ROOT) as lease,Backend() as backend:
            registry=AppRegistry();registry.scan();registry.save(ROOT/'runtime/app-registry.json')
            registry.resolve('project:rgbpaint');report['registry_apps']=len(registry.entries)
            owner=launch(identifier);target=wait_window(backend,owner['pid'])
            identity=WindowIdentity(target['window_id'],owner['pid'],owner['start_tick'],owner['boot_id'])
            allowed={'fit_window','hotkey','draw_path','close_window'}
            with DesktopSession(identity,authorize=lambda kind,window:kind in allowed and window==identity,
                                backend=backend,lease=lease,max_age=10.,seconds=90.,failure_capture=folder/'failure.png') as desktop:
                def action(value,paper=False):
                    deadline=time.monotonic()+10
                    while True:
                        try:
                            observation=desktop.observe(paper=paper)
                            if paper and observation.page[2:]!=(360,240):raise RuntimeError('The full 100% blank canvas was not verified')
                            result=desktop.execute(observation.id,value)
                            report['actions'].append({'kind':value['kind'],**result});return observation
                        except StaleObservation:
                            if time.monotonic()>deadline:raise
                            time.sleep(.15)
                action({'kind':'fit_window'});time.sleep(.4)
                action({'kind':'hotkey','keys':['p']});time.sleep(.2)
                page=action({'kind':'draw_path','region':'page','points':HOUSE,'duration':1.8},paper=True)
                report['detected_canvas']=page.page
                action({'kind':'hotkey','keys':['Control_L','s']})
                document=Path(owner['input_png']);deadline=time.monotonic()+5
                while True:
                    try:report['saved_pixels']=verify_house(decode(document));break
                    except RuntimeError:
                        if time.monotonic()>deadline:raise
                        time.sleep(.15)
                shutil.copy2(document,folder/'house.png');backend.screenshot(identity.window_id,folder/'result.png')
                report['saved_sha256']=hashlib.sha256(document.read_bytes()).hexdigest()
                if close:
                    action({'kind':'close_window'});deadline=time.monotonic()+5
                    while time.monotonic()<deadline:
                        try:process_identity(identity.pid)
                        except (FileNotFoundError,RuntimeError):report['closed']=True;break
                        time.sleep(.1)
                    if not report['closed']:raise RuntimeError('Saved experiment remains open; no forced close attempted')
                report['audit']=desktop.events;report['input_released']=not desktop.driver.held and not desktop.driver.keys
            report['status']='passed';report['artifact']=str(folder/'house.png')
    except BaseException as error:
        report['status']='cancelled' if isinstance(error,(KeyboardInterrupt,InputCancelled)) else 'failed'
        report['error']=str(error)[:400];raise
    finally:
        report['elapsed_seconds']=round(time.monotonic()-began,3)
        (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--keep-open',action='store_true')
    args=parser.parse_args()
    if not args.execute:parser.error('Use --execute to authorize the bounded GUI test')
    run(close=not args.keep_open);return 0


if __name__=='__main__':raise SystemExit(main())
