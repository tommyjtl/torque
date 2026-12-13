# CPU Zipformer

Selected baseline for the next local English speech prototype on the UNO Q's
Linux processor. The recorded-clip benchmark had a median 0.387 s last-segment
finalization delay after file end, with 18/18 trials below one second and
4/136 word errors. Live microphone buffering and whole-turn detection are next
to validate. The 0.3-second endpoint can split longer speech into several
segments; use push-to-talk or explicit turn handling before executing commands.

This folder preserves the tested native executable, pinned English model and
six public test clips. The launcher always selects CPU execution and disables
diagnostic profiling; it exposes no GPU mode. The retained executable is the
hash-identical matched benchmark build, which contains optional GPU backend
code but is run in CPU mode. System graphics drivers remain installed for
other applications. No GPU experiment files or build toolchain are needed here.

After the board has been prepared:

```bash
torque run ~/torque/projects/zipformer-cpu/main.py --bulk --first-clip
torque run ~/torque/projects/zipformer-cpu/main.py
```

Both are finite recorded-file checks, with no microphone capture or recognized
command execution. `--bulk` checks correctness without real-time pacing and
must not be interpreted as speech-end latency. The default paced run uses all
six clips once; `--repeats 3` repeats them three times after an excluded warm-up.
Wait for completion before starting another run. Results are limited to a
10 MiB budget; export them before rerunning once it fills.

## Live voice experiment

The CPU streaming worker supports the Media Carrier microphone through Torque's
capture API and its native stateful 48 kHz-to-16 kHz resampler:

```bash
torque run ~/torque/projects/zipformer-cpu/live.py --selftest --decoder modified_beam_search
torque run ~/torque/projects/zipformer-cpu/live.py --free-speech --decoder modified_beam_search
```

The self-test does not record. The live command announces capture, counts 3–2–1
on the matrix, then displays a hollow circle. Say one short sentence and pause;
Ctrl-C stops. It is finite, retains ordered input and restores microphone
routing/status ownership. PCM and microphone transcript text are not saved;
recognized text is displayed in the calling terminal. No recognized command is
executed. `--decoder greedy_search` selects the original decoder.

Initial live trials were responsive but had connected-speech recognition errors
with both decoders. Recorded-clip performance is not live accuracy acceptance.
The fast endpoint is for short single phrases and can end during a longer pause.
Use explicit turn handling before integrating with the agent.

The worker executable is retained for use without build tools. `build_live.py`
records how it was linked against the archived development libraries; rebuilding
requires restoring that build context. It is not needed for normal execution.

## Capture format and accuracy comparisons

`accuracy.py` keeps one recording in RAM and compares both decoders on that
identical input. It collects the full finite window instead of stopping at the
first endpoint, and prints the first-endpoint result separately. It never sends
recognized words to the agent. The original SDK capture remains installed;
native-format alternatives are isolated experimental helpers.

```bash
torque run ~/torque/projects/zipformer-cpu/accuracy.py selftest
torque run ~/torque/projects/zipformer-cpu/accuracy.py live --phrase sequence --capture-format native-s16 --normalize
torque run ~/torque/projects/zipformer-cpu/accuracy.py live --phrase numbers --capture-format native-s16 --normalize
```

The live command loads both workers, waits up to 45 seconds for Enter, settles
capture for one second, counts down three quiet seconds, and records a fixed
27-second speaking window. Wait for `SPEAK_NOW`, say the printed phrase once,
then remain quiet. Both decoders receive the whole recording plus two seconds
of synthetic trailing silence. Replay duration is not speech-end latency.
`--normalize` compares the original level with a peak target of 0.5, capped at
64× gain without clipping. This uses the full recording; it is not a streaming
automatic-gain implementation. Model inputs contain no reference text/hotwords.

`signal_probe.py` records four seconds through the SDK and reports aggregate
sample-format evidence. `native_probe.py` briefly compares supported hardware
formats, using the existing capture helper's lease and routing cleanup. Announce
these captures before running them. No PCM is saved. All helpers leave the
matrix alone, including any retained drawing. Live metrics omit transcript and
reference text; participant confirmation is recorded separately when available.

The October 31 tests found coarse effective samples through the 24/32-bit path.
Direct 16-bit capture with bounded gain improved two sentences but did not
achieve exact recognition. See the
[experiment journal](../../docs/journal/2026-10-31-zipformer-capture-and-gain-experiment.md).

## Private reusable recordings

The user subsequently authorized saving three spoken clips so testing can
continue without repeated live participation. `corpus.py` keeps these files
under `~/.local/share/torque-speech-eval/`, outside the repository. The October 31
dataset is `20261031-m1-close`: two tuning clips and one reserved evaluation
clip, with references confirmed by the participant.

```bash
# Offline replay: this command never opens the microphone.
torque run ~/torque/projects/zipformer-cpu/corpus.py replay --dataset 20261031-m1-close --split tune
```

Each original is mono 48 kHz signed 16-bit WAV, unchanged from direct hardware
capture. Metadata records its SHA-256, sample count, input setup and confirmed
reference. Replay validates these before scoring, uses only the originals, and
compares both decoders at original and bounded normalized levels. Separate
`-preview.wav` files are louder listening copies, excluded from evaluation.
Files have mode 0600 within a 0700 dataset directory, with verified private
copies on the Mac. No audio is uploaded to a transcription service.

Use `--split evaluation` only after freezing a candidate selected using the
tuning clips. Three sentences are a repeatable development set, not production
accuracy acceptance. Runtime and model changes still require broader checks.

For a later explicitly requested recording, `corpus.py record --dataset NAME
--clip tune-01` waits for Enter, shows the MCU matrix 3–2–1 countdown, and records
while the hollow circle is displayed. The 30-second WAV includes the three-second
countdown and 27-second speaking window. Existing clips are never overwritten;
choose a new dataset for retakes. Confirm the actual reference before replay.
See the [collection journal](../../docs/journal/2026-10-31-private-speech-corpus.md).

## Frozen offline processing candidate

`preprocess.py` and `tune.py` compare four fixed gain/window policies without
opening the microphone. The selected `candidate-001.json` in the private dataset
uses greedy CPU decoding with `peak-window`: bounded peak normalization, a padded
outer energy window and a 0.6-second synthetic tail. Internal pauses remain
unchanged. The method requires an explicitly quiet three-second calibration
prefix and reads the complete recording; it is not a streaming gain controller.

The selected candidate matched the reserved 15-word recording exactly, retained
3/136 errors on the public selection checks and cut private batch replay time
from 46.93 to 20.83 seconds. One tuning substitution remains. These results do
not establish live latency or general voice accuracy. See the
[policy study](../../docs/journal/2026-10-31-offline-speech-policy-selection.md).

For a new, confirmed dataset, the study sequence is `tune.py tune`, then
`tune.py regression --policy POLICY`, then `tune.py freeze --policy POLICY`,
then `tune.py evaluation`, each with `--dataset NAME`. Evaluation requires frozen
source/model/runtime hashes and refuses a second start. The existing October 31
evaluation has already been consumed; preserve its marker and results.

Model: small English streaming Zipformer, publisher-declared Apache-2.0.
Fixtures: LibriSpeech test-clean, CC BY 4.0, Vassil Panayotov, Daniel Povey,
Guoguo Chen and Sanjeev Khudanpur. Model/fixture SHA-256 hashes and the native
build provenance are retained in the small manifests. GPU benchmark evidence
remains archived off-board and in the performance report.
