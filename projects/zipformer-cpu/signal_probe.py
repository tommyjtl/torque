"""Brief in-memory capture diagnostics; prints aggregate format evidence only."""
import json
from pathlib import Path
import struct
from torque.audio import Microphone, audio_capabilities
from torque._audio_worker import Alsa, ROUTE
from accuracy import signal_stats, status, idle


def main():
    idle(status())
    caps=audio_capabilities()
    source=next(s for s in caps['sources'] if s['accessible'])
    alsa=Alsa(source['card'],source['card_index']);alsa.idle()
    controls={n:alsa.get(n) for n,_ in ROUTE}
    pcm=bytearray()
    print('CAPTURE_STARTING: four seconds; no spoken phrase needed.',flush=True)
    with Microphone(card=source['card'],seconds=5) as mic:
        for _ in range(50): mic.read(frames=960,latest=False)
        hw=(Path('/proc/asound')/f"card{source['card_index']}"/'pcm2c/sub0/hw_params').read_text()
        for _ in range(150):
            chunk=mic.read(frames=960,latest=False)
            if chunk is None:raise RuntimeError('Capture ended early')
            pcm.extend(chunk.pcm)
    assert controls=={n:alsa.get(n) for n,_ in ROUTE}
    words=[x for x, in struct.iter_unpack('<I',pcm)]
    aggregate=0
    for x in words: aggregate|=x
    zeros=(aggregate&-aggregate).bit_length()-1 if aggregate else 32
    print(json.dumps({'hardware_params':hw,'sample_count':len(words),'distinct_values':len(set(words)),
       'low_zero_bits':zeros,'zero_fraction':words.count(0)/len(words),
       'distinct_values_per_byte':[len(set(pcm[i::4])) for i in range(4)],
       'signal':signal_stats(pcm),'mixer_restored':True,'audio_saved':False}),flush=True)


if __name__=='__main__':main()
