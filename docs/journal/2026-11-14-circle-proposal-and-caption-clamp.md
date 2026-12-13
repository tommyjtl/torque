# Circle proposal failure and two line captions

The reported Torque Desktop circle task opened rgbPaint and selected its brush,
then stopped in planning. Its log records an invalid envelope with 2,048 completion
tokens (the configured limit), followed by one correction rejected against the
`draw_path` argument schema. No `draw_path` tool dispatch occurred and no save was
verified. This was not an agent-desktop mouse-delivery failure. The raw rejected
proposal was intentionally not logged, so the exact offending argument cannot
be reconstructed from that session.

The planner now advertises a maximum of 32 control points, requests concise
circle paths and provides pixel-scale information for rectangular coordinate
frames. The existing executor's 64-point contract is unchanged. Output-limit
responses are explicit pre-dispatch failures; argument failures expose only the
safe field name for the existing single correction. No coordinates, typed text
or provider reasoning are added to operational logs. Unsafe/dispatched actions
are not retried, and the original circle request was not replayed.

Planning-only probes used the existing Modular model/endpoint and a synthetic
360×240 blank canvas. All five responses across two staged prompt variants were
schema-valid paths with 17–24 points and no correction. Circle geometry was still
inconsistent: only two met the probe's pixel-aspect tolerance. These small checks
establish proposal-format improvement, not accepted circle accuracy or physical
drawing. No GUI input was executed by the probes. Their reports are under
[circle-caption evidence](../../projects/desktop-control/evidence/circle-caption-2026-11-14/proposals-pixel-space.json).

The user also requested a two-line limit per speaker. Both caption rows now show
the newest text within two wrapped lines, with a leading ellipsis. Clipping is
presentation-only; the full bounded transcript/context is retained. Error and
approval text are separate, and a shell approval command remains fully reviewable.
Normal captions no longer create a large scrolling input surface over the canvas.

Native Pango/Cairo checks rendered wide, narrow and Unicode/newline cases without
opening a window or starting audio/model sessions. The wide and narrow cards are
92 px high, with two lines per speaker; Unicode cases use at most two. The
[wide preview](../../projects/desktop-control/evidence/circle-caption-2026-11-14/caption-wide.png)
uses synthetic text. Seventeen UI checks and three planner checks passed on the
UNO Q, and the full local suite passed 811 tests with 16 optional skips.

Seven hash-reviewed project Python files were installed as the normal board user.
No SDK/service update, firmware, boot, model endpoint or permission change was
made. Existing frontends keep their imported code until reopened; the updated
layout and diagnostics apply on the next Torque Desktop launch. The existing
voice session/application was not stopped as part of this work.
