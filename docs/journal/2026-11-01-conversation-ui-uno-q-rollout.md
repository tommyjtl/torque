# Conversation UI rollout on the UNO Q

The user selected the Ogre banner, Model/Workspace/Device table, fixed shaded
composer, arrow-key model picker and real tool progress, then authorized updating
the UNO Q. These are Linux changes. The installed MCU already matches firmware
0.4.0 / protocol 1.3, so no Arduino app was started or firmware flashed.

## Installed behavior

The full-screen frontend shows shaded submitted messages followed by real
model/tool metadata and streamed replies. A separate draft stays unsent during
work. The model picker preserves that draft and updates the header after daemon
confirmation. The bounded daemon activity snapshot restores progress across
event gaps; labels exclude raw file bodies, commands and reasoning.

A pending write approval originally exposed an entire escaped JSON file body.
The user authorized cancelling the waiting turn so the update could finish.
Cancellation was confirmed; no approval was granted by the update. Write
approvals now show filename and byte count first, with Tab opening readable
exact-action details. The original request/session token and arguments still
govern the yes/no decision. Plain mode retains its original exact JSON view.

Target diagnostics found repeated full-transcript wrapping during layout
measurement. The follow-up caches wrapped lines and skips preferred-size content
measurement for the viewport. Display-event failures now exit visibly rather
than leaving the controller waiting for hidden input. Libfx and permission
checks remain unmodified.

## Transactions and preservation

Frozen source snapshots were copied from the board's active release with only
reviewed UI/activity files overlaid; unrelated dirty checkout changes were not
included. Normal `arduino` SSH used the existing prepare/apply/status updater.

| Transaction | Target | Result |
| --- | --- | --- |
| `dcd4a1de982c4119afb6e73afe639c20` | `0.2.0-b7ca19a55328` | Prepared, not activated |
| `dc2c07f6a5e34d198b41779cb6d7b58e` | `0.2.0-fca269a0b7ea` | Initial conversation UI committed |
| `3149ddf723454820a4d5a9b83c38549e` | `0.2.0-a9d389589d8d` | Performance and compact-approval follow-up committed |

The final daemon epoch is `d8f0dc3e09c34eceb8c4f0799146f4c9`. Both activations
preserved MCU boot **994520250**, firmware identity, service configuration,
credentials, selected model, default permissions and the Arduino boot default
`/var/lib/torque/device/uno-q/controller`. Final unit/settings hashes match their
baselines. Torque, LightDM, display initialization and LAN VNC remain active.
No physical LED observation is inferred from these software checks.

## Verification

- Full local suite: **482 tests, two optional skips**, successful with the pinned
  frontend environment; the required system-Python run passed with 13 skips.
- **15 focused tests passed on the UNO Q's installed ARM64 interpreter**,
  covering exact approval identity, retained drafts, picker cancellation,
  blocked-read interruption, render-event failure, cached wrapping, detach and
  voice cleanup/review.
- A real SSH terminal in isolated tmux showed the Ogre/Model header, fixed
  composer, actual directory/file-read calls with result counts and retained
  typeahead. A separate conversation requested one test write; Tab showed its
  readable content, denial was reflected in activity, and the file was verified
  absent. The harness initially rejected a line-wrapped `Not approved` label;
  the capture showed the correct denial and the assertion was corrected.
- A saved private clip replayed through the native CPU recognizer and matched
  its accepted reference. The installed UI displayed an editable transcript;
  editing and Enter returned the exact edited text. This opened no microphone,
  sent no agent prompt and establishes no new general speech-accuracy claim.

Another interactive session began on the board after these checks; its work
was left alone and subsequently completed. Final status was idle, device ready,
with no pending approval, owner or reset fault. The remaining voice presentation
work is explicitly proposed in the
[voice spec](../design-spec/2026-10-31-cli-voice-input.md#voice-presentation-follow-up-proposed),
not claimed as installed. Reopen `torque` or `torque --voice` to use the new
frontend; `--plain` retains the original presenter.
