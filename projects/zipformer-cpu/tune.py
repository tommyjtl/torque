"""Offline policy comparison and frozen evaluation; never opens a microphone."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import signal
import tempfile
import time

from accuracy import compare,idle,metadata,s16_to_s32,status
from common import read_wav,score
from corpus import load_clip,root
from live import ROOT,Worker
from preprocess import PRESETS,prepare


def source_hashes():
    names=('preprocess.py','accuracy.py','tune.py')
    result={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names}
    result['native_worker']=hashlib.sha256((ROOT/'runtime/zipformer-live-worker').read_bytes()).hexdigest()
    expected=json.loads((ROOT/'live-build.json').read_text())['executable_sha256']
    if result['native_worker']!=expected:raise ValueError('Native worker changed')
    result['model_manifest']=hashlib.sha256((ROOT/'model-lock.json').read_bytes()).hexdigest()
    return result


def trial(raw,rate,reference,policy,worker):
    pcm,processing=prepare(raw,rate,policy)
    if pcm is None:
        return {'processing':processing,'score':score(reference,''),'empty':True},''
    result=compare(worker,s16_to_s32(pcm),rate=rate,gain=processing['gain'],tail_seconds=policy['tail_seconds'])
    return {**metadata(result,reference),'processing':processing},result['text']


def run(directory,stage,presets,decoder):
    before=status();idle(before)
    hashes=source_hashes()
    report={'stage':stage,'presets':presets,'decoder':decoder,'sources':hashes,
            'microphone_opened':False,'command_execution':False,'results':{}}
    stamp=time.strftime('%Y%m%dT%H%M%S')
    output=directory/('study-'+stage+'-'+stamp+'.json')
    if stage=='regression':
        clips=[]
        for clip in json.loads((ROOT/'fixtures.json').read_text())['clips']:
            raw=read_wav(ROOT/clip['path'],clip['sha256'])
            clips.append((clip['id'],bytes(16000*3*2)+raw,16000,clip['reference']))
    else:
        ids=('eval-01',) if stage=='evaluation' else ('tune-01','tune-02')
        clips=[]
        for name in ids:
            record,raw=load_clip(directory,name)
            clips.append((name,raw,48000,record['reference']))
    for name,raw,rate,reference in clips:
        with tempfile.TemporaryDirectory(prefix='torque-policy-') as logs,ExitStack() as cleanup:
            worker=Worker(Path(logs),decoder);cleanup.callback(worker.close)
            for label,policy in presets.items():
                result,text=trial(raw,rate,reference,policy,worker)
                result['raw_pcm_sha256']=hashlib.sha256(raw).hexdigest()
                report['results'][name+'/'+label]=result
                print(json.dumps({'clip':name,'policy':label,'transcript':text,
                    'score':result['score'],'processing':result['processing']}),flush=True)
                output.write_text(json.dumps(report,indent=2)+'\n')
    # Quiet/no-signal gate is tested without feeding amplified noise to ASR.
    quiet=bytes(48000*4*2)
    report['silence_rejected']=all(prepare(quiet,48000,p)[0] is None for p in presets.values())
    after=status()
    assert all(before[k]==after[k] for k in ('release_id','epoch','session_id'))
    assert before['device']['snapshot']['boot_id']==after['device']['snapshot']['boot_id']
    assert before['device']['retained_matrix']==after['device']['retained_matrix']
    report.update(completed=True,runtime_preserved=True,firmware_preserved=True)
    output.write_text(json.dumps(report,indent=2)+'\n')
    print('RESULT: '+str(output),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=('tune','regression','freeze','evaluation'))
    parser.add_argument('--dataset',required=True)
    parser.add_argument('--policy',choices=tuple(PRESETS),default='peak-full')
    parser.add_argument('--decoder',choices=('greedy_search','modified_beam_search'),default='greedy_search')
    args=parser.parse_args()
    os.umask(0o077)
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    directory=root(args.dataset)
    if not directory.is_dir():raise ValueError('Private dataset is missing')
    frozen=directory/'candidate-001.json'
    if args.stage=='freeze':
        evidence={'policy_name':args.policy,'policy':PRESETS[args.policy],'decoder':args.decoder,
                  'sources':source_hashes(),'created_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
                  'selection_data':['tune-01','tune-02','six public fixtures'],
                  'calibration':'Requires an explicitly quiet three-second prefix'}
        with frozen.open('x') as stream:json.dump(evidence,stream,indent=2)
        print('FROZEN: '+str(frozen));return
    if args.stage=='evaluation':
        evidence=json.loads(frozen.read_text())
        if evidence['sources']!=source_hashes():raise ValueError('Sources changed after freezing')
        marker=directory/'candidate-001-evaluation-started.json'
        with marker.open('x') as stream:
            json.dump({'candidate_sha256':hashlib.sha256(frozen.read_bytes()).hexdigest()},stream)
        run(directory,args.stage,{evidence['policy_name']:evidence['policy']},evidence['decoder'])
    elif args.stage=='regression':
        policies={'peak-full':PRESETS['peak-full'],args.policy:PRESETS[args.policy]}
        run(directory,args.stage,policies,args.decoder)
    else:run(directory,args.stage,PRESETS,args.decoder)


if __name__=='__main__':main()
