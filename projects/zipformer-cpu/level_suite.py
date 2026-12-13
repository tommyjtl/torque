"""Offline comparison of the current level and 3x with a soft limiter."""
import hashlib
import json
import os
from pathlib import Path
import signal
import tempfile
import time
import wave
from accuracy import idle,status
from common import read_wav,score
from corpus import load_clip
from level_probe import run
from live import ROOT,Worker
from preprocess import PRESETS,prepare


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    before=status();idle(before)
    private=Path.home()/'.local/share/torque-speech-eval'
    corpus=private/'20261031-m1-close'
    latest=private/'live/20261031T233234Z-2244488e'
    cases=[]
    for name in ('tune-01','tune-02','eval-01'):
        meta,raw=load_clip(corpus,name)
        cases.append((name,raw,48000,meta['reference'],'previously-used-private-regression'))
    meta=json.loads((latest/'metadata.json').read_text())
    assert meta['reference_confirmed']
    assert hashlib.sha256((latest/'recording.wav').read_bytes()).hexdigest()==meta['sha256']
    with wave.open(str(latest/'recording.wav'),'rb') as stream:
        assert stream.getparams()[:3]==(1,2,48000)
        raw=stream.readframes(stream.getnframes())
    cases.append(('hello-live',raw,48000,meta['reference'],'new-live-development'))
    for clip in json.loads((ROOT/'fixtures.json').read_text())['clips']:
        raw=bytes(16000*3*2)+read_wav(ROOT/clip['path'],clip['sha256'])
        cases.append((clip['id'],raw,16000,clip['reference'],'public-regression'))
    native=hashlib.sha256((ROOT/'runtime/zipformer-live-worker').read_bytes()).hexdigest()
    assert native==json.loads((ROOT/'live-build.json').read_text())['executable_sha256']
    report={'worker_sha256':native,'microphone_opened':False,'command_execution':False,
        'transcripts_saved':False,'candidate':'3x current level; soft knee 0.8, asymptotic ceiling 0.99',
        'note':'All private clips are development/regression data now; no new held-out accuracy claim.',
        'results':{}}
    output=private/('level-suite-'+time.strftime('%Y%m%dT%H%M%S')+'.json')
    for name,raw,rate,reference,group in cases:
        selected,info=prepare(raw,rate,PRESETS['peak-window'])
        if selected is None:raise RuntimeError('Unexpected empty recording')
        with tempfile.TemporaryDirectory(prefix='torque-level-suite-') as tmp:
            worker=Worker(Path(tmp),'greedy_search')
            try:
                for label,multiplier,limited in (('current',1.,False),('boost3-soft',3.,True)):
                    result=run(worker,selected,rate,info['peak']*info['gain']*multiplier,soft=limited)
                    text=result.pop('text');result['score']=score(reference,text)
                    result.update(group=group,window=info,original_pcm_sha256=hashlib.sha256(raw).hexdigest())
                    report['results'][name+'/'+label]=result
                    print(json.dumps({'clip':name,'condition':label,'transcript':text,
                        'score':result['score'],'peak':result['actual_peak'],
                        'clipped_samples':result['clipped_samples'],'compressed_samples':result['peak_compressed_samples']}),flush=True)
                    output.write_text(json.dumps(report,indent=2)+'\n')
            finally:worker.close()
    after=status()
    assert all(before[k]==after[k] for k in ('release_id','epoch','session_id'))
    assert before['device']['snapshot']['boot_id']==after['device']['snapshot']['boot_id']
    assert before['device']['retained_matrix']==after['device']['retained_matrix']
    report.update(completed=True,runtime_preserved=True,firmware_preserved=True)
    output.write_text(json.dumps(report,indent=2)+'\n')
    print('RESULT: '+str(output),flush=True)


if __name__=='__main__':main()
