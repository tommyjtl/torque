"""Bounded capture, transcript preparation and explicit private recording export."""
from datetime import datetime,timezone
import hashlib
import json
import os
import time
from pathlib import Path
import uuid
import wave
from .preprocess import prepare,PRESETS
from .cues import SWEEP_SECONDS
from .levels import LevelWindow
from ..terminal import Spinner


def recording(mic,cues,seconds,stop_requested,details=None,*,progress=None):
    cues.show('preparing')
    # Drain startup samples, then retain the three quiet calibration seconds.
    for _ in range(50):mic.read()
    pcm=bytearray()
    for _ in range(150):pcm.extend(mic.read())
    cues.show('opening')
    for _ in range(round(SWEEP_SECONDS*50)):pcm.extend(mic.read())
    cues.wait_transition()
    cues.show('listening',f'Enter to finish; {seconds}-second limit')
    stop_reason='time-limit'
    spoken_blocks=0
    level=LevelWindow() if progress is not None else None
    last_update=time.monotonic()
    if progress is not None:progress({'elapsed':0.,'limit':seconds,'fraction':0.,'clipped':False})
    for _ in range(seconds*50):
        block=mic.read();pcm.extend(block)
        spoken_blocks+=1
        if level is not None:
            level.add(block)
            now=time.monotonic()
            if now-last_update>=.125:
                progress({'elapsed':spoken_blocks/50,'limit':seconds,**level.take()})
                last_update=now
        if stop_requested():
            stop_reason='enter'
            break
    # Keep a short real tail to include pending capture buffers/final phonemes.
    cues.show('closing')
    for _ in range(20):pcm.extend(mic.read())
    if details is not None:
        details.update(stop_reason=stop_reason,speaking_seconds=spoken_blocks/50,
                       calibration_seconds=3,opening_sweep_seconds=SWEEP_SECONDS,real_tail_seconds=.4)
    return bytes(pcm)


def recognized(pcm,rate,worker,cues,details=None,input_boost=3.,announce=True):
    spinner=Spinner('Recognizing speech')
    cues.show('processing',announce=not spinner.enabled)
    with spinner:
        selected,info=prepare(pcm,rate,PRESETS['peak-window'])
        if details is not None:details['processing']=info
        text=None if selected is None else worker.transcribe(selected,rate=rate,gain=info['gain'],input_boost=input_boost,details=details)
    if text is None:
        cues.show('empty','keep the microphone close and try again')
        return ''
    if text:
        if announce:print('\nTranscript: '+text+'\n',flush=True)
        cues.show('done','text only; no command was executed' if announce else 'review and edit before sending')
    else:cues.show('empty','the recognizer returned no text')
    return text


def private_json(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as stream:json.dump(data,stream,indent=2);stream.write('\n')


def save_recording(pcm,details,directory=None):
    """Explicit --save only; keep original PCM and metadata outside the repo."""
    parent=Path(directory) if directory is not None else Path.home()/'.local/share/torque-speech-eval/live'
    folder=parent/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
    folder.mkdir(mode=0o700,parents=True,exist_ok=False)
    path=folder/'recording.wav'
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as file:
        with wave.open(file,'wb') as stream:
            stream.setparams((1,2,48000,0,'NONE','not compressed'))
            stream.writeframes(pcm)
    details.update(schema=1,sample_rate=48000,channels=1,sample_width=2,frames=len(pcm)//2,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),reference=None,reference_confirmed=False,
        recording_saved=True,transcript_saved=False,capture='native hw S16_LE',
        source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    private_json(folder/'metadata.json',details)
    return path


def read_wav(path):
    with wave.open(str(path),'rb') as stream:
        if stream.getnchannels()!=1 or stream.getsampwidth()!=2 or stream.getframerate() not in (16000,48000):
            raise ValueError('Replay needs mono 16-bit WAV at 16 or 48 kHz')
        rate=stream.getframerate()
        if not 3*rate<=stream.getnframes()<=30*rate:
            raise ValueError('Replay needs 3..30 seconds including three quiet calibration seconds')
        return stream.readframes(stream.getnframes()),rate
