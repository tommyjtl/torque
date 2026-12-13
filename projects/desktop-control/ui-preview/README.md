# Desktop overlay interaction preview

An interactive, synthetic prototype for settling the overlay's presentation and
gestures before native desktop or voice integration. This is a browser mockup;
it opens no microphone, voice/model session, board connection or real application.
Native focus, touch routing and capture isolation are not established by it.

Open `index.html` in a browser, or serve this directory on the Mac:

```bash
python3 -m http.server 8874 --bind 127.0.0.1 \
  --directory projects/desktop-control/ui-preview
```

Then visit `http://127.0.0.1:8874/`. Only preview files are served. The host-rendered
source is `torque-desktop-overlay.html`; `index.html` is its standalone browser
wrapper. Both have the Stack Sans Text variable font embedded. The font's Open
Font License is preserved in `OFL.txt`.

## Try the interactions

- Tap the purple ring to connect; hold it for one second to end a simulated
  conversation. The drawing remains visible after ending.
- Idle is a compact dots-only pill. Your message is on top and Torque's reply
  underneath, with subtle speaker labels. The floating card is 480 px wide when
  space permits; text wraps and stays readable without an ellipsis. Empty rows
  and the visible routine status heading are removed.
- **Auto** is the fresh default. **Play a request** simulates speech and
  proceeds through the simulated task without pausing for approval.
- Select **Ask first** manually to see an approval request. This choice is
  remembered across refreshes until changed.
- In Ask first, **Allow once** advances through opening, drawing, saving and verification.
  Completion appears only at the verification stage. **Not now** hands control
  back without drawing.
- Draw on the mock canvas while the task is active to interrupt the sequence.
  Pending timers stop; a late success message must not appear afterward.
- × closes the overlay. **Play a request** reopens it for another example.
- The **Preview state** selector lets you inspect individual states, including
  approval, failure and session expiry, without waiting through the sequence.
- There is one floating-card layout, without a caption-bar alternative or
  carousel. In a host with design controls, adjust width/placement and try
  longer or hidden captions.

Preview controls and the
“Simulated voice & desktop” label are outside the depicted application UI.
All caption wording and task events are fixtures, not live transcriptions or
real execution results. Stage durations are illustrative, not model latency.

## Validation, 2026-11-08

Eight current browser checks passed in a fresh, headless local Chrome profile:
one floating card without a carousel, Auto/dots-only idle, user message above
Torque's reply, 480 px width, full wrapping and stable speaker order at
320/375/900 px, automatic completion, opt-in approval and no script errors.
The final desktop/mobile screenshots were reviewed. Browser tooling used an
existing cached Playwright package; no new OS package or global dependency was
installed. Earlier interaction/reduced-motion evidence is preserved separately.

Current synthetic screenshots and aggregate results are in
`../evidence/ui-preview-final-floating.summary.json`. Earlier preview summaries
remain as development evidence.
Only HTML/JavaScript/design documentation
changed for this preview; Python runtime and installed UNO Q apps were untouched.

The UI contract is in
[the overlay design](../../../docs/design-spec/2026-11-07-desktop-voice-overlay.md).
Native implementation and production Torque permission integration remain later
steps after reviewing this prototype.
