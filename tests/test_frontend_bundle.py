"""A frontend bundle cannot smuggle dependency changes past ordinary updates."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'packages/session/src'),str(ROOT/'packages/device/src')]
from torque import frontend_bundle as bundle


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.wheel=self.root/'frontend.whl'
        self.wheel.write_bytes(b'reviewed fixture')
        self.pins={'frontend.whl':('prompt-toolkit==3.0.53',hashlib.sha256(self.wheel.read_bytes()).hexdigest())}
        self.old=['unoq-control==0.4.0'];self.new=[*self.old,'prompt-toolkit==3.0.53']

    def test_only_exact_additions_and_reviewed_hashes_are_accepted(self):
        with patch.object(bundle,'WHEELS',self.pins):
            self.assertEqual(bundle.validate(self.root,self.old,self.new),self.root)
            for requirements in (['unoq-control==0.5.0','prompt-toolkit==3.0.53'],
                                 ['prompt-toolkit==3.0.53'],self.new+['unreviewed==1']):
                with self.assertRaisesRegex(RuntimeError,'only the two pinned'):
                    bundle.validate(self.root,self.old,requirements)
            self.wheel.write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError,'hash'):
                bundle.validate(self.root,self.old,self.new)

    def test_links_and_existing_conflicting_versions_are_rejected(self):
        target=self.root/'original';self.wheel.rename(target);self.wheel.symlink_to(target)
        with patch.object(bundle,'WHEELS',self.pins):
            with self.assertRaisesRegex(RuntimeError,'regular-file'):
                bundle.validate(self.root,self.old,self.new)
            with self.assertRaisesRegex(RuntimeError,'differs from reviewed pin'):
                bundle.validate(self.root,[*self.old,'prompt-toolkit==3.0.52'],self.new)
