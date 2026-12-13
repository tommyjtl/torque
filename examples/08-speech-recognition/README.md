# Local Speech Recognition

Record one sentence with synchronized terminal and UNO Q matrix cues, then
print its transcription. Recognition runs locally on the Linux CPU using the
prepared Zipformer model. This example never sends recognized words to the
agent, runs a spoken command or uploads audio. Recordings stay in memory unless
you explicitly use `--save`.

```bash
torque example speech-recognition
```

1. Wait for **Ready**, then press Enter.
2. Stay quiet while the microphone prepares; it measures background level
   without a numbered countdown.
3. A fading **left-to-right sweep** cues the start. Speak naturally when the matrix shows a **hollow circle** and the terminal
   says **Listening**. Keep the headset microphone close to your mouth.
4. Press Enter when finished, or let the 20-second limit end the recording.
5. A **right-to-left sweep** ends capture, then three animated dots mean
   **Transcribing**. The CLI prints the transcript and a check
   mark means processing finished. Normal idle status resumes on exit.

The check mark does not certify transcription accuracy. A horizontal line means
there was no usable signal/text. Ctrl-C stops at any stage and requests cleanup.
The recording uses an explicit finish action rather than treating a short pause
as the end of your sentence. It retains a short audio tail after Enter.
The CLI reports whether Enter or the speaking time limit ended capture.
This finite example waits for Enter to start. `torque --voice` starts automatically
on entry and after completed replies; Ctrl-C pauses it for typed input.

```bash
torque example speech-recognition --seconds 10
torque example speech-recognition --console-only
torque example speech-recognition --input-boost 1
torque example --mode check speech-recognition
torque example --mode preview speech-recognition
torque example speech-recognition --help
```

## Save a difficult sample for diagnosis

```bash
torque example speech-recognition --save
```

This explicitly saves the original recording under a unique private folder in
`~/.local/share/torque-speech-eval/live/`, outside the repository. The terminal
prints the full `recording.wav` path. Metadata includes the stop reason, sample
count, recording hash and processing levels/window, but no transcript text.
It also records the extra recognizer boost and actual model-input peak/RMS,
including how many samples had their peaks compressed.
The WAV is saved before recognition so a failed recognizer does not lose the
test case. Files are 0600 within a 0700 recording folder. Keep or remove the
recording as desired; it is not uploaded or automatically deleted.

Speak normally and press Enter after finishing. A longer conversational sample
is useful even when you do not remember every word: the saved original can be
listened to and assigned a verified reference later. An unconfirmed reference
must not be treated as a measured word-error score. Replay the saved path using
the replay mode below. The default command remains memory-only; Ctrl-C during
capture cancels without saving an incomplete recording.

`--seconds` sets a 5..25-second maximum speaking window; it excludes settling,
quiet preparation and the opening sweep. The example runs one turn and exits.
Preview prints the cue labels, static patterns and animation descriptions without
opening hardware or loading a model.
Check verifies local asset hashes and microphone access without recording or
starting inference. Hardware enumeration is not proof of a connected microphone.

## Prepared CPU assets

The default runtime directory is the configured workspace's
`projects/zipformer-cpu/`, already prepared on the validation UNO Q. It must
contain `runtime/zipformer-live-worker` and the seven model files under `models/`.
Use `--runtime-dir PATH` for another prepared location. Missing or changed assets
produce an actionable error; the example does not download files or install
packages. Native code is pinned to the tested CPU worker and model hashes in
the bundled manifest. The model is the publisher's Apache-2.0 small English
Zipformer at revision `20af696d92a32438db47fb7d4bd961b36fb07021`.

The base processing policy uses greedy decoding, bounded peak normalization,
outer quiet-audio trimming with context padding, and a 0.6-second synthetic tail.
It keeps internal pauses and all recognized segments. It processes the complete
recording after the mic closes; this is not streaming partial transcription.
The small offline evaluation was promising, but broad live accuracy is not
accepted. See the [policy study](../../docs/journal/2026-10-31-offline-speech-policy-selection.md).

The default now adds **3× input boost after normalization**, with a soft limiter
that smoothly compresses larger peaks below 0.99 full scale. This changes the
signal actually delivered to the recognizer. `--input-boost 1` restores the
previous level, and `--input-boost 2` selects an intermediate boost. Values from
1 to 3 are accepted. Extra gain raises background noise as well as speech;
the limiter deliberately changes larger peaks rather than hard-clipping them.
In the small saved-recording comparison, four private clips became exact and
the public corpus's aggregate error count stayed unchanged. These are reused
development/regression recordings, not independent live accuracy acceptance.
Saved WAVs remain the original unamplified capture for fair future comparisons.

Capture uses the experimental native mono 48 kHz S16_LE path. A child reuses
Torque's capture lease, parent-death cleanup and mixer rollback; the installed
`torque.audio.Microphone` format/default stays unchanged. Another capture is
reported busy rather than stopped. Device cues use `from torque import Board,
Frame`, with the existing MCU controller and no sketch upload. Running the live
example temporarily owns the matrix and replaces any retained drawing, as other
foreground matrix examples do; releasing ownership restores session status.

## Replay an existing recording

```bash
torque example --mode replay speech-recognition /absolute/path/to/recording.wav
```

Replay reads a 3..30-second mono 16-bit WAV at 16 or 48 kHz, including three quiet
seconds at the beginning for calibration. It does not open the microphone or
MCU. It prints the transcript without modifying the original. Use the original
WAVs in the private speech dataset, not the louder listening previews. No private
recordings or transcripts are bundled with this example.

From a checkout, `python3 examples/08-speech-recognition/main.py` previews cues.
Add `--live` only when you intend to record. The packaged launcher supplies that
flag in its normal run mode. See the [CLI reference](../../docs/cli.md).
