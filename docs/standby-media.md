# Standby media indicators on the UNO Q

When Torque is in standby, the upper three rows of the vertically mounted matrix show the Media Carrier's activity. They correspond to native columns 10–12 on the 13 × 8 framebuffer. The heartbeat continues below them. Working, approval, voice and error cues take priority. Programs that own the display and retained user frames control the entire matrix.

| Mounted columns (left to right, starting at 0) | Signal | Appearance |
| --- | --- | --- |
| 0–2 | Speaker line out | Three recent playback peaks, oldest at left. Each bar fills from bottom to top in six steps. A partly filled LED uses brightness 4 and a full LED uses 7. Silence leaves the bars dark when signal metering is available. |
| 4–5 | Microphone capture | A pulsing capsule while a carrier capture PCM is running, including during silence. |
| 7 | Camera sensor | Three steady LEDs at brightness 1 when idle, 7 while the IMX219 reports active. The sensor can stay powered briefly after capture stops. |

The Linux coordinator reads ALSA PCM status and the IMX219 runtime power state. On the board's PipeWire LineOut route, a passive output monitor reduces in-memory audio samples to peaks. The signal meter covers −48 dBFS to full scale in six 8 dB steps. Direct ALSA playback and an unavailable output monitor use the animated playback-activity cue. The camera indication measures sensor power. Optical brightness and sound pressure require physical observation.

The renderer targets a 25 ms tick during media activity. The mic and playback-activity animation cycle about every 0.47 seconds. Signal bars follow actual playback peaks. The heartbeat keeps its 1.4-second loop.

In `torque status --json`, `device.standby_media` reports the input being rendered. The speaker value is `idle`, `signal`, or `activity`. The three values in `bars` are the measured 0–6 steps in signal mode. The object is null while another display owner or status takes priority.
