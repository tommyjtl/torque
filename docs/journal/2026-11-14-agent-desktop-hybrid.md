# Agent desktop Hybrid migration

Date: 2026-11-14. Status: installed on the validation UNO Q and subsequently
selected as the native frontend default by the user. The [migration plan](../design-spec/2026-11-14-agent-desktop-migration.md)
defines the longer-term cutover gates.

The implementation keeps the current Modular model/endpoints, libfx, voice
transport, permission modes and agent loop. agent-desktop 1.3.1 supplies bounded
accessibility observations and headless semantic click/type behind the existing
Torque authorization and image/identity guards. Continuous paths, client-pixmap
capture, terminal policy and managed-paint save/checkpoint logic remain in place.
No OS packages, firmware or Arduino apps were installed or started.

## Implementation

`agent_desktop_backend.py` verifies the pinned native executable, supplies only
the graphical-session environment, bounds child output/time, parses JSON contract
2.6 and supports cancellation without automatic retry. The matching CLI/helper
and Apache license are installed privately under
`projects/desktop-control/vendor/agent-desktop/1.3.1/`. Preparation is idempotent
and refuses to overwrite a changed release. Task ref namespaces have no tracing
manifest and are removed only after their child is reaped.

`desktop_backend.py` binds numeric X11 clients to opaque accessibility window IDs
using PID/start-tick/boot, exact title, client/frame geometry and uniqueness in
both inventories. Unproven or truncated inventories withhold semantic actions.
Current trees are limited to 256 nodes/24 KiB; incomplete reads cannot prove
absence or advertise mutations. Secure field content is withheld. Old trees do
not accumulate in model history or operational logs.

The additive `element_click` and `element_type` contracts require the current
observation ID and a qualified actionable ref. Existing v1 calls remain valid.
The same single-use permission digest, pixel freshness, focus and human-input
checks apply before dispatch. A safe, confirmed non-delivery can trigger a fresh
observation; unsafe or uncertain outcomes stop without replay through another
backend. A failed post-action read does not erase prior effects.

The reviewed Little Macintosh recipe verifies release 0.1.11's manifest and
launcher entrypoints, invokes Python directly with the correct cwd, and refuses
an occupied port/profile or changed `latest`. The known shortcut maps to the same
recipe; arbitrary shell launchers remain blocked. Process-generation-checked
descendants identify its Chromium window across the GTK chooser handoff.

One repeat exposed a chooser-to-browser focus race. The guard stopped that run
without replaying its click; its fresh test browser was subsequently closed by
verified window control. The fix permits a read-only metadata transition only
to a verified descendant of the launched recipe, with unchanged pointer and no
held input. It does not refocus or dispatch another action. Foreign focus and
human input retain the stop/handoff behavior. The corrected live handoff and
late reads of the old chooser were then validated.

## Software and GUI checks

- The full repository suite passed 806 tests with 16 optional skips. The 23 new
  backend/recipe checks also passed on ARM64. They cover transport bounds and
  reaping, cancellation, duplicate/partial identities, stale refs, unsafe retry
  disposition, recipe pinning and owned versus foreign window transitions.
- Twenty of twenty fresh GTK fixtures launched by the operator harness passed.
  Their GUI calls used the real Torque broker: focus, complete tree, one exact
  counter increment, exact typed-field
  readback, rejection of an old observation, and normal fixture closure. The
  first task also verified a continuous drawn triangle in captured pixels.
  No model/audio calls were made, and no leases/approvals remained.
- Median combined click plus fresh image/tree verification was 1,601.932 ms;
  text was 1,667.244 ms. Maximums were 1,656.078 and 1,733.605 ms respectively.
  These 20-run local measurements do not establish autonomous model latency or
  a p95 guarantee. They exceed the initial one-second target, so the default
  was initially left unchanged. The user subsequently requested the default
  switch described below; no new latency improvement is implied.
- Little Macintosh opened through its native chooser, accepted semantic System
  7.5.3 selection and handed off to its own fullscreen Chromium process.
  The 640×480 scoped capture showed the booted System 7 desktop. Chromium had no
  proven accessibility binding in this configuration and used visual fallback.
  The owned browser and server exited after normal window close. A corrected
  repeat verified read-only focus transition and old-chooser-read recovery.
- At the user's request, Hybrid opened a fresh rgbPaint document in Auto mode,
  selected its brush, drew a house through actual GUI input and saved it. The
  360×240 PNG contains 616 ink pixels and 100% expected-outline sample coverage.
  The saved file and app capture were inspected. The task took 7.915 seconds,
  left its saved result visible and released all task leases/approvals. rgbPaint
  had no usable accessibility binding in this run, so its drawing/save operations
  exercised the retained visual/X11 fallback. No image pixels were injected.

The [saved house](../../projects/desktop-control/evidence/agent-desktop-migration-2026-11-14/rgbpaint-house.png)
and [rgbPaint receipt](../../projects/desktop-control/evidence/agent-desktop-migration-2026-11-14/rgbpaint.json)
are separate from a person's physical observation of the display. MacPaint input,
general Unicode typing, extra pointer/scroll tools, a C/MCP transport, a new model
and automatic default promotion are outside this rollout.

## Runtime activation and rollback

The SDK was prepared from a frozen copy of installed release
`0.2.0-d636f5ec077b`, changing only
`packages/session/src/torque/desktop_contract.py`. Unrelated checkout changes were
excluded. Normal-account updater transaction
`5a71bf9a58cb4cf99e224572469fe209` committed release `0.2.0-f0ea4c944bd5` and
verified its new daemon epoch, readiness, unchanged MCU boot, boot default and
service configuration. Model/settings and credential availability were preserved.
No firmware upload or inference was part of activation.

Project sources were hash-reviewed and activated only while desktop tasks were
idle. The private receipt/source/backups are under
`projects/desktop-control/runtime/agent-desktop-migration-20261114/`. Project
changes after the contract activation required no further service restart.

The [final audit](../../projects/desktop-control/evidence/agent-desktop-migration-2026-11-14/final-audit.json)
matched all 19 deployed project files and the installed SDK contract to the
reviewed local sources. Service/settings/boot/session/model/permission and
credential-readiness checks matched the updater baseline; no approvals or desktop
leases remained. The saved rgbPaint process was still running. Root storage had
460M free and the separate home pool had 9.4G free; no release/cache GC was run.

The native frontend now defaults to Hybrid, so the existing Torque Desktop and
Torque Voice icons use it on the next launch. Choose `--desktop-backend legacy`
for rollback. Icon entrypoints and service/boot configuration are unchanged.
A mode change does not replay an uncertain task or close
an open drawing. The legacy source backup and prior managed runtime remain
available; interrupted updater activation uses the normal recover command.

## User requested launcher default

After the initial opt-in rollout, the user explicitly requested that opening
Torque Desktop use agent-desktop. The frontend's default backend was changed
to `hybrid`, and the installer now writes that selection explicitly for future
launcher installs. The existing icons already delegate to the same frontend,
so their trusted files and launch arguments were preserved. Explicit `legacy`
still overrides the default. Existing sessions keep their selected backend until
reopened. Verification parses the installed frontend's arguments without
starting GUI, voice, microphone or model sessions.

All four installed Desktop/Voice shortcuts resolved to Hybrid in the
[non-launching verification](../../projects/desktop-control/evidence/agent-desktop-migration-2026-11-14/launcher-default.json),
and explicit legacy override remained valid. The 806-test suite passed again
with 16 optional skips. This follow-up changed two project Python files and
required no managed-runtime update or service restart.
