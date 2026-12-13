"""User-authorized private speech corpus; no cloud upload or recognized actions."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import struct
import sys
import tempfile
import time
import wave

from accuracy import DECODERS, compare, idle, metadata, s16_to_s32, signal_stats, status
from common import guide_rows
from live import Worker

CLIPS = {
    'tune-01': ('tune', 'Please show a small heart on the display and make it pulse slowly.'),
    'tune-02': ('tune', 'Turn the blue light on for three seconds, then turn it off.'),
    'eval-01': ('evaluation', 'I would like you to check the microphone first, and then explain what you found.'),
}


def root(name):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,60}', name):
        raise ValueError('Use a simple dataset name')
    return Path.home()/'.local/share/torque-speech-eval'/name


def write_wav(path, pcm):
    with path.open('xb') as file:
        with wave.open(file, 'wb') as stream:
            stream.setparams((1,2,48000,0,'NONE','not compressed'))
            stream.writeframes(pcm)


def load_clip(directory, clip_id):
    record=json.loads((directory/(clip_id+'.json')).read_text())
    if record['reference_confirmed'] is not True:
        raise ValueError('Confirm the actual spoken reference before scoring')
    path=directory/(clip_id+'.wav')
    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=record['sha256']:
        raise ValueError('Raw recording hash changed')
    with wave.open(str(path),'rb') as stream:
        if stream.getparams()[:3]!=(1,2,48000) or stream.getnframes()!=record['frames']:
            raise ValueError('Unexpected recording format or sample count')
        pcm=stream.readframes(stream.getnframes())
    if not 0<len(pcm)<=48000*30*2:
        raise ValueError('Recording exceeds the finite test limit')
    return record,pcm


def record(directory, clip_id):
    from torque import Board,Frame
    from torque.audio import audio_capabilities
    from torque._audio_worker import Alsa,ROUTE
    from native_probe import RawCapture
    before=status();idle(before)
    if before['device']['retained_matrix'] is not None:
        raise RuntimeError('A retained drawing is present; recording cue was not started')
    split,prompt=CLIPS[clip_id]
    if any((directory/(clip_id+suffix)).exists() for suffix in ('.wav','.json','-preview.wav')):
        raise RuntimeError('This clip already exists; choose a new dataset for a retake')
    print('PHRASE: '+prompt,flush=True)
    print('WAITING_FOR_START: Enter begins the LED countdown; microphone is closed.',flush=True)
    if not select.select([sys.stdin],[],[],60)[0] or sys.stdin.readline()=='':
        raise RuntimeError('No start received; microphone remained closed')
    idle(status())
    source=next(s for s in audio_capabilities()['sources'] if s['accessible'])
    alsa=Alsa(source['card'],source['card_index']);alsa.idle()
    controls={n:alsa.get(n) for n,_ in ROUTE}
    pcm=bytearray()
    with Board() as board:
        def show(name):board.matrix.draw(Frame.from_rows(guide_rows(name)))
        with RawCapture('S16_LE',seconds=37) as mic:
            for _ in range(50):mic.read()
            hardware=(Path('/proc/asound')/f"card{source['card_index']}"/'pcm2c/sub0/hw_params').read_text()
            installed_controls={n:alsa.get(n)['value'] for n,_ in ROUTE}
            for tick in range(1500):
                if tick in (0,50,100):show(str(3-tick//50))
                if tick==150:
                    show('speak');print('SPEAK_NOW: hollow circle; 27 seconds.',flush=True)
                pcm.extend(mic.read())
        if controls!={n:alsa.get(n) for n,_ in ROUTE}:
            raise RuntimeError('Mixer restoration mismatch')
        show('working')
        raw=directory/(clip_id+'.wav')
        write_wav(raw,pcm)
        stats=signal_stats(s16_to_s32(pcm))
        gain=min(64.,.5/stats['peak']) if stats['peak'] else 1.
        preview=b''.join(struct.pack('<h',round(x*gain)) for x, in struct.iter_unpack('<h',pcm))
        write_wav(directory/(clip_id+'-preview.wav'),preview)
        info={'schema':1,'clip_id':clip_id,'split':split,'prompt':prompt,'reference':prompt,
              'reference_confirmed':False,'created_utc':datetime.now(timezone.utc).isoformat(),
              'frames':len(pcm)//2,'sample_rate':48000,'channels':1,'sample_width':2,
              'sha256':hashlib.sha256(raw.read_bytes()).hexdigest(),
              'capture':'hw S16_LE; original samples, no gain or filtering',
              'microphone':'M-1 headset; close to mouth','hardware':hardware,
              'routing_during_capture':installed_controls,'mixer_restored':True,
              'signal':stats,'preview_gain':gain,'preview_for_evaluation':False,
              'retention':'User requested reusable local recordings; private, outside repository',
              'baseline':{k:before[k] for k in ('release_id','epoch')},
              'mcu_boot':before['device']['snapshot']['boot_id']}
        (directory/(clip_id+'.json')).write_text(json.dumps(info,indent=2)+'\n')
        show('done');time.sleep(1)
    after=status()
    assert all(before[k]==after[k] for k in ('release_id','epoch','session_id'))
    assert before['device']['snapshot']['boot_id']==after['device']['snapshot']['boot_id']
    print(json.dumps({'saved':clip_id,'seconds':len(pcm)/96000,'sha256':info['sha256'],
                      'peak':stats['peak'],'preview_gain':gain,'microphone_closed':True}),flush=True)


def replay(directory, split):
    before=status();idle(before)
    results={}
    for clip_id,(kind,_) in CLIPS.items():
        if kind!=split:continue
        record,raw=load_clip(directory,clip_id)
        pcm=s16_to_s32(raw)
        peak=max(abs(x)/2147483648 for x, in struct.iter_unpack('<i',pcm))
        gain=min(64.,.5/peak) if peak else 1.
        with tempfile.TemporaryDirectory(prefix='torque-corpus-') as logs,ExitStack() as cleanup:
            for decoder in DECODERS:
                path=Path(logs)/decoder;path.mkdir()
                worker=Worker(path,decoder);cleanup.callback(worker.close)
                for level in (1.,gain):
                    result=compare(worker,pcm,gain=level)
                    key=f'{clip_id}/{decoder}/{level}'
                    results[key]=metadata(result,record['reference'])
                    print(json.dumps({'clip':clip_id,'decoder':decoder,'gain':level,
                        'transcript':result['text'],'score':results[key]['score']}),flush=True)
        del pcm,raw
    output=directory/('replay-'+split+'-'+time.strftime('%Y%m%dT%H%M%S')+'.json')
    output.write_text(json.dumps({'split':split,'results':results,'microphone_opened':False,
                     'transcripts_saved':False,'command_execution':False},indent=2)+'\n')
    print('RESULT: '+str(output),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('record','replay'))
    parser.add_argument('--dataset',required=True)
    parser.add_argument('--clip',choices=tuple(CLIPS))
    parser.add_argument('--split',choices=('tune','evaluation'),default='tune')
    args=parser.parse_args()
    os.umask(0o077)
    directory=root(args.dataset)
    directory.mkdir(parents=True,mode=0o700,exist_ok=True)
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    if args.action=='record':
        if not args.clip:parser.error('--clip is required when recording')
        record(directory,args.clip)
    else:replay(directory,args.split)


if __name__=='__main__':main()
