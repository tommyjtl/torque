"""Example-local native S16 capture with the existing helper's rollback/leases."""
import json
from pathlib import Path
import subprocess
import sys
import time


class Capture:
    def __init__(self,seconds):
        from torque.audio import Microphone
        self.seconds=seconds;self.control=Microphone(seconds=seconds)

    def __enter__(self):
        from torque.audio import audio_capabilities
        from torque.runtime import pinned_python,process_lease
        capabilities=audio_capabilities()
        if not capabilities['available']:raise RuntimeError(capabilities['reason'])
        source=next(s for s in capabilities['sources'] if s['accessible'])
        command=[pinned_python(),str(Path(__file__).resolve()),'--card',source['card'],'--seconds',str(self.seconds)]
        with process_lease(live=True) as descriptors:
            self.control.process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,bufsize=0,start_new_session=True,pass_fds=descriptors)
        try:
            header=bytearray();deadline=time.monotonic()+10
            while not header.endswith(b'\n'):
                data=self.control._receive(1,deadline)
                if not data or len(header)>4096:
                    self.control.close();raise RuntimeError('Microphone ended before readiness')
                header.extend(data)
            expected={'ready':True,'sample_rate':48000,'channels':1,'format':'S16_LE'}
            if json.loads(header)!=expected:raise RuntimeError('Unexpected microphone format')
            return self
        except BaseException:self.control.close();raise

    def read(self):
        data=bytearray();deadline=time.monotonic()+3
        while len(data)<1920:
            chunk=self.control._receive(1920-len(data),deadline)
            if not chunk:raise RuntimeError('Microphone ended before the recording finished')
            data.extend(chunk)
        return bytes(data)

    def __exit__(self,*_):self.control.close()


def helper():
    # This substitution is confined to this child. The installed capture API
    # stays unchanged while the native S16 path remains experimental.
    from torque import _audio_worker as worker
    worker.FORMAT='S16_LE'
    def capture(self,seconds,diagnostic):
        return subprocess.Popen(['arecord','-q','--fatal-errors','-D',f'hw:CARD={self.card},DEV=2',
            '-t','raw','-f','S16_LE','-c','1','-r','48000','--period-size=1200','--buffer-size=4800',
            '-d',str(seconds)],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=diagnostic,bufsize=0)
    worker.Alsa.capture=capture
    return worker.main(sys.argv[1:])


if __name__=='__main__':raise SystemExit(helper())
