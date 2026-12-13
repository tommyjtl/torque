"""Change actual recognizer input level on one saved utterance, not WAV playback."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import struct
import tempfile
import time
import wave
from accuracy import idle,status
from common import score
from live import ROOT,Worker
from preprocess import PRESETS,prepare


def soft_limit(value):
    """Preserve samples through 0.8; smoothly compress larger peaks below 0.99."""
    magnitude=abs(value)
    return value if magnitude<=.8 else math.copysign(.8+.19*math.tanh((magnitude-.8)/.19),value)


def run(worker,raw,rate,target_peak,*,soft=False):
    values=[x/32768 for x, in struct.iter_unpack('<h',raw)]
    source_peak=max(abs(x) for x in values)
    gain=1. if target_peak is None else target_peak/source_peak
    amplified=[x*gain for x in values]
    overrange=sum(abs(x)>1. for x in amplified)
    # The deliberately overloaded 3x condition is explicitly marked in output.
    # Other conditions must fit without limiting or changing their levels.
    if overrange and (target_peak is None or target_peak<=1.):
        raise RuntimeError('Unexpected clipping in nominally unclipped condition')
    samples=[soft_limit(x) for x in amplified] if soft else [max(-1.,min(1.,x)) for x in amplified]
    clipped=0 if soft else overrange
    actual_peak=max(abs(x) for x in samples)
    rms=math.sqrt(sum(x*x for x in samples)/len(samples))
    worker.call('begin',rate=rate)
    input_samples=len(samples)
    samples.extend([0.]*round(.6*rate))
    started=time.monotonic()
    block=rate//50
    for offset in range(0,len(samples),block):
        worker.call('audio',samples=samples[offset:offset+block])
    result=worker.call('finish')
    return {'gain_from_raw':gain,'requested_peak':target_peak,'actual_peak':actual_peak,
            'actual_peak_dbfs':20*math.log10(actual_peak),'rms_dbfs':20*math.log10(rms),
            'clipped_samples':clipped,'clipped_fraction':clipped/input_samples,
            'unlimited_overrange_samples':overrange,'soft_limiter':soft,
            'peak_compressed_samples':sum(abs(x)>.8 for x in amplified) if soft else 0,
            'segments':result['segments'],'pending_text':result['pending_text'],
            'processing_seconds':result['processing_seconds'],
            'replay_wall_seconds':time.monotonic()-started,'text':result['text'].strip()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recording_dir',type=Path)
    args=parser.parse_args()
    os.umask(0o077)
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    before=status();idle(before)
    directory=args.recording_dir.expanduser().resolve()
    meta=json.loads((directory/'metadata.json').read_text())
    if not meta['reference_confirmed'] or not meta['reference']:
        raise ValueError('A participant-confirmed reference is required')
    path=directory/'recording.wav'
    if hashlib.sha256(path.read_bytes()).hexdigest()!=meta['sha256']:
        raise ValueError('Saved audio changed')
    with wave.open(str(path),'rb') as source:
        if source.getparams()[:3]!=(1,2,48000):raise ValueError('Expected mono 48 kHz S16')
        if source.getnframes()>30*48000:raise ValueError('Recording exceeds finite limit')
        raw=source.readframes(source.getnframes())
    selected,info=prepare(raw,48000,PRESETS['peak-window'])
    if selected is None:raise ValueError('No usable signal')
    assert all(info[k]==meta['processing'][k] for k in ('first_frame','last_frame','gain'))
    worker_hash=hashlib.sha256((ROOT/'runtime/zipformer-live-worker').read_bytes()).hexdigest()
    assert worker_hash==json.loads((ROOT/'live-build.json').read_text())['executable_sha256']
    report={'source_sha256':meta['sha256'],'worker_sha256':worker_hash,
        'window':info,'conditions':{},'microphone_opened':False,'command_execution':False,
        'reference_confirmed':True,'transcripts_saved':False}
    output=directory/('level-probe-'+time.strftime('%Y%m%dT%H%M%S')+'.json')
    with tempfile.TemporaryDirectory(prefix='torque-level-probe-') as tmp:
        worker=Worker(Path(tmp),'greedy_search')
        try:
            for label,peak in (('raw',None),('half-current',.25),('current',.5),
                               ('one-and-half-current',.75),('near-double-current',.99),
                               ('triple-current-limited',1.5)):
                result=run(worker,selected,48000,peak)
                text=result.pop('text')
                result['score']=score(meta['reference'],text)
                report['conditions'][label]=result
                print(json.dumps({'condition':label,'transcript':text,**result}),flush=True)
        finally:worker.close()
    after=status()
    assert all(before[k]==after[k] for k in ('release_id','epoch','session_id'))
    assert before['device']['snapshot']['boot_id']==after['device']['snapshot']['boot_id']
    assert before['device']['retained_matrix']==after['device']['retained_matrix']
    assert hashlib.sha256(path.read_bytes()).hexdigest()==meta['sha256']
    report.update(completed=True,runtime_preserved=True,firmware_preserved=True)
    with output.open('x') as stream:json.dump(report,stream,indent=2)
    print('RESULT: '+str(output),flush=True)


if __name__=='__main__':main()
