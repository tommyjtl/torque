"""Explicit operator validation of Hybrid through real Torque authorization.

Only a fresh owned GTK fixture receives input. No model or audio calls are made.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import time
import uuid
from backend import ROOT,environment
from desktop_tools import DesktopTools,decode_frame
from desktop_runtime import StaleObservation


def find(node,name):
    if node.get('name')==name and node.get('ref_id'):return node['ref_id']
    for child in node.get('children',[]):
        ref=find(child,name)
        if ref:return ref
    return None


def main(runs,output):
    status=json.loads(subprocess.check_output(['/usr/local/bin/torque','status','--json'],text=True,timeout=10))
    if status['active'] or status['pending'] or status.get('maintenance') or status.get('desktop',{}).get('active_tasks') or status['device'].get('owner'):
        raise RuntimeError('Torque is busy; no experiment started')
    folder=ROOT/'runtime'/('agent-desktop-trial-'+uuid.uuid4().hex);folder.mkdir(mode=0o700)
    report={'backend':'hybrid','inference_calls':0,'runs':[],'scope':'fresh owned GTK fixtures; real desktop broker'}
    try:
        for index in range(runs):
            process=None;row={'run':index+1};began=time.monotonic();task=uuid.uuid4().hex
            state_path=folder/f'fixture-{index}.json'
            try:
                with DesktopTools(task,1,'Validate the owned native fixture',permissions='full',backend_mode='hybrid') as tools:
                    process=subprocess.Popen(['/usr/bin/python3',str(ROOT/'agent_desktop_fixture.py'),'--state',str(state_path)],
                        env=environment(),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    deadline=time.monotonic()+10;window=None
                    while time.monotonic()<deadline:
                        rows=[w for w in tools.windows() if w.get('pid')==process.pid and w.get('title')=='Torque backend experiment']
                        if len(rows)==1 and state_path.exists():window=rows[0];break
                        if process.poll() is not None:raise RuntimeError('Native fixture exited before becoming ready')
                        time.sleep(.05)
                    if window is None:raise RuntimeError('Native fixture window unavailable')
                    before=time.monotonic();state=tools.call('window_focus',{'window_id':window['window_id']})
                    row['observe_ms']=round((time.monotonic()-before)*1000,3)
                    accessibility=state.get('accessibility',{})
                    if not accessibility.get('available') or not accessibility.get('complete'):
                        row['accessibility_reason']=accessibility.get('reason','incomplete')
                        raise RuntimeError('Accessibility binding or complete tree unavailable')
                    ref=find(accessibility['tree'],'Increment probe')
                    if not ref:raise RuntimeError('Actionable native button absent')
                    old_observation=state['observation_id'];before=time.monotonic()
                    state=tools.call('element_click',{'observation_id':old_observation,'ref_id':ref})
                    row['click_and_verify_ms']=round((time.monotonic()-before)*1000,3)
                    actual=json.loads(state_path.read_text())
                    if actual['counter']!=1:raise RuntimeError('Counter did not change exactly once')
                    row['click_receipt']=state['receipt']['status'];row['click_delivery']=state['disposition']['delivery']
                    ref=find(state['accessibility']['tree'],'Probe text');before=time.monotonic()
                    state=tools.call('element_type',{'observation_id':state['observation_id'],'ref_id':ref,'text':'torque'})
                    row['type_and_verify_ms']=round((time.monotonic()-before)*1000,3)
                    actual=json.loads(state_path.read_text())
                    if actual['text']!='torque':raise RuntimeError('Native field readback differs')
                    row['text_matches']=True
                    # The old token must not dispatch an additional click.
                    try:tools.call('element_click',{'observation_id':old_observation,'ref_id':ref})
                    except StaleObservation:row['old_observation_refused']=True
                    else:raise RuntimeError('Old observation was accepted')
                    if json.loads(state_path.read_text())['counter']!=1:raise RuntimeError('Stale action had an effect')
                    if index==0:
                        # Multipoint drawing deliberately stays in the existing guarded executor.
                        left,top,width,height=actual['canvas_screen'];obs=tools.last_observation
                        points=[]
                        for x,y in ((.2,.7),(.5,.2),(.8,.7),(.2,.7)):
                            points.append([(left+x*(width-1)-obs.capture_origin[0])/(obs.capture_size[0]-1),
                                           (top+y*(height-1)-obs.capture_origin[1])/(obs.capture_size[1]-1)])
                        state=tools.call('draw_path',{'points':points,'duration':.8,'region':'capture'})
                        frame=tools.desktop.frame
                        row['blue_pixels']=sum(frame.rgb[i]<80 and frame.rgb[i+1]<120 and frame.rgb[i+2]>150 for i in range(0,len(frame.rgb),3))
                        if row['blue_pixels']<300:raise RuntimeError('Rendered native drawing was not verified')
                        image=folder/'hybrid-drawing.png';shutil.copyfile(tools.last_observation.image_path,image);image.chmod(0o600)
                        row['drawing_capture']=str(image)
                    tools.call('window_close',{})
                    process.wait(timeout=5)
                    row['fixture_closed']=True;row['passed']=True
            except Exception as error:
                row.update(passed=False,error_type=type(error).__name__,error=str(error)[:160])
            finally:
                if process and process.poll() is None:
                    process.terminate()
                    try:process.wait(timeout=3)
                    except subprocess.TimeoutExpired:row['fixture_cleanup_failed']=True
                row['elapsed_ms']=round((time.monotonic()-began)*1000,3);report['runs'].append(row)
                print(json.dumps({'run':index+1,'passed':row.get('passed'),'error':row.get('error'),'reason':row.get('accessibility_reason')}),flush=True)
            if not row.get('passed'):break
        report['passed']=len(report['runs'])==runs and all(row.get('passed') for row in report['runs'])
        report['successful_runs']=sum(bool(row.get('passed')) for row in report['runs'])
        for metric in ('observe_ms','click_and_verify_ms','type_and_verify_ms'):
            values=sorted(row[metric] for row in report['runs'] if metric in row)
            if values:report[metric]={'median':statistics.median(values),'max':max(values)}
    finally:
        final=json.loads(subprocess.check_output(['/usr/local/bin/torque','status','--json'],text=True,timeout=10))
        report['desktop_tasks_after']=final.get('desktop',{}).get('active_tasks');report['pending_after']=len(final.get('pending',[]))
        output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(report,indent=2)+'\n');output.chmod(0o600)
    return 0 if report.get('passed') else 1


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true',required=True)
    parser.add_argument('--runs',type=int,default=1);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    if not 1<=args.runs<=30:parser.error('runs must be 1..30')
    raise SystemExit(main(args.runs,args.output))
