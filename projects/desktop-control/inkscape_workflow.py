"""Repeatable, model-free Inkscape GUI benchmark through the scoped runtime."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from backend import Backend,ROOT,content_json
from desktop_runtime import DesktopSession,InputLease,StaleObservation,InputCancelled,WindowIdentity,process_identity
from registry import AppRegistry
from scene import workspace_point

HOUSE=[(.20,.85),(.20,.45),(.50,.17),(.80,.45),(.80,.85),(.20,.85)]


def verify_svg(path):
    if path.stat().st_size>1024*1024:raise RuntimeError('Saved document exceeds the benchmark budget')
    tree=ET.parse(path);paths=[n for n in tree.iter() if n.tag.rsplit('}',1)[-1]=='path' and n.get('d')]
    if not paths:raise RuntimeError('The GUI has not saved any drawn path yet')
    return {'path_count':len(paths),'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


def wait_window(backend,pid,seconds=20):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        windows=content_json(backend.call('list_windows'))[0]['windows']
        candidates=[w for w in windows if w.get('pid')==pid and w.get('focused')]
        if len(candidates)==1:return candidates[0]
        if not Path(f'/proc/{pid}').exists():raise RuntimeError('Experiment exited before a focused window appeared')
        time.sleep(.15)
    raise TimeoutError('No focused owned Inkscape window appeared')


def run(close=True):
    # This is an explicitly invoked operator workflow, not an agent permission
    # grant. Production Torque must provide its own authorization callback.
    status=json.loads(subprocess.check_output(['/usr/local/bin/torque','status','--json'],text=True,timeout=10))
    if status['active'] or status['pending'] or status.get('maintenance') or status['device'].get('owner'):
        raise RuntimeError('Torque is busy; no desktop experiment started')
    identifier=uuid.uuid4().hex;folder=ROOT/'evidence'/('phase1-'+identifier);folder.mkdir(mode=0o700)
    report={'run_id':identifier,'status':'started','prototype_model_calls':0,'voice_capture':False,'actions':[],
            'manual_coordinate_selection':False,'app_id':'project:inkscape','closed':False}
    began=time.monotonic()
    try:
        with InputLease(ROOT) as lease,Backend() as backend:
            registry=AppRegistry();registry.scan();registry.save(ROOT/'runtime/app-registry.json')
            registry.resolve('project:inkscape');report['registry_apps']=len(registry.entries)
            launch=subprocess.run([sys.executable,str(ROOT/'launch_inkscape.py'),'--open','--profile-id',identifier],
                capture_output=True,text=True,check=True,timeout=8)
            owner=json.loads(launch.stdout);target=wait_window(backend,owner['pid'])
            start,boot=process_identity(owner['pid']);identity=WindowIdentity(target['window_id'],owner['pid'],start,boot)
            operations={'fit_window','hotkey','click','draw_path','close_window'}
            with DesktopSession(identity,authorize=lambda kind,window:kind in operations and window==identity,
                                backend=backend,lease=lease,max_age=10.,seconds=90,failure_capture=folder/'failure.png') as desktop:
                def action(value,paper=False):
                    # Refresh only when no input has been dispatched. Never
                    # replay an action interrupted after dispatch.
                    deadline=time.monotonic()+12
                    while time.monotonic()<deadline:
                        try:
                            observation=desktop.observe(paper=paper,allow_clipped_paper=paper)
                            result=desktop.execute(observation.id,value)
                            report['actions'].append({'kind':value['kind'],**result})
                            return observation
                        except StaleObservation:
                            time.sleep(.15)
                    raise TimeoutError('The scene did not become stable before input')
                action({'kind':'fit_window'});time.sleep(.4)
                if desktop.driver.geometry(identity.window_id)[3]<400:
                    raise RuntimeError('The requested usable window geometry was not verified')
                action({'kind':'hotkey','keys':['F1']})
                deadline=time.monotonic()+8
                while True:
                    try:
                        observation=desktop.observe();point=workspace_point(desktop.frame)
                        desktop.execute(observation.id,{'kind':'click','point':point});break
                    except StaleObservation:
                        if time.monotonic()>deadline:raise
                report['canvas_focus_from_image']=True
                action({'kind':'hotkey','keys':['5']});time.sleep(.4)
                action({'kind':'hotkey','keys':['F6']});time.sleep(.3)
                deadline=time.monotonic()+12
                while True:
                    try:
                        observation=action({'kind':'draw_path','region':'visible_paper','points':HOUSE,'duration':1.8},paper=True)
                        report['detected_page']=observation.page
                        report['paper_clipped']=observation.page_clipped
                        break
                    except RuntimeError as error:
                        if 'paper' not in str(error).lower() or time.monotonic()>deadline:raise
                        time.sleep(.2)
                # Saving the known, newly-created SVG avoids an oversized Save
                # As modal on the physical 640x480 display. Geometry is GUI-made.
                action({'kind':'hotkey','keys':['Control_L','s']})
                document=Path(owner['input_svg']);deadline=time.monotonic()+5
                while True:
                    try:report['saved_svg']=verify_svg(document);break
                    except (RuntimeError,ET.ParseError):
                        if time.monotonic()>deadline:raise
                        time.sleep(.1)
                shutil.copy2(document,folder/'house.svg')
                desktop.backend.screenshot(identity.window_id,folder/'result.png')
                if close:
                    action({'kind':'close_window'})
                    deadline=time.monotonic()+6
                    while Path(f'/proc/{identity.pid}').exists() and time.monotonic()<deadline:time.sleep(.1)
                    report['closed']=not Path(f'/proc/{identity.pid}').exists()
                    if not report['closed']:raise RuntimeError('Experiment remains open; no forced close or replay attempted')
                report['audit']=desktop.events
                report['input_released']=not desktop.driver.held and not desktop.driver.keys
            report['status']='passed';report['artifact']=str(folder/'house.svg')
    except BaseException as error:
        report['status']='cancelled' if isinstance(error,(KeyboardInterrupt,InputCancelled)) else 'failed'
        report['error']=str(error)[:400]
        raise
    finally:
        report['elapsed_seconds']=round(time.monotonic()-began,3)
        (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true',help='Authorize the bounded GUI benchmark')
    parser.add_argument('--keep-open',action='store_true',help='Leave the saved experiment for inspection')
    args=parser.parse_args()
    if not args.execute:parser.error('Use --execute to start actual desktop input')
    run(close=not args.keep_open);return 0


if __name__=='__main__':raise SystemExit(main())
