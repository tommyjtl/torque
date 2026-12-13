# Zipformer capture format and gain experiment

**Date:** 2026-10-31, America/Los_Angeles

**Result:** Direct 16-bit capture with bounded gain improved recognition on two
spoken sentences compared with the same recordings at their original level.
Recognition is still imperfect. Keep CLI voice integration deferred and resolve
capture format, level handling and turn boundaries before model weight tuning.

## Method

The participant used the M-1 headset microphone, initially on the desk, then
close to their mouth. Each recording stayed in RAM and was replayed to both
existing CPU decoders. No expected phrase or hotword was supplied to either
decoder. Transcript text appeared in the calling terminal/conversation, but
only aggregate scores, signal statistics and timings were saved in result files.
Recognized commands were never executed or submitted to the agent.

The experiment captured a fixed complete window instead of stopping at the
first recognizer endpoint. It retained the first-endpoint result for comparison,
collected later segments, and appended two seconds of synthetic silence before
reading the final state. This is a replay accuracy test; its wall times and
synthetic tail do not measure natural human speech-end latency.

The initial speaking window was 20 seconds after a three-second quiet countdown.
The two gain comparisons used 27 seconds to allow for delayed chat cues. One
early utterance happened before capture started and was explicitly excluded.
The final two reference sentences were confirmed by the participant as spoken
once without extra words. The first desk trial's full sentence was also confirmed.

## Capture format finding

The installed capture API requests mono 48 kHz `S32_LE` through `plughw`, following
the format in the [Arduino recording guide](https://raw.githubusercontent.com/arduino/docs-content/main/content/hardware/uno/carriers/uno-media-carrier/tutorials/01.user-manual/content.md).
During capture, `/proc/asound` reported an underlying `S24_LE` stream.

An initial three-second signal probe found 115 distinct 32-bit sample values,
with all low 24 bits zero. A second set of finite probes found:

| Requested capture | Negotiated hardware format | Sample observation |
| --- | --- | --- |
| `plughw`, `S32_LE` | `S24_LE` | 46 distinct values; low 24 bits always zero |
| `hw`, `S24_LE` | `S24_LE` | 51 distinct values; low 16 bits always zero; valid 24-bit sign extension |
| `hw`, `S32_LE` | No successful stream | No PCM produced; routing restored |
| `hw`, `S16_LE` | `S16_LE` | 60 distinct quiet values; low bits populated |

The probes were separate quiet captures, not the same analog signal. Their
distinct-value counts alone do not measure converter resolution. The all-zero
low bits establish coarse effective data in the current 24/32-bit route, while
direct 16-bit capture is supported and has a substantially different level.
The responsible driver/codec conversion stage has not been isolated. ALSA
defines [S24_LE as signed samples in the low three bytes of a 32-bit word](https://www.alsa-project.org/alsa-doc/alsa-lib/group___p_c_m.html);
nominal container width must not be treated as evidence of effective precision.

The first direct 16-bit spoken trial had a peak of 0.01361 and quiet RMS of
0.000249, with no clipped samples. Both decoders returned no text. The prior
32-bit-route trials reached peak 1.0 and had much larger quiet RMS. Those are
separate utterances, so they do not isolate the capture format's accuracy effect.

## Same recording gain comparisons

For direct 16-bit capture, convert each signed sample exactly to the public
S32 scale, then compare its original level with peak normalization. The rule
was fixed before the second phrase: target peak 0.5, cap gain at 64, reject
clipping. It uses the complete recording and is not yet a streaming gain
controller. Hardware gain and the model remained unchanged.

| Confirmed reference | Decoder | Original errors | Normalized errors | Replay gain |
| --- | --- | --- | --- | --- |
| Show the heart animation and then turn all the lights off (11 words) | Greedy | 7 | 3 | 35.01× |
| Same recording | Four-path beam | 7 | 2 | 35.01× |
| Set the brightness to three and draw a square in the center (12 words) | Greedy | 2 | 2 | 58.51× |
| Same recording | Four-path beam | 5 | 2 | 58.51× |

On the first normalized beam result, `heart` became `hard` and an extra `off`
appeared. On the second phrase, both normalized decoders used `to brightness`
instead of `the brightness`; the other counted substitution was `centre`
versus `center`, a spelling difference rather than a wrong action. Scoring was
left unchanged; the spelling qualification is reported alongside the counts.
The second normalized output preserved the requested action, number and shape.

These are two development samples, not a production accuracy estimate. Beam
search is not an established universal winner: normalization improved its two
results, while greedy was tied on the second sentence. Recorded-file tests at
the original level reproduced the known eight-word reference with both
decoders. An exploratory quarter-amplitude file replay added a word under beam
search and failed exact-reference acceptance; it was not adopted.

Stopping at the first endpoint would have omitted later parts of both confirmed
gain-test sentences. Aggregating segments is necessary. Investigate short
endpoint resets and the finalization tail as possible contributors to repeated
words; neither is yet proven to cause the extra word.

## Reproduction and evidence

Experiment tools are in `projects/zipformer-cpu/` on the Mac and UNO Q:

- `accuracy.py`: finite capture, same-audio decoder comparisons, optional gain
  comparison, and metadata-only receipts.
- `signal_probe.py`: current SDK sample precision and hardware-format evidence.
- `native_probe.py`: isolated native-format probes using the existing helper's
  card lease, parent-death handling and mixer rollback. It changes only its own
  subprocess behavior, not the installed capture API.

The retained native executable and all seven model assets matched their pinned
hashes before testing. No native runtime rebuild or GPU work occurred.

| UTC result directory under the CPU project's `results/` | Trial |
| --- | --- |
| `20261031T183752-accuracy-live` | Desk microphone, SDK 32-bit path; 9/10 errors for greedy/beam against 11 reference words |
| `20261031T184214-accuracy-live` | Close microphone, same path; 10/10 errors against supplied phrase |
| `20261031T184814-accuracy-live` | Close microphone, native 16-bit; no recognized text |
| `20261031T185212-accuracy-live` | First confirmed same-recording gain comparison |
| `20261031T185709-accuracy-live` | Second confirmed same-recording gain comparison |

Aggregate receipts are also copied locally under
`projects/zipformer-cpu/results/20261031-accuracy-review/`. Participant feedback
is stored separately from the original measurements. No microphone audio file
or full microphone transcript file was retained.

## Validation and next work

All 399 Python tests passed, with two optional skips. Added checks cover
retaining segments after the first endpoint, identical input across decoders,
signed 16-bit conversion, gain/clipping checks and exclusion of transcript text
from saved metrics. Every completed live trial verified mixer restoration,
release/daemon continuity, MCU boot continuity and display intent preservation
between its entry and exit. The harness never acquired the MCU display.

Runtime stayed `0.2.0-5cfc22cd58b1`, daemon epoch
`a31fe510752c41019f387c816c2e64c1`, MCU boot `197538155`. Final inspection found
all capture endpoints closed and no capture or Zipformer worker left running.
Torque, the display service and VNC were active. No firmware, boot default,
service configuration or installed capture implementation was changed.

Next, investigate the 24-bit route's coarse output and develop explicit,
bounded level handling for the native 16-bit path. Validate with more connected
speech, silence and changing microphone distance, using a separate evaluation
set. Resolve turn finalization and repeated words before selecting a decoder.
Keep these changes experimental until capture and accuracy acceptance are met;
the [voice-mode design](../design-spec/2026-10-31-cli-voice-input.md) remains deferred.
