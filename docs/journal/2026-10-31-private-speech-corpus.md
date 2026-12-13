# Private reusable speech recordings

**Date:** 2026-10-31, America/Los_Angeles

The user requested recording two or three sentences for repeated offline
experiments, replacing the need to be present for each decoder or processing
test. Three clips were captured with the M-1 headset microphone close to the
mouth. The participant confirmed that every supplied sentence was spoken once,
in full, without changes or additions.

## Dataset and retention

The dataset is `20261031-m1-close`, stored privately at
`~/.local/share/torque-speech-eval/20261031-m1-close/` on both the UNO Q and Mac.
This location is outside the repository. Directory permissions are 0700 and
audio/reference files are 0600. The user explicitly authorized retaining these
recordings for repeated local tests. This supersedes memory-only handling for
these three clips; earlier trial audio was not retained.

| Clip | Role | Topic | Raw WAV SHA-256 |
| --- | --- | --- | --- |
| `tune-01` | Tuning | Heart display and pulse | `332753d41e554ae70bfc7ca3d39b03fef3a639df048ad7d8678d33afa032819c` |
| `tune-02` | Tuning | Blue light and duration | `b7ca76f6bbfecc931eb71c8bdcb1455e04d149de553c538a951e2a67f8bcacd5` |
| `eval-01` | Reserved evaluation | Microphone check with a natural pause | `7d4ec4988a9480136c70b262b0d7d73149fa72a01b993f2f4a42fd333772f6a6` |

Each original contains 1,440,000 samples: 30 seconds of mono 48 kHz signed
16-bit PCM, in a 2,880,044-byte WAV. Samples were saved unchanged from direct
`hw` S16_LE capture. The files include a three-second quiet countdown followed
by a 27-second speaking window. The initial one-second hardware settling period
was discarded. Model inference did not run during capture.

Metadata beside each WAV records the actual format, routing values, amplitude
statistics, hash and participant-confirmed reference text. Louder
`-preview.wav` copies are provided for listening only; tests read the originals
and apply each candidate processing method separately. Raw peak levels were
0.01678, 0.04245 and 0.01431 respectively; no raw sample clipped. These amplitude
measurements do not establish recognition accuracy.

## Repeatable offline tests

`projects/zipformer-cpu/corpus.py` captures and replays the private dataset.
Replay validates the WAV format, frame count, SHA-256 and confirmed-reference
flag before scoring. No microphone is opened during replay, and recognized
commands are never executed. Model input contains audio only, without the
expected phrase. Aggregate results are saved next to the private dataset;
recognizer transcripts are printed to the calling terminal, not saved in the
measurement JSON.

The initial comparison uses both existing CPU decoders at original level and
with the previously fixed peak-normalization rule: target 0.5, gain cap 64,
no clipping. Keep the evaluation clip unused while tuning; explicitly freeze
a candidate before running the evaluation split. A three-sentence development
set supports controlled comparisons, not general recognition acceptance.

The first completed offline replay is
`replay-tune-20261031T191901.json`, saved with the private dataset on both machines:

| Tuning clip | Decoder | Original-level word errors | Adjusted-level word errors |
| --- | --- | --- | --- |
| `tune-01`, 13 reference words | Greedy | 13 | 0 |
| Same recording | Four-path beam | 13 | 0 |
| `tune-02`, 12 reference words | Greedy | 8 | 1 |
| Same recording | Four-path beam | 9 | 2 |

The normalization gains were 29.79× and 11.78× respectively. The remaining
greedy error in the second clip was `turn` becoming `turned`; beam also added
a repeated final word. Greedy had fewer errors on this tiny tuning set, and
both decoders benefited from level adjustment. The evaluation clip has not
been decoded. Preserve it for testing a frozen candidate, and do not present
these tuning results as independent accuracy acceptance.

In the subsequent [offline policy study](2026-10-31-offline-speech-policy-selection.md),
a candidate was selected using these tuning files and public regression tests,
then frozen before recognizing `eval-01`. It matched all 15 reference words.
The evaluation clip is now consumed as a one-time holdout; future tuning against
that result requires a new independent evaluation recording.

The saved waveform permits gain, resampling, decoder and turn-boundary tests.
It cannot retrospectively compare different physical microphone positions,
analog gain settings or hardware capture formats; those still require new
recordings or a controlled hardware replay arrangement.

## Validation and cleanup

All 402 Python tests passed, with two optional skips. Added tests require a
confirmed reference and unchanged hash, validate exact audio round trips,
reject overwriting an existing recording and keep dataset paths outside the
repository. WAV headers, sample counts, hashes and private permissions were
verified on the board and again after transfer to the Mac.

All captures restored the touched mixer controls. The temporary matrix cues
used the public `Board`/`Frame` API and returned to the idle Heart Pulse after
recording. Cleanup inspection found no owner and all capture endpoints closed.
Release `0.2.0-5cfc22cd58b1`, daemon epoch
`a31fe510752c41019f387c816c2e64c1` and MCU boot `197538155` were unchanged.
No service configuration, firmware, installed capture API or boot default was
changed. The [capture/gain experiment](2026-10-31-zipformer-capture-and-gain-experiment.md)
and deferred [voice-mode design](../design-spec/2026-10-31-cli-voice-input.md)
remain the basis for the next work.
