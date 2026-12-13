# Browser GPT-Live 1 test

A small WebRTC adapter for the existing floating-card/canvas prototype. It uses
the Mac browser's microphone and speakers, with live user captions above Torque's
reply. The canvas remains manual: there are no drawing or desktop tools in this
voice session. The UNO Q application and firmware are not changed.

## Start

From the repository on the Mac:

```bash
python3 projects/desktop-control/web-voice/serve.py
```

Open **http://127.0.0.1:8875/**. Tap the dots and allow microphone access. A tap
starts the paid GPT-Live 1 session; loading the page does not. Hold the dots for
one second to end the conversation. × closes the overlay; Open voice can reopen
it. If speaker autoplay is blocked, tap the dots once to enable playback.

The key is read on the server from the existing owner-only file
`~/.config/torque/openai-live.env.local`. It is never sent to browser JavaScript,
stored in this project or put in a command argument. The existing **The Other
You** personality and `marin` voice are reused. No OpenAI SDK or new Python
package is required at runtime. Lucide icons are served from a pinned local
copy with its license and source receipt.

The synthetic UI remains at http://127.0.0.1:8874/ when its static server is
running, and is also available from this server at `/preview`.

## Adapter boundary

- The local server fixes `gpt-live-1` and the conversation-only session config.
  It exchanges the browser's SDP offer at the
  [Live session endpoint](https://developers.openai.com/api/reference/resources/live/methods/create).
  Origin/host checks, a per-process request token, bounded bodies and one active
  local admission lease guard session creation. Provider requests are not retried.
- Browser audio uses negotiated WebRTC media tracks, following the
  [OpenAI WebRTC flow](https://developers.openai.com/api/docs/guides/voice-webrtc).
  Microphone echo cancellation, noise suppression and automatic gain are requested
  from the browser; the UNO Q's PCM capture/gain code is not used.
- Transcript deltas update each speaker independently, preserve fragment spacing
  and use timestamps for display grouping only. Captions do not execute commands.
  Application errors are shown separately from the assistant's spoken words.
- Long press sends `session.close`, disables outgoing microphone audio and waits
  for `session.closed` before releasing tracks and the peer connection. A timeout
  releases local resources and reports final usage as unconfirmed. There is no
  automatic reconnect.
- The five-minute limit is a browser timer, with a separate finalization timeout.
  It is not a server-enforced provider quota. Abrupt tab/process loss can leave
  final usage unconfirmed. The server's admission lease is not a provider hangup.
- Audio and captions are not written locally. Normal OpenAI API account/data
  handling still applies. Tests retain only synthetic content or metadata.

## Validation

The server's 12 focused tests and nine synthetic browser checks passed; the full
repository suite passed 627 tests with 15 optional skips. Browser checks intercept
session requests, so they make no model calls. They exercise captions, one greeting,
permission denial, cancellation during microphone permission/SDP creation,
provider refusal, the session timer and resource cleanup.

The initial real-transport smoke attempt stopped before an API request because
the automated browser did not complete microphone setup. A follow-up with explicit
microphone permission confirmed fake-device capture and a complete SDP offer;
that diagnostic intercepted the offer before OpenAI.

In the normal Chrome test, the user confirmed hearing the greeting. Their live
conversation also displayed both the user and assistant captions. They then
confirmed that holding the dots returned the card to idle and turned off the
browser's active-microphone indicator. This establishes the real audio/caption
path and observed normal cleanup independently of the mocked tests; it is not a
general acoustic/turn-taking quality evaluation. Provider final usage from that
personal conversation was not copied into evidence. The model correctly explains
that it has no canvas tools in this conversation-only adapter. Aggregate evidence
is under `../evidence/`; no personal caption text or audio is copied into it.

This prototype is served directly, outside the inline visualization sandbox.
The original inline/synthetic preview stays network-free. Production Torque
permissions, desktop execution and native overlay compatibility remain separate.
