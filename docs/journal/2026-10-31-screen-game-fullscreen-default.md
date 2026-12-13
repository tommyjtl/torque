# Fullscreen by default for screen games

**Date:** 2026-10-31, America/Los_Angeles; device timestamps are November 1 UTC.

The user requested that games fill the display when opened. The screen-game
skill now instructs generated games to start fullscreen at the current desktop
size/orientation, with an explicit `--windowed` escape hatch for debugging or a
windowed request. This affects game windows, not desktop rotation or boot setup.

## Implementation

The pygame-ce starter uses `display.set_mode((0, 0), FULLSCREEN)` and adopts the
returned surface dimensions for layout and simulation bounds. The Raylib helper
creates a hidden window, calls `toggle_borderless_windowed()`, then shows the
desktop-sized window and records its actual dimensions. Setting the Raylib
borderless config flag alone did not work in this installed build; a desktop
screenshot caught the remaining decorated 440×320 window during the first trial.
The final implementation uses the verified runtime toggle instead.

The shared argument parser exposes `--windowed`; `--width` and `--height` select
the debugging window size. Preview and metrics include fullscreen intent/state,
and live metrics include the actual created dimensions. Escape and existing
finite-duration/input cleanup remain available. Fullscreen does not authorize
launching a game that the user only requested to build.

## Existing collector

The user's generated `projects/keypad-3d-collector/game3d.py` now calls the same
Raylib window helper, and its copied shared helper and README were updated.
Original project files are preserved on the board in
`projects/keypad-3d-collector/before-fullscreen-20261101/`. Its simulation and
gameplay were preserved. No running project was cancelled or stopped for this.

## Verification

The desktop was 640×480 landscape at inspection. Finite six-second `torque run`
trials and independent X11 desktop captures verified:

- pygame-ce starter fills 640×480, without title bar, panels or dock visible.
- Raylib starter fills 640×480 using the corrected helper.
- Raylib `--windowed` retains a decorated 440×320 debugging window.
- The actual collector fills 640×480 and completes at approximately 60 updates/sec.

The two fullscreen starter runs retained approximately 62 and 60 loop updates/sec
respectively. These are short software timing/capture checks, not optical FPS
or a claim of physical-control acceptance. Input was explicitly disabled for
these layout trials. `xrandr --current` output matched before and after the
starter trials, preserving display resolution and rotation.

The collector's existing offline checks for input mapping, state changes,
collection and rendered positions passed. All 452 repository Python tests passed
with two skips, the skill validator passed, and whitespace checks passed.
Screenshots, logs, metrics and display-preservation evidence are retained under
`projects/fullscreen-trial-2026-11-01/evidence/`.

## Deployment

Frozen source was based on active release `0.2.0-bcc6234fe2c9`, with exactly
five changed skill files: the entrypoint, the two game starters, their common
helper, and the desktop-runtime reference. Unrelated working changes were not
included. The normal-account external updater prepared and committed transaction
`b368604e06234be4ad02e30936756213`, activating `0.2.0-a16ff36aec92` with new
daemon epoch `1d3ef80a1b184c80bb63f86d61348d9e`.

Updater verification preserved MCU boot, boot default, service configuration and
user settings; no firmware upload occurred. Installed starter previews confirm
fullscreen defaults to true and `--windowed` sets it false. The collector project
edit is separate preserved user-project data, not an in-place release change.
