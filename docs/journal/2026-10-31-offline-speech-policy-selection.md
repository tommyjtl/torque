# Offline speech processing candidate

**Date:** 2026-10-31, America/Los_Angeles

**Result:** A frozen CPU speech-processing candidate recognized all 15 words
in the reserved private recording. It retained the baseline's total of three
literal word errors across six public recordings and more than halved batch
replay time on the two private tuning clips. This is a promising experimental
configuration, not live voice-mode acceptance.

The user authorized continued experiments using the saved recordings. All
work in this round was offline. No microphone was opened, no recognized command
was executed, and no model weights, native inference libraries or installed
runtime were changed.

## Predeclared comparison

The plan was saved as `policy-study-plan-001.json` in the private dataset before
new recognition runs. Use `tune-01` and `tune-02` for selection; keep `eval-01`
unrecognized until a candidate is frozen. Select by tuning word errors, then
decoding cost, with the existing baseline preferred on a tie. Require no increase
in aggregate literal errors on the six public fixtures before evaluation.

Four policies used the same greedy CPU decoder and original private WAVs:

| Policy | Gain | Outer quiet audio | Synthetic final tail |
| --- | --- | --- | --- |
| `peak-full` | Peak target 0.5, cap 64× | Retain the full recording | 2.0 s |
| `fixed-full` | 32×, reduced if necessary to keep peak at most 0.95 | Retain the full recording | 2.0 s |
| `peak-window` | Peak target 0.5, cap 64× | Keep a padded energy window | 0.6 s |
| `fixed-window` | 32×, reduced if necessary to keep peak at most 0.95 | Keep a padded energy window | 0.6 s |

The window uses 20 ms RMS blocks. Its threshold is the maximum of 0.0005,
four times median RMS during the deliberately quiet three-second prefix, and
five percent of the largest block RMS. Require three consecutive active blocks;
retain 0.4 seconds before the first stable activity and 0.8 seconds after the
last. Internal pauses are retained exactly. A recording without stable activity
is rejected before gain or recognition. No transcript/reference determines
gain, window boundaries or recognition output.

This is an energy-based recording filter, not a semantic speech detector or
automatic conversational endpoint. Both gain policies inspect the complete
recording. The quiet-prefix assumption must not be silently applied to arbitrary
audio or a continuously open microphone. Public tests explicitly prepend three
seconds of silence to provide the same calibration contract.

## Tuning and public regression results

| Policy | Private tuning errors / 25 words | Private replay wall time | Decoder processing time | Public errors / 136 words |
| --- | --- | --- | --- | --- |
| `peak-full` | 1 | 46.93 s | 17.80 s | 3 |
| `fixed-full` | 1 | 43.42 s | 18.02 s | Not evaluated |
| `peak-window` | 1 | 20.83 s | 7.84 s | 3 |
| `fixed-window` | 0 | 18.16 s | 7.97 s | 4 |

Every policy recognized the 13-word first tuning clip exactly. Only
`fixed-window` corrected the second clip's `turn`/`turned` substitution. However,
it produced one additional literal public-test error, `sceptical` instead of
`skeptical`, and failed the predeclared aggregate-error gate. Scoring was not
changed to remove that difference.

`peak-window` passed the gate. It corrected `they count` to `the count` on one
public clip while adding the same spelling difference on another, leaving the
aggregate unchanged at 3/136. The remaining private tuning error was still
`turn`/`turned`. It retained 27.22 seconds from the combined 60 seconds of private
recordings, reducing observed batch replay wall time by about 56 percent.
This time includes Python/IPC overhead and is not live speech-end latency.

The public set was used as a selection gate, so it is not the independent final
evaluation. The archived earlier benchmark is also a different protocol; do not
replace its results with this round's numbers.

## Frozen candidate and reserved recording

`candidate-001.json` froze `peak-window` with `greedy_search`, the policy values,
source hashes, native executable hash and model-manifest hash before opening
the reserved clip for recognition. Evaluation verifies those hashes and creates
an exclusive start marker to prevent silently repeating the selection test.

The reserved result was **0 errors in 15 reference words**. The natural pause
was preserved, and the entire sentence was recognized. The processed window
retained 8.06 seconds from the 30-second WAV. Observed native processing time
was 2.34 seconds and Python/IPC batch replay wall time was 6.25 seconds. These
are file-replay measurements, not a measurement of live response delay.

The evaluation clip has now been consumed as a one-time holdout. It may be used
for future regression work, but further tuning against its result requires a
new independent evaluation set. One successful reserved sentence does not
establish general live accuracy or production reliability.

## Artifacts and validation

The private dataset remains outside Git at
`~/.local/share/torque-speech-eval/20261031-m1-close/` on the board and Mac.
Receipts are copied to both locations:

- `policy-study-plan-001.json`
- `study-tune-20261031T192612.json`
- `study-regression-20261031T192921.json` for `fixed-window`
- `study-regression-20261031T193124.json` for `peak-window`
- `candidate-001.json` and `candidate-001-evaluation-started.json`
- `study-evaluation-20261031T193307.json`

Implementation is under `projects/zipformer-cpu/`: `preprocess.py` defines the
four policies and `tune.py` orchestrates comparison, regression, freezing and
evaluation. `accuracy.py` gained a bounded configurable synthetic tail. The
native worker and pinned model assets remain unchanged; libfx is untouched.
No reference text is sent to the recognizer. Reports store aggregate scores,
processing settings and timings; model transcripts are only printed.

All 406 Python tests passed, with two optional skips. New tests cover exact
preservation of internal pauses and samples, context padding, rejection of
silence/constant low noise/isolated clicks, bounded gain and input size. Runtime
tests also rejected synthetic silence without invoking recognition.

Final checks confirmed all original recording hashes unchanged, capture devices
closed, no native speech worker remaining and no device owner. Release
`0.2.0-5cfc22cd58b1`, daemon epoch `a31fe510752c41019f387c816c2e64c1` and MCU boot
`197538155` were preserved. Production capture and services were not modified.

## Next boundary

Use this frozen candidate as the next offline baseline. Before CLI integration,
validate more independent speech and noisy/silent recordings, implement explicit
turn finalization and a live-compatible level policy, and measure live latency.
The underlying 24/32-bit hardware capture discrepancy remains unresolved;
offline replays cannot isolate its driver/codec stage. Native 16-bit capture
remains an experimental path rather than an installed API change.

See the [private corpus](2026-10-31-private-speech-corpus.md),
[capture and gain findings](2026-10-31-zipformer-capture-and-gain-experiment.md),
and deferred [CLI voice design](../design-spec/2026-10-31-cli-voice-input.md).
