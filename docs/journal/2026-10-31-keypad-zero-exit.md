# Reserve 0 for game exit

**Date:** 2026-10-31, America/Los_Angeles; board timestamps are November 1 UTC.

The user could not find Escape on the Keychron K0 and explicitly requested that
Torque always tell the agent to use **0 for exit**. Agent game instructions and
both the input and screen-game skills now reserve `KP0` for a project-local exit,
show `0 exit` in the legend, and retain Escape as an additional exit. Ordinary
`0` is handled where a window/input source exposes it. This does not bind 0
globally, remap keyboard firmware, cancel Torque sessions, or make numeric input
quit unrelated applications.

The shared screen-game controls helper exits on a zero press edge, not release
or autorepeat. The 2D and 3D starters also handle ordinary/window numpad-zero
events, and their titles/legends use 0. The input skill's matrix paddle reference
and keypad API example use the same convention. Existing application-specific
bindings are not globally rewritten; the current collector was updated explicitly
with its helper, window-zero handling, legend and README. Its prior files remain
under `projects/keypad-3d-collector/before-zero-exit-20261101/` on the board.

On-device synthetic project-local `KP0` input caused both actual screen starters
to exit early and close their input contexts, before their 15-second deadline.
Synthetic `0`/Escape presses also selected exit; release/repeat did not. These
tests did not inject OS keyboard events or read the physical keypad, and do not
claim a new person's physical-zero-key acceptance. The collector's existing
offline behavior checks passed. All 452 repository tests passed, with two skips;
both skill validators and whitespace checks passed. Trial scripts and software
captures are retained under `projects/zero-exit-trial-2026-11-01/`.

The frozen updater source was based on the active release, changing only the
reviewed game-exit routing and seven input/screen-skill files. Unrelated checkout
changes and application dependencies were excluded.

Initial transaction `dd5cc9fbd6aa40f9b77243453d85ca6c` timed out during graceful
daemon shutdown before changing `current`. Its attempted restoration also hit
the stuck shutdown. No game or model turn was active. The already-delegated
`sudo -n /usr/bin/systemctl restart torque.service` restored the existing release,
then `torque update recover` completed rollback bookkeeping and readiness was
confirmed. No sudo policy, service configuration, firmware or other service was
changed. A fresh preparation reused the same reviewed target for retry. The
shutdown issue was not patched as part of this input convention change.

Retry transaction `692a68eb07e3409386c692c227bd90a7` encountered the same
shutdown failure before switching releases. Further activation attempts were
stopped. The same delegated restart and normal `recover` restored the existing
runtime, with rollback epoch `25a074457f644e4bbfa1dd0c6652e0a8` and ready device.
The packaged zero-exit update remains prepared in source rather than
being represented as deployed.

To fulfill the user's persistent-agent preference without another release
activation, the convention was added to the board workspace's `AGENTS.md`, which
the engine reads for new turns and runtime updates preserve. Existing workspace
instructions were backed up and retained. It explicitly covers generated screen
and matrix games, zero press-edge exit/cleanup/legend, Escape as an alias, no
global remap, and adapting older Escape-only starters. It points to the updated
screen starter copies inside the user workspace. The current collector already
has the new exit handling. The active packaged release stays
`0.2.0-a16ff36aec92`; shutdown recovery needs a separate runtime investigation.

A read-only turn on the restored runtime correctly answered that **0** exits
by default, handling `KP0` and ordinary numpad zero where available. This verifies
the persistent workspace instruction is picked up by the live Torque agent.
