# Waveshare 2.8-inch DSI driver preparation

**Current result:** the screen works, and the user confirmed the login image
returns automatically after reboot. Display startup is verified; direct
password-protected LAN VNC is active, enabled on boot and reachable from the Mac. See
[boot and Mac connection instructions](BOOT-AND-VNC.md). Earlier trial/recovery
sections below are retained as development history; the persistent installation
supersedes their one-shot/default and package-database assumptions.

This Linux-side project prepares an external panel module for the validation
UNO Q's exact kernel, `7.0.0-g122c2c22d838`. The default compile and offline tree
commands do not load modules, install OS packages, change live boot files or
start an Arduino application. They do not use or flash the MCU. The separate
administrator recovery helper can publish a control entry and request the
explicit rehearsal reboots described below.

**Compile status:** passed on the validation board. The ARM64 module's kernel
identity matches the running build; module SHA-256 is
`06ea129efa2f1d7ff4ae0772a389434cb0ca24e1680621ad61f2f71835a7c2c6`.
See the [receipt](evidence/compile-2026-10-30.json) and
[build log](evidence/compile-2026-10-30.log). Runtime activation is pending.

The connected panel has not yet displayed a test image. Compilation is separate
from driver activation and physical image/backlight/touch acceptance. See the
[connected-board baseline](../../docs/journal/2026-10-30-waveshare-arrival-and-baseline.md)
and [bring-up plan](../../docs/design-spec/2026-10-26-compact-dsi-bring-up.md).

**Device-tree preparation:** fourteen offline checks now pass, including exact
graph links and exclusion of trial entries from the normal boot default. Both
overlays compile without warnings. The [recovery procedure](RECOVERY.md) and
guarded `boot_trial.py` are staged on the board. The first control boot keeps
the existing firmware-provided tree. The first administrator attempt staged
that entry, then stopped before reboot because runtime EFI storage is read-only.
The [file-store continuation](RECOVERY-FILE-STORE.md) now uses the board's U-Boot
variable-store format, backing it up and preserving every existing encoded
record while adding only the trial one-shot selection. Its read-only preflight
passes; no live variable-store write or rehearsal reboot has occurred yet.
Tests include guards for busy work, changed artifacts/defaults, repeated reboot
requests, observed fallback and U-Boot reference-writer compatibility.
**Recovery status:** the user completed the two reboot steps. The actual
inspection reports `RECOVERY_REHEARSAL_PASSED`, with the original entry/default,
no remaining runtime/stored selection and the original variable-store checksum.
The [first display trial](DISPLAY-TRIAL.md) is prepared with the working firmware
RAM map preserved. It remains a one-boot test, with a separate module load after
SSH returns and no changes to the existing LightDM configuration.
Final suite: **383 tests passed, 2 skipped**. Display activation and physical
image acceptance are still pending.

## Source and compile-stage changes

`upstream/panel-waveshare-dsi.c` is Raspberry Pi's GPL-2.0 source, downloaded
from [rpi-6.12.y](https://github.com/raspberrypi/linux/blob/rpi-6.12.y/drivers/gpu/drm/panel/panel-waveshare-dsi.c).
SHA-256:
`9d6503a2bb10abb5d85b82bf575e9a0d87af5e39dfbcce6ff2c290eb5904140f`.
Its copyright and license notices are preserved. The buildable copy keeps the
upstream timings, DSI flags, I2C register operations and supported-panel table.

The small compile-stage port:

- Returns I2C failures from initialization, enable/disable and backlight control.
- Resolves the DSI host before initialization, avoiding repeated panel resets
  while waiting for a host to appear.
- Returns `-ENOMEM` if mode allocation fails.
- Removes the panel and returns an error if DSI attachment fails.
- Leaves physical dimensions unspecified rather than publishing the upstream
  generic 154×86 mm size for this 2.8-inch screen.

No startup retry service or broad driver patch has been introduced. Runtime
behavior and Qualcomm CCI interoperability remain untested. The supplied
upstream source can be compared directly with the buildable copy.

## Private build

On the board, as the normal `arduino` user, outside `torque.service`:

```bash
cd ~/torque/projects/waveshare-2-8-dsi
python3 prepare.py
```

The system-wide prerequisite installation was authorized, but `sudo -n` refused
it because a password was required. The fallback downloads the same reviewed
22 packages from the configured public Debian/Arduino repositories, verifies
their metadata hashes, and extracts their data into `.tools/`. It runs no
package maintainer scripts and registers nothing in the OS package database.
The former speech toolchain is not restored or used.

The exact header archive is additionally pinned to SHA-256
`4d1fb6b7f3b7633ac8d42b5c1d4638bccfc81a09e6a62c845f0609be264a82d6`.
Package versions and hashes are recorded in `packages-lock.json`; subsequent
builds require those versions and hashes. The project allows at most 100 MiB
of compressed downloads and requires 600 MiB free before extraction. Builds use
one job. Downloads, extracted tools and build products stay under this project.
The board already has GCC 14's `cpp` backend; a private symlink lets the
relocated compiler use that matching installed executable. Its version and
checksum are recorded with the build.

The script checks the module's kernel identity and ARM64 ELF header. Its
before/after receipt compares the runtime release, daemon epoch, MCU boot,
device readiness/ownership/display intent, service state, hardware configuration
and hashes of the package database, user settings and UNO Q boot files. Settings
contents and environment variables are never recorded.

Outputs are `build/panel-waveshare-dsi.ko`, `build.log`, `baseline.json` and
`build-result.json`. A successful compile does not establish that Linux can
bind the panel or that an image is visible. Activation still needs a validated
UNO Q device tree, a restore manifest, verified recovery and separate explicit
authorization.
