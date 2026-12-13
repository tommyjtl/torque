"""Finite same-audio decoder comparison; speech stays in RAM and is never executed."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import select
import signal
import struct
import sys
import tempfile
import time

from common import read_wav, score
from live import ROOT, Worker

RATE = 48000
BLOCK = 960
DECODERS = ('greedy_search', 'modified_beam_search')
PHRASES = {
    'sequence': 'Show the heart animation and then turn all the lights off',
    'numbers': 'Set the brightness to three and draw a square in the center',
    'conversation': 'I would like to try the microphone again before we change anything',
}


def signal_stats(pcm):
    values = [x / 2147483648 for x, in struct.iter_unpack('<i', pcm)]
    if not values:
        raise ValueError('No complete samples')
    mean = sum(values) / len(values)
    return {'frames': len(values), 'seconds': len(values) / RATE,
            'rms': (sum(x*x for x in values) / len(values))**.5,
            'mean': mean, 'ac_rms': (sum((x-mean)**2 for x in values) / len(values))**.5,
            'peak': max(abs(x) for x in values),
            'clipped_fraction': sum(abs(x) >= .99999 for x in values) / len(values)}


def compare(worker, pcm, *, rate=RATE, gain=1.0, tail_seconds=2.0):
    """Keep all segments; report first-endpoint output separately from full output."""
    if not pcm or len(pcm) % 4:
        raise ValueError('Expected complete S32_LE PCM samples')
    if rate not in (16000, 48000) or not 0 < gain <= 64:
        raise ValueError('Unsupported input format or gain')
    if len(pcm)//4 > rate*30:
        raise ValueError('At most 30 seconds of recorded input')
    if not isinstance(tail_seconds,(int,float)) or not 0 <= tail_seconds <= 3:
        raise ValueError('Tail must be between zero and three seconds')
    if any(abs(x/2147483648*gain)>1 for x, in struct.iter_unpack('<i',pcm)):
        raise ValueError('Requested replay gain would clip')
    worker.call('begin', rate=rate)
    first = None
    block = rate//50
    started = time.monotonic()
    # Bounded synthetic silence drains the finite utterance. This is a
    # replay/correctness check, not a measured natural speech-end latency.
    source = pcm + bytes(round(rate*tail_seconds)*4)
    for offset in range(0, len(source), block*4):
        samples = [gain*x/2147483648 for x, in struct.iter_unpack('<i', source[offset:offset+block*4])]
        state = worker.call('audio', samples=samples)
        if first is None and state['natural_final_proven']:
            first = {'at_audio_seconds': state['input_frames']/rate, 'text': state['text']}
    state = worker.call('finish')
    return {'text': state['text'].strip(), 'first_endpoint': first,
            'segments': state['segments'], 'pending_text': state['pending_text'],
            'natural_final_proven': state['natural_final_proven'],
            'processing_seconds': state['processing_seconds'],
            'replay_wall_seconds': time.monotonic()-started,
            'maximum_processing_call_seconds': state['maximum_processing_call_seconds'],
            'peak_rss_kib': state['peak_rss_kib'], 'gain': gain,
            'synthetic_tail_seconds':tail_seconds,
            'source_sha256': hashlib.sha256(pcm).hexdigest()}


def metadata(result, reference):
    """Do not persist microphone transcript/reference text in result files."""
    clean = {k:v for k,v in result.items() if k not in ('text', 'first_endpoint')}
    clean['score'] = score(reference, result['text'])
    first = result['first_endpoint']
    clean['first_endpoint'] = None if first is None else {
        'at_audio_seconds': first['at_audio_seconds'], 'score': score(reference, first['text'])}
    return clean


def s16_to_s32(pcm):
    return b''.join(struct.pack('<i',x*65536) for x, in struct.iter_unpack('<h',pcm))


def record(capture_format='sdk-s32'):
    from torque.audio import Microphone, audio_capabilities
    from torque._audio_worker import Alsa, ROUTE
    caps = audio_capabilities()
    if not caps['available']:
        raise RuntimeError(caps['reason'])
    source = next(s for s in caps['sources'] if s['accessible'])
    alsa = Alsa(source['card'], source['card_index'])
    alsa.idle()
    before = {name:alsa.get(name) for name,_ in ROUTE}
    print('CAPTURE_STARTING: quiet countdown, then a fixed 27-second speaking window.', flush=True)
    pcm = bytearray()
    longest_read = 0
    if capture_format == 'native-s16':
        from native_probe import RawCapture
        microphone = RawCapture('S16_LE', seconds=37)
    else:
        microphone = Microphone(card=source['card'], seconds=37)
    with microphone as mic:
        def read():
            if capture_format == 'native-s16':
                return s16_to_s32(mic.read(frames=BLOCK))
            chunk=mic.read(frames=BLOCK,latest=False)
            if chunk is None or chunk.frames != BLOCK:
                raise RuntimeError('Capture ended before the full recording window')
            return chunk.pcm
        # Settle the analog path without interpreting startup transients.
        for _ in range(50):
            read()
        hardware=(Path('/proc/asound')/f"card{source['card_index']}"/'pcm2c/sub0/hw_params').read_text()
        for tick in range(30*50):
            if tick in (0,50,100):
                print('QUIET_COUNTDOWN: '+str(3-tick//50), flush=True)
            if tick == 150:
                print('SPEAK_NOW: 27 seconds. Say the supplied phrase once, naturally.', flush=True)
            start = time.monotonic()
            chunk = read()
            longest_read = max(longest_read, time.monotonic()-start)
            pcm.extend(chunk)
        print('RECORDING_COMPLETE: closing microphone.', flush=True)
    restored = before == {name:alsa.get(name) for name,_ in ROUTE}
    if not restored:
        raise RuntimeError('Mixer restoration mismatch')
    print('MICROPHONE_CLOSED: comparing the same recording locally.', flush=True)
    return bytes(pcm), {'mixer_restored': restored, 'longest_read_seconds': longest_read,
                        'capture_format':capture_format,'hardware':hardware,
                        'per_second_rms':[signal_stats(pcm[i*RATE*4:(i+1)*RATE*4])['rms'] for i in range(30)],
                        'quiet_countdown': signal_stats(pcm[:3*RATE*4]),
                        'speaking_window': signal_stats(pcm[3*RATE*4:])}


def status():
    from torque.protocol import Connection
    with Connection() as connection:
        return connection.request('status')


def idle(state):
    if state['active'] or state['pending'] or state['maintenance'] or state['device']['owner']:
        raise RuntimeError('Torque is busy; existing work was not cancelled')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('selftest','live'))
    parser.add_argument('--phrase', choices=tuple(PHRASES), default='sequence')
    parser.add_argument('--attenuated', action='store_true', help='Also replay at quarter amplitude')
    parser.add_argument('--capture-format', choices=('sdk-s32','native-s16'), default='sdk-s32')
    parser.add_argument('--normalize',action='store_true',help='Also compare bounded peak normalization after capture')
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    before = status(); idle(before)
    output = ROOT/'results'/(time.strftime('%Y%m%dT%H%M%S')+'-accuracy-'+args.mode)
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    summary = {'mode':args.mode, 'audio_saved':False, 'transcript_saved':False,
               'command_execution':False, 'execution_device':'cpu', 'results':{}}
    with tempfile.TemporaryDirectory(prefix='torque-accuracy-') as logs, ExitStack() as cleanup:
        workers = {}
        for decoder in DECODERS:
            directory = Path(logs)/decoder; directory.mkdir()
            workers[decoder] = Worker(directory, decoder)
            cleanup.callback(workers[decoder].close)
        if args.mode == 'selftest':
            clip = json.loads((ROOT/'fixtures.json').read_text())['clips'][0]
            raw = read_wav(ROOT/clip['path'], clip['sha256'])
            pcm = s16_to_s32(raw)
            rate = 16000; reference = clip['reference']
        else:
            print('PHRASE: '+PHRASES[args.phrase], flush=True)
            print('WAITING_FOR_START: press Enter within 45 seconds to start capture.', flush=True)
            if not select.select([sys.stdin],[],[],45)[0] or sys.stdin.readline() == '':
                raise RuntimeError('Start was not received; microphone remained closed')
            idle(status())
            pcm, capture = record(args.capture_format); rate = RATE; reference = PHRASES[args.phrase]
            summary.update(phrase_id=args.phrase, capture=capture, reference_confirmed=False)
        for decoder, worker in workers.items():
            gains=[1.0,.25] if args.attenuated else [1.0]
            if args.normalize:
                peak=max(abs(x)/2147483648 for x, in struct.iter_unpack('<i',pcm))
                gains.append(min(64.,.5/peak) if peak else 1.)
            for gain in gains:
                result = compare(worker, pcm, rate=rate, gain=gain)
                key = decoder+'-gain-'+str(gain)
                print(json.dumps({'decoder':decoder, 'gain':gain, 'transcript':result['text'],
                                  'first_endpoint':result['first_endpoint'],
                                  'score':score(reference,result['text'])}), flush=True)
                summary['results'][key] = metadata(result,reference)
        del pcm
    after = status()
    assert all(before[k] == after[k] for k in ('release_id','epoch','session_id'))
    assert before['device']['snapshot']['boot_id'] == after['device']['snapshot']['boot_id']
    assert before['device']['retained_matrix'] == after['device']['retained_matrix']
    summary.update(runtime_preserved=True, firmware_boot_preserved=True, display_intent_preserved=True,
                   reference_speech_end_latency=None, completed=True)
    (output/'metrics.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('RESULT_DIRECTORY: '+str(output), flush=True)
    if args.mode == 'selftest' and not all(r['score']['exact'] and r['natural_final_proven'] for r in summary['results'].values()):
        raise RuntimeError('Known-file reference check failed; comparison metrics preserved')


if __name__ == '__main__':
    main()
