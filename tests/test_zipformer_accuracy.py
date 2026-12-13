"""Same-audio comparisons must retain later segments and exclude saved text."""
import importlib.util
from pathlib import Path
import struct
import sys
import unittest

PROJECT = Path(__file__).resolve().parents[1]/'projects/zipformer-cpu'


def load():
    previous = {name:sys.modules.get(name) for name in ('common','live')}
    old_path = list(sys.path)
    try:
        sys.path.insert(0,str(PROJECT))
        for name in previous:
            sys.modules.pop(name,None)
        spec = importlib.util.spec_from_file_location('accuracy_experiment',PROJECT/'accuracy.py')
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        return module
    finally:
        sys.path[:] = old_path
        for name,value in previous.items():
            if value is None: sys.modules.pop(name,None)
            else: sys.modules[name] = value


class Worker:
    def __init__(self): self.frames=0; self.requests=[]
    def call(self,op,**values):
        self.requests.append((op,values))
        if op == 'begin': return {}
        if op == 'audio': self.frames+=len(values['samples'])
        return {'text':'first' if self.frames<=960 else 'first second',
                'natural_final_proven':True, 'input_frames':self.frames,
                'segments':1 if self.frames<=960 else 2,'pending_text':False,
                'processing_seconds':.01,'maximum_processing_call_seconds':.01,'peak_rss_kib':100}


class AccuracyTests(unittest.TestCase):
    def test_s16_conversion_preserves_sign_and_full_scale(self):
        module=load(); values=(-32768,-100,-1,0,1,100,32767)
        output=module.s16_to_s32(struct.pack('<7h',*values))
        self.assertEqual(struct.unpack('<7i',output),tuple(x*65536 for x in values))

    def test_complete_recording_survives_first_endpoint_and_replays_identically(self):
        module=load(); pcm=struct.pack('<i',123456)*1920
        a,b=Worker(),Worker()
        result=module.compare(a,pcm); other=module.compare(b,pcm)
        self.assertEqual(result['first_endpoint']['text'],'first')
        self.assertEqual(result['text'],'first second')
        self.assertEqual(a.frames,1920+2*48000)
        self.assertEqual(a.requests,b.requests)
        self.assertEqual(result['source_sha256'],other['source_sha256'])

    def test_saved_metadata_excludes_transcript_and_reference(self):
        module=load(); result=module.compare(Worker(),bytes(1920*4))
        saved=module.metadata(result,'first second')
        self.assertNotIn('text',saved)
        self.assertNotIn('text',saved['first_endpoint'])
        self.assertNotIn('reference',saved)
        self.assertTrue(saved['score']['exact'])
        self.assertEqual(saved['first_endpoint']['score']['deletions'],1)

    def test_signal_statistics_expose_dc_and_clipping(self):
        module=load()
        result=module.signal_stats(struct.pack('<ii',2147483647,2147483647))
        self.assertEqual(result['clipped_fraction'],1)
        self.assertEqual(result['ac_rms'],0)
        self.assertGreater(result['mean'],.99)

    def test_rejects_incomplete_or_overlong_audio_before_worker(self):
        module=load(); worker=Worker()
        for pcm in (b'',b'\0',bytes(48000*31*4)):
            with self.assertRaises(ValueError): module.compare(worker,pcm)
        self.assertEqual(worker.requests,[])

    def test_gain_preserves_same_audio_and_rejects_clipping(self):
        module=load(); pcm=struct.pack('<i',65536)*960
        a,b=Worker(),Worker()
        original=module.compare(a,pcm); louder=module.compare(b,pcm,gain=32)
        self.assertEqual(original['source_sha256'],louder['source_sha256'])
        self.assertEqual(b.requests[1][1]['samples'][0],32*a.requests[1][1]['samples'][0])
        with self.assertRaises(ValueError):module.compare(Worker(),struct.pack('<i',2147483647),gain=2)


if __name__=='__main__': unittest.main()
