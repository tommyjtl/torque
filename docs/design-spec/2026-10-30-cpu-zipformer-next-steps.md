# CPU Zipformer next steps

**Status:** CPU runtime and live prototype are preserved; GPU retirement is
complete. Initial live trials were responsive but had connected-speech errors.
Recognition quality and whole-turn handling remain open acceptance items.

**Priority update, 2026-10-31:** Improve and validate the current speech
recognition accuracy before implementing CLI voice input. The proposed
[`torque --voice` design](2026-10-31-cli-voice-input.md) is saved for later;
its initial record, review and send interaction remains a proposal. Start the
next investigation with microphone/capture quality, endpoint truncation and
controlled decoder comparisons on identical audio. Model weight fine-tuning
is a later decision, not an assumed first step.

The [October 31 capture/gain experiment](../journal/2026-10-31-zipformer-capture-and-gain-experiment.md)
found coarse effective samples in the current 24/32-bit capture route. Direct
16-bit capture with bounded replay gain improved two sentences, but still had
word errors. Prioritize capture format, level handling and turn finalization;
the installed capture API remains unchanged pending broader validation.

The subsequent [saved-recording policy study](../journal/2026-10-31-offline-speech-policy-selection.md)
selected bounded peak normalization and padded outer-silence trimming with
greedy decoding. The frozen candidate matched a reserved 15-word sentence,
kept public regression errors at 3/136 and reduced private batch replay time.
It is an offline baseline: live level handling, turn finalization and broader
independent accuracy acceptance are still required before voice-mode integration.

**Experimental integration update:** The user subsequently authorized
`torque --voice` with a mandatory editable draft before submission and Echo Ring
as its idle cue. That reviewed V1 is now implemented using the shared speech
components; it does not establish broad conversational accuracy or enable
automatic hands-free submission. See the [voice guide](../voice.md) and
[rollout journal](../journal/2026-10-31-voice-mode-rollout.md).

**Decision:** Adopt CPU streaming Zipformer for the next local English speech
prototype. Close the tested GPU speech path for latency: GPU recognition was
correct, but its median file-end-to-final delay was 6.457 s (0/18 under one
second), versus CPU 0.387 s (18/18). Both had 4/136 word errors. This is a
performance failure for our requirement, not a failure to execute on the GPU.

## Preserve a small CPU baseline

Retain the exact tested native executable, the seven pinned model assets and
six hashed fixtures in `projects/zipformer-cpu/` on the UNO Q. Keep provenance
and CPU benchmark evidence. The launcher must always pass the CPU execution
mode and disable diagnostic profiling. Preserve the existing binary rather than
introducing a different model/build during cleanup; its optional compiled GPU
backend is unused. Do not remove system graphics drivers or other applications.

Archive the old ncnn GPU experiment's source, measurements, logs and receipts on
the Mac before removing the board's old experiment directory, build toolchain,
probe executable, shader cache and intermediate objects. Refuse active process,
container or runtime references. Under the deployment/program locks, copy and
hash-check the CPU runtime/assets first, then verify a finite known-file CPU run
before deleting the old directory. Preserve service configuration, user settings,
firmware boot/default and unrelated projects. This is not a runtime update and
requires no administrator grant or firmware upload.

## First live prototype

Preload the model before announcing readiness. Use the existing Torque microphone
capability/discovery API and accessible Media Carrier input; do not hardcode a
numeric ALSA card index. Capture ordered 48 kHz S32_LE samples and resample with
a stateful 16 kHz converter. Keep capture draining separately from inference,
bound queued audio and abort visibly if it falls behind instead of dropping it.

Start with push-to-talk or an explicit send action. The fast 0.3-second endpoint
emitted five and three segments in the two longest test clips; a segment ending
does not establish that a person finished their whole turn. Display/aggregate
segments without automatically executing recognized text as board commands.

Use the matrix for 3–2–1, a readiness cue, processing and completion, then release
ownership to normal status on every exit path. Wait for the person's readiness
before live trials. Keep audio in memory and announce capture. Test one short
English phrase at a time, with no decoder prompt containing the expected answer.

Record key-release-to-stable-final, the audio-clock/VAD estimate, queue lag,
capture cleanup, accuracy, CPU/RSS and status responsiveness separately. Actual
human speech-end latency needs an independent annotation; the recorded-clip
file-end metric is a proxy. Verify microphone routing is restored and all workers
and leases are released. Only after this acceptance should a production speech
API or broader Torque agent integration be implemented or activated.

See the [benchmark and retirement record](../journal/2026-10-30-ncnn-streaming-speech-benchmark.md).
