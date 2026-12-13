"""Small fixed PCM experiment policies; never inspect transcripts or references."""
import math
import struct

PRESETS={
    'peak-full':{'gain':'peak','trim':False,'tail_seconds':2.0},
    'fixed-full':{'gain':'fixed','trim':False,'tail_seconds':2.0},
    'peak-window':{'gain':'peak','trim':True,'tail_seconds':.6},
    'fixed-window':{'gain':'fixed','trim':True,'tail_seconds':.6},
}


def prepare(raw,rate,config):
    if rate not in (16000,48000) or not raw or len(raw)%2 or len(raw)>rate*30*2:
        raise ValueError('Expected finite mono S16 audio')
    if config not in PRESETS.values():
        raise ValueError('Unknown experiment policy')
    samples=[x/32768 for x, in struct.iter_unpack('<h',raw)]
    block=rate//50
    rms=[math.sqrt(sum(v*v for v in samples[i:i+block])/len(samples[i:i+block]))
         for i in range(0,len(samples),block)]
    # The private recordings have a deliberately quiet three-second prefix.
    # Public fixture tests prepend that prefix explicitly. Do not assume this
    # calibration is valid for arbitrary files or a continuously open mic.
    quiet=sorted(rms[:min(150,len(rms))])
    floor=quiet[len(quiet)//2]
    threshold=max(.0005,4*floor,.05*max(rms))
    active=[i for i,value in enumerate(rms) if value>threshold]
    # A single short transient is not enough to declare a usable recording.
    stable=set()
    for i in range(2,len(active)):
        if active[i]-active[i-2]==2:stable.update(active[i-2:i+1])
    info={'noise_rms':floor,'energy_threshold':threshold,'signal_present':bool(stable),
          'input_seconds':len(samples)/rate,'first_frame':0,'last_frame':len(samples)}
    if not stable:return None,info
    if config['trim']:
        start=max(0,min(stable)*block-round(.4*rate))
        stop=min(len(samples),(max(stable)+1)*block+round(.8*rate))
    else:start,stop=0,len(samples)
    peak=max(abs(x) for x in samples[start:stop])
    gain=min(64.,.5/peak) if config['gain']=='peak' else min(32.,.95/peak)
    info.update(first_frame=start,last_frame=stop,retained_seconds=(stop-start)/rate,
                peak=peak,gain=gain,predicted_peak=peak*gain)
    return raw[start*2:stop*2],info
