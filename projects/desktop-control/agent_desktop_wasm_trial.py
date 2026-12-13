"""Explicit, owned Little Macintosh launcher/handoff/capture validation."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import time
import uuid
from backend import ROOT
from desktop_tools import DesktopTools
from launch_recipes import MAC_ID,descendants
from agent_desktop_trial import find


def main(output,wait_seconds):
    status=json.loads(subprocess.check_output(['/usr/local/bin/torque','status','--json'],text=True,timeout=10))
    if status['active'] or status['pending'] or status.get('maintenance') or status.get('desktop',{}).get('active_tasks') or status['device'].get('owner'):
        raise RuntimeError('Torque busy; no WASM trial started')
    report={'inference_calls':0,'backend':'hybrid','app_id':MAC_ID,'actions':[]}
    folder=ROOT/'runtime'/('agent-desktop-wasm-'+uuid.uuid4().hex);folder.mkdir(mode=0o700)
    try:
        with DesktopTools(uuid.uuid4().hex,1,'Validate the reviewed scratch WASM application',permissions='full',backend_mode='hybrid') as tools:
            state=tools.call('app_open',{'app_id':MAC_ID});report['launcher_window_verified']=state.get('window_verified')
            report['owner']=tools.app_processes[MAC_ID]
            chooser_id=state['window']['window_id']
            accessibility=state.get('accessibility',{})
            ref=find(accessibility.get('tree',{}),'System 7.5.3')
            if not ref:raise RuntimeError('Reviewed native chooser target unavailable')
            report['chooser_accessibility']=True
            state=tools.call('element_click',{'observation_id':state['observation_id'],'ref_id':ref})
            report['source_window_absent']=state.get('source_window_absent',False)
            report['owned_app_focus_transition']=state.get('owned_app_focus_transition',False)
            owner=tools.app_processes[MAC_ID];deadline=time.monotonic()+20;browser=None
            while time.monotonic()<deadline:
                owned=descendants(owner)
                candidates=[w for w in tools.windows() if w.get('pid') in owned and 'chromium' in str(w.get('wm_class','')).lower()]
                if len(candidates)==1:browser=candidates[0];break
                tools.check();time.sleep(.2)
            if browser is None:raise RuntimeError('Owned browser handoff was not proven')
            transition=tools.call('window_observe',{'window_id':chooser_id})
            report['late_chooser_observation_recovered']=bool(transition.get('source_window_absent') or transition.get('owned_app_focus_transition'))
            state=tools.call('window_focus',{'window_id':browser['window_id']})
            report['browser_owned']=True;report['capture_size']=state['capture_size']
            report['accessibility_available']=state.get('accessibility',{}).get('available',False)
            report['accessibility_reason']=state.get('accessibility',{}).get('reason')
            deadline=time.monotonic()+wait_seconds;sample=0;report['captures']=[]
            while True:
                sample+=1;image=folder/f'guest-{sample}.png';shutil.copyfile(tools.last_observation.image_path,image);image.chmod(0o600)
                report['captures'].append(str(image))
                if time.monotonic()>=deadline:break
                time.sleep(min(10,max(0,deadline-time.monotonic())))
                state=tools.call('window_observe',{'window_id':browser['window_id']})
            tools.call('window_close',{});deadline=time.monotonic()+5
            while descendants(owner) and time.monotonic()<deadline:time.sleep(.1)
            report['owned_app_exited']=not bool(descendants(owner))
            report['passed']=report['capture_size']==(640,480) and report['owned_app_exited'] and report['late_chooser_observation_recovered']
            report['guest_boot_visually_verified']=False
    except Exception as error:report.update(passed=False,error_type=type(error).__name__,error=str(error)[:200])
    finally:
        output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(report,indent=2)+'\n');output.chmod(0o600)
        print(json.dumps(report,indent=2),flush=True)
    return 0 if report.get('passed') else 1


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true',required=True)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--wait-seconds',type=int,default=40);args=parser.parse_args()
    if not 0<=args.wait_seconds<=90:parser.error('wait-seconds must be 0..90')
    raise SystemExit(main(args.output,args.wait_seconds))
