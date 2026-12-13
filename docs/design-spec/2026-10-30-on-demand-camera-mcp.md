# On-demand camera tools for Codex

**Date:** 2026-10-30, America/Los_Angeles

**Status:** Draft. The interface and operating constraints below are proposed;
no server, camera capture, Codex configuration or deployment is implemented by
this document. The camera host and physical camera remain to be selected.

## Goal

Give Codex a dependable way to look at a designated camera on demand while
developing and checking physical hardware. The initial motivating workflow is
viewing the UNO Q's LED matrix and Waveshare display after a requested change.
The camera can provide optical evidence alongside software readback, reducing
the need for the user to take and attach a photograph each time.

The user selects the camera on the server side. A normal agent call requests a
fresh image from that configured target, without rediscovering camera indexes,
constructing capture commands or choosing an unrelated camera.

Run directly on the camera host, with a small native process or isolated
language environment. Docker is not part of the proposed installation. This
is a development tool separate from Torque's daemon and MCU controller.

## Interface decision

Use **MCP as the Codex integration**, exposing a small set of camera tools.
A tool call is how Codex invokes an operation; MCP supplies tool discovery,
schemas, invocation and results. They are complementary parts of the design.

Codex supports command-launched STDIO servers and Streamable HTTP servers.
Prefer STDIO for the initial local setup, so there is no listening port or
separate always-running HTTP service to manage. See the
[official MCP configuration documentation](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).

Keep capture logic behind a small backend interface, reusable by a diagnostic
CLI. A CLI is useful for testing device selection and framing; the MCP tool
should return the image to Codex directly rather than require a second shell
command to locate and open it.

```mermaid
flowchart LR
    C["Codex"] -->|"MCP tool call"| S["Camera MCP process"]
    F["Local camera configuration"] --> S
    S --> B["Capture backend on camera host"]
    B --> D["Designated camera"]
    B -->|"Fresh frame and metadata"| S
    S -->|"Image result"| C
```

## First-version tools

Names below are proposed public tool names, not existing installed commands.

| Tool | Input | Result |
| --- | --- | --- |
| `camera_status()` | None | Configured target alias, backend, selection/access status, configured framing and any known busy/error condition; no frame captured |
| `camera_snapshot()` | None | One newly captured image, capture identity/timing, dimensions and applied framing; bounded error if capture cannot complete |

Start with one configured target and no camera-selection argument. Normal calls
cannot supply device indexes, arbitrary stream URLs, output paths or shell
commands. Administrative discovery/configuration belongs to a local setup or
diagnostic command, outside the agent's ordinary tool surface.

Return image content in the MCP result together with a small metadata object.
Verify actual inline-image rendering and model consumption on the user's Codex client
before calling the integration complete. A filename or base64 string printed
as ordinary text is not sufficient acceptance.

Status describes discovery/access evidence, not a successful signal or framing
test. An unavailable or ambiguous configured camera must produce an explicit
error; never fall back to a laptop webcam or another device automatically.

## Server-side configuration

Keep installation-specific configuration outside the repository. A proposed
TOML shape is:

```toml
schema_version = 1
target_alias = "uno-q-bench"
backend = "SELECTED_BACKEND"
device_id = "STABLE_LOCAL_DEVICE_IDENTIFIER"
rotation_degrees = 0
max_image_edge = 1280
capture_timeout_seconds = 8
max_result_bytes = 2097152

# Optional crop in source-image pixels, checked against actual frame dimensions.
# [crop]
# x = 0
# y = 0
# width = 640
# height = 480
```

These values are proposed defaults/placeholders, not a working camera profile
or measured performance. Resolve a stable device identity where the platform
provides one. A transient numeric camera index is not a durable selection.
Reject unsupported settings and invalid crops rather than silently changing
which part of the scene Codex sees. Define crop coordinates before rotation,
then apply rotation and finally resize; report the applied transform.

The local configuration may later select a network-camera backend, but stream
addresses and credentials must remain server-side and outside Git. Do not put
credentials in launch arguments, example configuration or tool results.

## Capture behavior and lifecycle

- Keep the MCP control process available while connected, but open the physical
  camera for a requested capture and release it afterward. Persistent preview,
  recording and hot-camera operation are outside the first version.
- Allow a bounded warm-up for exposure/focus. Obtain a frame from the current
  capture operation rather than return an earlier successful snapshot. Use
  backend timestamps/queue draining where available; report the freshness basis
  and do not claim a hardware exposure timestamp when only host timing exists.
- Return capture ID, target alias, host capture time in UTC, acquisition
  duration, output dimensions, MIME type and framing metadata. Use a monotonic
  clock for durations. Do not treat clocks on different hosts as synchronized
  measurements without separate verification.
- Bound acquisition time, image dimensions and encoded size. Use JPEG for
  ordinary scenes or PNG where display text/pixel detail benefits; choose the
  encoding locally within the result budget and report any downscaling.
- Serialize capture per configured camera with a shared host-side lease across
  MCP processes. Concurrent Codex sessions must not fight over the device.
  Report busy rather than stop another camera consumer or wait indefinitely.
  A cooperative lease alone does not prove unrelated applications are absent.
- Ensure timeout, cancellation, client disconnect and helper failure release
  device handles and reap owned processes. A blocking capture backend may need
  a supervised helper so the server can enforce its deadline.

No cached-image fallback is allowed on timeout or camera loss. A stale frame
could incorrectly appear to verify a newly changed display.

## Host and backend choices still open

| Camera location | Proposed integration path | Work to validate |
| --- | --- | --- |
| Camera attached to the Mac and pointed at the board | Local STDIO MCP process with a macOS capture backend | Exact camera identity, camera permission for the actual launch process, warm-up and useful framing |
| Camera attached to the UNO Q or another SSH host | Run capture and MCP beside that camera; connect from Codex through an SSH STDIO launcher if appropriate | Actual Linux camera support/access, clean protocol transport, latency and disconnect cleanup |
| Network/IP camera | Capture from a configured source on a host that can reach it | Supported protocol, authentication, frame freshness and timeout behavior |

Choose and implement one backend first. Do not add all platform dependencies
before identifying the first camera. The earlier Mac metadata check listed a
FaceTime HD camera; this is not a decision to use it and did not test capture.

For an SSH launcher, keep stdout exclusively for MCP protocol traffic and
diagnostics on stderr; avoid a pseudo-terminal and interactive login prompts.
Use existing SSH configuration and host-key verification. This transport does
not require making a camera HTTP endpoint publicly reachable.

The macOS implementation could use a native capture helper or an already
installed capture utility behind the same interface. Select the language,
MCP SDK and backend after a small capture/permission/latency probe; no particular
library or executable has been accepted yet.

## How Codex should use it

Provide a short repository instruction after the tool is installed: when an
authorized hardware task needs visual confirmation, inspect camera status as
needed and request a fresh snapshot from the designated bench camera. Keep
Codex's configured tool permissions in force. The normal workflow should not
require the user to repeat camera-selection instructions for each image.

Codex interprets the returned image; the camera server does not need another
model, inference service or a dependency on the speech experiments. Capture
does not start/stop Arduino apps, write LEDs or change display ownership.

Report evidence precisely. MCU framebuffer readback establishes software state;
a camera frame can show visible output within its field of view. One still
image cannot establish animation cadence, successful touch input or a person's
observation. If the screen is unreadable, obscured or overexposed, report that
limit instead of inferring success from the expected software state.

A short bounded burst may be added later for animation checks. Continuous
video streaming, microphone capture, automatic recording and remote camera
administration are outside the initial scope.

## Storage and resource boundaries

Return frames from memory where practical. If a backend requires a temporary
file, use an owned temporary directory and delete its files on success and
failure. Do not build an accumulating snapshot archive or persist image payloads
in diagnostic logs. Explicit image export can be designed separately when needed.

Keep diagnostics to bounded metadata and errors. Account for multiple sessions
and MCP result overhead when enforcing the payload limit. Returning an image
puts it into the calling agent's context; absence of a server archive is not a
claim that the client or model provider never retains conversation images.

This feature should introduce no dependency on Docker, Torque's application
release, a speech toolchain or MCU firmware. Camera-specific hardware/OS setup,
if required by the selected backend, must be identified separately rather than
performed as a side effect of running `camera_status()`.

## Implementation and acceptance plan

1. Confirm camera host, physical device and desired view. Make one explicit
   capture probe, then choose the smallest working backend and MCP SDK.
2. Implement configuration validation, selection, capture deadlines, cleanup
   and per-camera ownership with a small diagnostic CLI.
3. Expose the two MCP tools and validate discovery plus actual image delivery in
   the installed Codex client. Register only the reviewed native launch command.
4. Add the concise project instruction and document setup/recovery, including
   changing the designated camera without changing the agent's tool schema.

Acceptance includes:

- The selected camera is used across restarts/reordering; missing or ambiguous
  devices never switch silently to another source.
- Status inspection produces no frame; snapshot returns a current, usable image
  and truthful timing/framing metadata within configured bounds.
- Codex can visually inspect a changed scene across two snapshots, establishing
  that the second result is not a replay of the first.
- A real bench view can distinguish the intended matrix/display content; record
  framing/exposure limits separately from the software capture check.
- Busy devices, overlapping clients, timeout, disconnect and helper crashes
  leave the camera available again without killing unrelated consumers.
- Malformed settings, crop limits, image/result size limits and protocol stdout
  isolation are checked. Repeated captures leave no growing temporary archive.
- Measure startup, capture-to-result latency, idle/peak memory and residual
  processes on the selected host. Set performance targets from that probe;
  the timeout above is an upper bound, not a latency promise.

The initial implementation and rollout must preserve the concurrently developed
[Waveshare display work](../journal/2026-10-24-compact-dsi-display.md) and existing Torque
service/boot configuration. Record implementation evidence in a later journal
entry; this file remains a design until those checks have actually passed.
