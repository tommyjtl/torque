"""Stored speech fixtures need exact format, integrity and confirmed references."""
import importlib.util
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT=Path(__file__).resolve().parents[1]/'projects/zipformer-cpu'


def load():
    names=('common','live','accuracy')
    previous={n:sys.modules.get(n) for n in names};old_path=list(sys.path)
    try:
        sys.path.insert(0,str(PROJECT))
        for n in names:sys.modules.pop(n,None)
        spec=importlib.util.spec_from_file_location('private_corpus',PROJECT/'corpus.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return module
    finally:
        sys.path[:]=old_path
        for n,value in previous.items():
            if value is None:sys.modules.pop(n,None)
            else:sys.modules[n]=value


class CorpusTests(unittest.TestCase):
    def test_fixture_requires_confirmation_and_unchanged_audio(self):
        module=load()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);audio=p/'tune-01.wav';record=p/'tune-01.json'
            raw=b'\x01\x00'*960;module.write_wav(audio,raw)
            info={'reference_confirmed':False,'frames':960,'sha256':hashlib.sha256(audio.read_bytes()).hexdigest()}
            record.write_text(json.dumps(info))
            with self.assertRaises(ValueError):module.load_clip(p,'tune-01')
            info['reference_confirmed']=True;record.write_text(json.dumps(info))
            self.assertEqual(module.load_clip(p,'tune-01')[1],raw)
            audio.write_bytes(audio.read_bytes()[:-1]+b'\x01')
            with self.assertRaises(ValueError):module.load_clip(p,'tune-01')

    def test_recording_will_not_overwrite_existing_audio(self):
        module=load()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.wav';module.write_wav(path,b'\0\0')
            with self.assertRaises(FileExistsError):module.write_wav(path,b'\1\0')

    def test_dataset_path_stays_private_and_rejects_traversal(self):
        module=load()
        self.assertEqual(module.root('20261031-m1-close').parent,Path.home()/'.local/share/torque-speech-eval')
        with self.assertRaises(ValueError):module.root('../../escape')
        self.assertEqual([v[0] for v in module.CLIPS.values()].count('evaluation'),1)


if __name__=='__main__':unittest.main()
