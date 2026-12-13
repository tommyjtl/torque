# Recognizer input boost experiment

**Date:** 2026-10-31, America/Los_Angeles

**Result:** Increasing the signal delivered to STT after normalization improved
the saved private recordings. The example now defaults to 3× extra input boost
with a soft peak limiter; `--input-boost 1` restores the previous level. This is
an experimental improvement on reused development/regression data, not general
conversational accuracy acceptance.

The user suspected that the recognizer still received insufficient volume.
The earlier 2×/3× WAV copies were compensated by peak normalization, so they
did not actually test that hypothesis. This round held the source audio,
selected window, model, greedy decoder and final tail fixed, and changed the
normalized samples sent to the native worker. No microphone was opened.

## Actual input level comparison

The source was the privately saved `20261031T233234Z-2244488e` recording. The
participant supplied the six-word reference, which was saved in its private
metadata with confirmation. No reference text was sent to the recognizer.

| Condition | Model input peak | Model input RMS | First word / outcome | Hard-clipped samples |
| --- | --- | --- | --- | --- |
| Unamplified recording | −37.07 dBFS | −54.01 dBFS | No text | 0 |
| Half the previous normalized level | −12.04 dBFS | −28.98 dBFS | `HALLO`; remaining words correct | 0 |
| Previous normalized level | −6.02 dBFS | −22.96 dBFS | `HULLO`; remaining words correct | 0 |
| 1.5× previous level | −2.50 dBFS | −19.44 dBFS | `HULLO`; remaining words correct | 0 |
| 1.98× previous level | −0.09 dBFS | −17.02 dBFS | `HULLO`; remaining words correct | 0 |
| 3× previous level with hard limiting | 0 dBFS | −13.54 dBFS | Exact reference, including `HELLO` | 569 / 146,880 (0.387%) |

The last result supports an amplitude effect on this utterance, but also
introduced clipping. A soft-limited candidate was therefore compared against
the previous input on all four saved private clips and six public fixtures.

## Soft limiter and regression comparison

Multiply the normalized sample by the selected boost. Preserve values through
an absolute amplitude of 0.8. Above that knee, use
`sign(x) * (0.8 + 0.19 * tanh((abs(x) - 0.8) / 0.19))`.
This smoothly compresses larger peaks below 0.99 full scale. It deliberately
changes those peaks; absence of hard clipping is not absence of waveform
distortion. At boost 1, pass samples through unchanged.

| Dataset | Previous level | 3× with soft limiting |
| --- | --- | --- |
| Four private clips, 46 reference words | 2 word errors | 0 word errors |
| Six public clips, 136 reference words | 3 word errors | 3 word errors |

The private candidate corrected both `HULLO` and `turned` without changing
the two already exact recordings. All four matched their confirmed references.
On the public set, `the count` became `they count`, while `sceptical` became
`skeptical`; the aggregate error count was unchanged. The public tradeoff is
retained in the record, not hidden by spelling normalization.

No candidate sample hit a hard clipping limit. Its largest peak was about
0.98976. Some peaks were compressed, and background noise was amplified along
with speech. This processing cannot recover information lost at capture or
improve the original signal-to-noise ratio. All test clips are now development
or regression examples; no fresh held-out result is claimed.

## Example behavior and validation

`torque example speech-recognition` now uses the 3× boost. Values from 1 to 3
are accepted through `--input-boost`; 1 is the previous behavior. The extra
gain is applied after the selected peak normalization so it is not cancelled
by that normalization step. The model, native executable, capture format,
quiet calibration, window and decoder remain unchanged.

`--save` still preserves original capture PCM. Metadata records the requested
boost, total linear gain before peak limiting, actual recognizer peak/RMS and
number of peak-compressed samples. The waveform-inspection utility reads those
fields when present, while preserving interpretation of older recordings.

All 418 Python tests passed, with two optional skips. New coverage verifies
that boost changes actual model input after normalization, bounds larger peaks,
preserves the previous waveform at boost 1 and rejects invalid boost values.
The staged and installed examples reproduced `HELLO` with the new default.
Installed replay at `--input-boost 1` provides the earlier level for comparison.

The normal-account examples-only updater committed transaction
`c74b1903920a4a72bae37c3afbd872df`, from release `0.2.0-737f49ddb600` to
`0.2.0-2b52328fbd0a`. The reviewed source changes only the example README,
main program and speech adapter. Daemon epoch became
`f127167038fa427da98cc9d8611d6805`; MCU boot `197538155`, service configuration,
settings and Arduino boot default were preserved. No firmware upload or live
microphone test was performed in this round.

Private receipts are `level-probe-20261031T235144.json` next to the latest live
recording and `level-suite-20261031T235432.json` under
`~/.local/share/torque-speech-eval/`, copied to the Mac. Source is in
`projects/zipformer-cpu/level_probe.py` and `level_suite.py`. Original audio is
unchanged. See the [example guide](../../examples/08-speech-recognition/README.md)
and [previous policy study](2026-10-31-offline-speech-policy-selection.md).
