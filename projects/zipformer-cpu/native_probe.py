"""Isolated ALSA format diagnostic retaining the SDK helper's lease and rollback."""
import json
from pathlib import Path
import signal
import struct
import subprocess
import sys
import time
from torque.audio import Microphone, audio_capabilities
from torque.runtime import pinned_python, process_lease


class RawCapture:
    """Raw format-labelled bytes, deliberately not AudioChunk's S32 contract."""
    def __init__(self, fmt, prefix='hw', seconds=5):
        if fmt not in ('S16_LE','S24_LE','S32_LE') or prefix not in ('hw','plughw'):
            raise ValueError('Unsupported diagnostic capture')
        self.fmt,self.prefix,self.seconds=fmt,prefix,seconds
        self.control=Microphone(seconds=seconds)

    def __enter__(self):
        caps=audio_capabilities()
        if not caps['available']:raise RuntimeError(caps['reason'])
        self.source=next(s for s in caps['sources'] if s['accessible'])
        command=[pinned_python(),str(Path(__file__).resolve()),'--helper',self.fmt,self.prefix,
                 '--card',self.source['card'],'--seconds',str(self.seconds)]
        with process_lease(live=True) as descriptors:
            self.control.process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,bufsize=0,start_new_session=True,pass_fds=descriptors)
        try:
            header=bytearray();deadline=time.monotonic()+10
            while not header.endswith(b'\n'):
                data=self.control._receive(1,deadline)
                if not data or len(header)>4096:
                    self.control.close();raise RuntimeError('Native capture failed before readiness')
                header.extend(data)
            expected={'ready':True,'sample_rate':48000,'channels':1,'format':self.fmt}
            if json.loads(header)!=expected:raise RuntimeError('Unexpected diagnostic header')
            return self
        except BaseException:
            self.control.close();raise

    def read(self,frames=960):
        data=bytearray();size=frames*(2 if self.fmt=='S16_LE' else 4)
        deadline=time.monotonic()+3
        while len(data)<size:
            chunk=self.control._receive(size-len(data),deadline)
            if not chunk:raise RuntimeError('Native capture ended early')
            data.extend(chunk)
        return bytes(data)

    def __exit__(self,*_):self.control.close()


def helper():
    from torque import _audio_worker as worker
    fmt,prefix=sys.argv[2:4]
    if fmt not in ('S16_LE','S24_LE','S32_LE') or prefix not in ('hw','plughw'):
        raise ValueError('Unsupported diagnostic capture')
    worker.FORMAT=fmt
    def capture(self,seconds,diagnostic):
        return subprocess.Popen(['arecord','-q','--fatal-errors','-D',
            f'{prefix}:CARD={self.card},DEV=2','-t','raw','-f',fmt,'-c','1','-r','48000',
            '--period-size=1200','--buffer-size=4800','-d',str(seconds)],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=diagnostic,bufsize=0)
    worker.Alsa.capture=capture
    return worker.main(sys.argv[4:])


def main():
    from accuracy import idle,status
    from torque._audio_worker import Alsa,ROUTE
    idle(status())
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    source=next(s for s in audio_capabilities()['sources'] if s['accessible'])
    alsa=Alsa(source['card'],source['card_index']);alsa.idle()
    before={n:alsa.get(n) for n,_ in ROUTE}
    for prefix,fmt in (('plughw','S32_LE'),('hw','S24_LE'),('hw','S32_LE'),('hw','S16_LE')):
        print('PROBING: '+prefix+' '+fmt,flush=True)
        try:
            with RawCapture(fmt,prefix) as capture:
                for _ in range(50):capture.read()
                hw=(Path('/proc/asound')/f"card{source['card_index']}"/'pcm2c/sub0/hw_params').read_text()
                pcm=b''.join(capture.read() for _ in range(100))
            width=2 if fmt=='S16_LE' else 4
            words=[x for x, in struct.iter_unpack('<H' if width==2 else '<I',pcm)]
            aggregate=0
            for x in words:aggregate|=x
            low=(aggregate&-aggregate).bit_length()-1 if aggregate else width*8
            record={'request':prefix+' '+fmt,'hardware':hw,'distinct_values':len(set(words)),
                'low_zero_bits':low,'distinct_values_per_byte':[len(set(pcm[i::width])) for i in range(width)]}
            if width==4:
                record['noncanonical_s24_fraction']=sum((x>>24)!=(255 if x&0x800000 else 0) for x in words)/len(words)
            print(json.dumps(record),flush=True)
            del pcm,words
        except RuntimeError as error:
            print(json.dumps({'request':prefix+' '+fmt,'error':str(error)}),flush=True)
        assert before=={n:alsa.get(n) for n,_ in ROUTE},'Mixer restoration mismatch'
    print('MICROPHONE_CLOSED: all routes restored; no audio saved.',flush=True)


if __name__=='__main__':
    if sys.argv[1:2]==['--helper']:raise SystemExit(helper())
    main()
