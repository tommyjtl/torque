"""Phase 0 operator CLI. Input requires --execute and a focused target window."""
import argparse
import json
import os
from pathlib import Path
import time
from backend import Backend,content_json,environment,ROOT
from x11_executor import X11


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=('inspect','capture','click','draw'))
    parser.add_argument('--window',type=lambda value:int(value,0))
    parser.add_argument('--output',type=Path)
    parser.add_argument('--points',help='JSON array of absolute X11 coordinate pairs')
    parser.add_argument('--seconds',type=float,default=1.)
    parser.add_argument('--execute',action='store_true',help='Explicitly authorize this bounded input probe')
    args=parser.parse_args()
    os.environ.update({k:v for k,v in environment().items() if k in ('DISPLAY','XAUTHORITY')})
    if args.operation in ('click','draw'):
        if not args.execute or args.window is None or not args.points:parser.error('Input needs --execute, --window and --points')
        points=json.loads(args.points)
        with X11() as executor:
            if args.operation=='click':
                if len(points)!=1:parser.error('A click needs one point')
                result=executor.click(args.window,*points[0])
            else:result=executor.draw(args.window,points,args.seconds)
            result['held_input_after']=executor.held
    else:
        with Backend() as backend:
            began=time.monotonic()
            if args.operation=='capture':
                if args.window is None or args.output is None:parser.error('Capture needs --window and --output')
                result=backend.screenshot(args.window,args.output)
            else:
                result={'windows':content_json(backend.call('list_windows'))[0],
                        'readiness':content_json(backend.call('doctor'))[0].get('readiness')}
            result['elapsed_ms']=round((time.monotonic()-began)*1000,2)
    print(json.dumps(result,indent=2));return 0


if __name__=='__main__':raise SystemExit(main())
