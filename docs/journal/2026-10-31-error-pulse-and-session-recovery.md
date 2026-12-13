# Error pulse and saved-session recovery

The user requested a centered 3 × 3 pulsing error cue in place of the static
cross, matching idle Heart Pulse's cadence, and diagnosis of an
`Unexpected end of JSON input` error after a matrix prompt.

## Error cue

The Linux status renderer now caches error animation in MCU slot 3 alongside
standby (slot 1) and working (slot 2). The nine pixels occupy zero-based columns
5–7 and rows 2–4, centered on the idle heart's (6, 3). All nine share its center
brightness envelope: 28 frames at 50 ms, a strong first beat and weaker second
beat, peak level 5. The static fallback has the same footprint. Foreground
ownership, retained scenes, maintenance and failed-reset gates are unchanged.

The complete Python suite passed: 393 tests, two skipped. Tests cover uniform
nine-pixel geometry and matching Heart Pulse brightness at several peaks,
cached transitions, waiting playback stop, and cache replacement after a
foreground program releases ownership.

A finite Board API preview sampled 57 MCU framebuffer snapshots over 5.6
seconds. All matched the nine-pixel footprint, uniform per-frame brightness,
playing slot 3 and unchanged MCU boot; sampled levels were 2, 3, 4 and 5.
After release, status returned to standby, playing slot 1, with no device owner.
This is software framebuffer readback, not optical confirmation from the user.

## Saved conversation failure

The resumed session `wrun_01M5SZNPJ1F83VJ1M9BV9WTZ26`, created October 25,
contained two zero-byte JSON records under `/var/lib/torque/sessions`:

- `events/wrun_01M5SZNPJ1F83VJ1M9BV9WTZ26/wrun_01M5SZNPJ1F83VJ1M9BV9WTZ26-evnt_00000000000000000000000530.json`
- `steps/wrun_01M5SZNPJ1F83VJ1M9BV9WTZ26/wrun_01M5SZNPJ1F83VJ1M9BV9WTZ26-step_01M6855X2ZAV0VSZ0F81GVW8FR.json`

Their modification times were October 31 at 04:58:38 UTC. Reading the damaged
history failed before the new matrix request could execute. An interrupted
write is consistent with the evidence; its exact cause is unproven. The typo
in the user's prompt does not explain the malformed stored JSON.

The damaged history was preserved without edits. A normal model compatibility
test passed both bounded text and harmless nonce-tool probes for
`MiniMaxAI/MiniMax-M3.1-Flash`. A fresh, text-only conversation with ask
permissions returned exactly `TORQUE_RECOVERY_OK`; current session became
`wrun_01M69J10ZP4BB2NEX89217899X`, outcome `end_turn`. No libfx code or permission
checks were changed. This recovers the current conversation; it does not
repair the old records or claim to prevent interrupted persistence writes.

Reopen any interactive Torque frontend still connected to the old daemon:
`/exit`, then `torque`. The failed hardware request was not automatically
replayed. `/new` can explicitly start a fresh conversation in future.

## Narrow Linux deployment

The working tree contained unrelated changes. A reviewed source was built at
`/home/arduino/.cache/torque/reviewed-error-pulse-20261031` from active release
`0.2.0-9ed93a142a1d`. Exactly four application files differed: `animations.py`,
`status_display.py`, `assets/status.json`, and the error-cue paragraph in
`docs/cli.md`. The design and journal updates here are checkout documentation.

The normal-account unattended updater committed transaction
`fa19a1e0f94f4cc0b019db85a6f3f934` to release `0.2.0-5cfc22cd58b1`.
Daemon epoch changed from `0dc85b309bbc4602885121102813805e` to
`65d1668bdbbc4d0fb2f56884afcee843`. MCU firmware remained 0.4.0, protocol 1.3,
boot ID 647353639. There was no firmware upload or Arduino app switch.
The updater verified service configuration, Arduino boot default and settings
preservation. Display, LightDM, direct LAN VNC and Torque remained active;
the App Lab GUI autostart override still had `Hidden=true`.
