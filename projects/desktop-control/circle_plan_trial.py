"""Explicit Modular circle-proposal check. Synthetic image; no GUI execution."""
import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import time
from desktop_plan import choose,InvalidDecision,MODEL,ENDPOINT
from launch_rgbpaint import blank_png


def run(output,runs):
    from torque.models import ModelCatalog,private_json
    settings=private_json(Path.home()/'.config/torque/settings.json')
    key,_=ModelCatalog(settings).credential()
    raw=blank_png()
    state={'image_base64':base64.b64encode(raw).decode(),'image_sha256':hashlib.sha256(raw).hexdigest(),
           'observation_id':'a'*32,'window':{'window_id':1,'wm_class':'rgbpaint','title':'Synthetic planner fixture'},
           'capture_size':[360,240],'canvas':[0,0,360,240],'canvas_clipped':False,'paint_tools_available':True}
    packet={'schema_version':1,'latest_ask':{'text':'Draw one centered circle on this canvas now. The brush is already selected. Do not save or close it.'},
            'recent_history':[],'verified_facts':[],'completed_actions':[{'tool':'paint_select','status':'dispatched'}],'uncertain_actions':[]}
    report={'model':MODEL,'endpoint':ENDPOINT,'planning_only':True,'synthetic_image':True,'gui_actions':0,'trials':[]}
    for index in range(runs):
        current=dict(state);trial={'run':index+1,'attempts':[]};began=time.monotonic()
        for attempt in range(2):
            metrics={}
            try:
                decision=choose(packet,current,[{'tool':'paint_select','result':{'status':'dispatched'}}],key,metrics=metrics)
                item={'valid':True,'tool':decision['tool'],'metrics':metrics}
                if decision['tool']=='draw_path':
                    args=decision['arguments'];points=args['points']
                    xs=[p[0]*359 for p in points];ys=[p[1]*239 for p in points]
                    aspect=(max(xs)-min(xs))/(max(ys)-min(ys)) if max(ys)>min(ys) else None
                    closure=math.dist(points[0],points[-1])
                    item.update(point_count=len(points),duration=args['duration'],region=args['region'],pixel_aspect=aspect,closure_gap=closure)
                    trial['passed']=len(points)<=32 and args['region']=='page' and aspect is not None and .85<=aspect<=1.15 and closure<.01
                else:trial['passed']=False
                trial['attempts'].append(item);break
            except InvalidDecision as error:
                trial['attempts'].append({'valid':False,'code':error.code,'parameter':error.parameter,'metrics':metrics})
                if attempt:trial['passed']=False;break
                current['validation_feedback']=error.feedback()
        trial['elapsed_seconds']=round(time.monotonic()-began,3);report['trials'].append(trial)
    report['passed']=all(trial.get('passed') for trial in report['trials'])
    report['schema_valid_trials']=sum(any(a.get('valid') and a.get('tool')=='draw_path' for a in trial['attempts']) for trial in report['trials'])
    report['circle_geometry_passed_trials']=sum(bool(trial.get('passed')) for trial in report['trials'])
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(report,indent=2)+'\n');output.chmod(0o600)
    print(json.dumps(report,indent=2))
    return 0 if report['passed'] else 1


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--request',action='store_true',required=True)
    parser.add_argument('--runs',type=int,default=2);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    if not 1<=args.runs<=3:parser.error('runs must be 1..3')
    raise SystemExit(run(args.output,args.runs))
