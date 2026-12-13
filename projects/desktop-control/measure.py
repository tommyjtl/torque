"""Bounded, read-only latency and memory measurements for Phase 0."""
import argparse
import base64
import json
import os
from pathlib import Path
import statistics
import time
from backend import Backend,content_json


def memory(pid):
    values={}
    try:
        for line in Path(f'/proc/{pid}/smaps_rollup').read_text().splitlines():
            if line.startswith(('Rss:','Pss:')):
                name,value,_=line.split();values[name.rstrip(':')+'_kib']=int(value)
    except OSError:pass
    return values


def cpu_ticks(pid):
    fields=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()
    return int(fields[11])+int(fields[12])


def summary(samples):return {'min_ms':round(min(samples),2),'median_ms':round(statistics.median(samples),2),'max_ms':round(max(samples),2)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--window',type=int,required=True);parser.add_argument('--pid',type=int,required=True)
    parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    result={'prototype_model_calls':0,'voice_capture':False,'window_queries':{},'capture':{}}
    with Backend() as backend:
        result['backend_memory']=memory(backend.process.pid);samples=[]
        for _ in range(5):
            began=time.monotonic();backend.call('list_windows');samples.append((time.monotonic()-began)*1000)
        result['window_queries']=summary(samples)
        for format_ in ('png','jpeg'):
            samples=[];sizes=[]
            for _ in range(3):
                began=time.monotonic()
                response=backend.call('screenshot',{'window_id':args.window,'raise_window':False,'format':format_,'quality':70})
                image=next(part for part in response['content'] if part['type']=='image')
                sizes.append(len(base64.b64decode(image['data'],validate=True)));samples.append((time.monotonic()-began)*1000)
            result['capture'][format_]={**summary(samples),'image_bytes':sizes}
        result['backend_memory_after_capture']=memory(backend.process.pid)
    result['application_memory']=memory(args.pid)
    before=cpu_ticks(args.pid);began=time.monotonic();time.sleep(2)
    result['application_idle_cpu_pct_one_core']=round((cpu_ticks(args.pid)-before)/os.sysconf('SC_CLK_TCK')/(time.monotonic()-began)*100,2)
    args.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2));return 0


if __name__=='__main__':raise SystemExit(main())
