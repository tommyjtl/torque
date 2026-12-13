"""Energy windows preserve internal pauses and never infer reference words."""
import importlib.util
from pathlib import Path
import struct
import unittest

PATH=Path(__file__).resolve().parents[1]/'projects/zipformer-cpu/preprocess.py'
spec=importlib.util.spec_from_file_location('speech_preprocess',PATH)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class PreprocessTests(unittest.TestCase):
    def test_window_keeps_internal_silence_and_pads_both_ends(self):
        rate=16000
        raw=bytes(rate*4*2)+struct.pack('<h',1000)*rate+bytes(rate*2*2)+struct.pack('<h',900)*rate+bytes(rate*4*2)
        out,info=module.prepare(raw,rate,module.PRESETS['peak-window'])
        self.assertEqual(info['first_frame'],round(3.6*rate))
        self.assertEqual(info['last_frame'],round(8.8*rate))
        self.assertEqual(out,raw[info['first_frame']*2:info['last_frame']*2])
        self.assertLessEqual(info['predicted_peak'],.5)

    def test_silence_constant_noise_and_isolated_click_are_not_amplified(self):
        rate=16000
        for raw in (bytes(rate*6*2),struct.pack('<h',4)*rate*6,
                    bytes(rate*3*2)+struct.pack('<h',1000)*(rate//50)+bytes(rate*3*2)):
            for policy in module.PRESETS.values():
                out,info=module.prepare(raw,rate,policy)
                self.assertIsNone(out);self.assertFalse(info['signal_present'])

    def test_full_policy_preserves_samples_and_fixed_gain_has_a_peak_ceiling(self):
        rate=16000;raw=bytes(rate*3*2)+struct.pack('<h',30000)*rate
        out,info=module.prepare(raw,rate,module.PRESETS['fixed-full'])
        self.assertEqual(out,raw)
        self.assertLessEqual(info['predicted_peak'],.9500000001)

    def test_invalid_or_unbounded_input_is_rejected(self):
        for raw in (b'',b'1',bytes(16000*31*2)):
            with self.assertRaises(ValueError):module.prepare(raw,16000,module.PRESETS['peak-full'])


if __name__=='__main__':unittest.main()
