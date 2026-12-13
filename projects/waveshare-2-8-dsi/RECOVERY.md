# One-shot recovery rehearsal before display activation

**Current state:** The first administrator attempt stopped at `CONTROL_STAGED`
because EFI variable storage is mounted read-only. The control entry and backups
exist, but no one-shot was selected and no reboot occurred. Original boot files
and defaults are intact. The panel module remains unloaded.

**The direct-EFI commands below are historical and must not be rerun on this
board.** Use the reviewed [file-store continuation](RECOVERY-FILE-STORE.md).

The first rehearsal uses the **existing kernel, initrd and firmware-provided
device tree**. Its new entry changes only the title. It is named outside the
normal default-entry pattern. This tests the boot-selection and return path on
the already working configuration before introducing display changes.

`prepare_tree.py` has separately compiled a panel DTB for the exact installed
UNO Q base: CCI bus 0 at 100 kHz, panel at `0x45`, two DSI lanes, reciprocal
graph endpoints and disabled USB-C DisplayPort bridge. Goodix at `0x14` stays
disabled for the first image gate. An optional marker-only control DTB was also
compiled and audited; **the first rehearsal does not install or use that DTB**.

## Verified preparation

- Both overlays compile without warnings. Fourteen offline checks pass.
- The control-entry payload has SHA-256
  `b8efbf7bad14e6317eec28dd930ed91cf40af434e2b67877a656fa5e5f52391e`.
- Trial ID is `fb529266fba1a25a`. Both trial entry names are excluded from the
  existing Linux default pattern.
- Existing kernel/initrd, DTBs, loader files, Torque service, package database
  and user settings are hashed. Arduino's default remains
  `/var/lib/torque/device/uno-q/controller`; `app ps` also reports the Base
  Controller running. Its `default: false` listing is not the default-selection
  authority; `properties get default` supplies that value.
- `boot_trial.py inspect` reports `READY_FOR_CONTROL_REHEARSAL`. No one-shot or
  persistent EFI default override is present.
- The boot loader reports one-shot selection support. Its actual consumption
  and fallback are **not yet accepted**; those are the next two observed boots.
- The user's Anker Nano A1653 is rated for 5 V / 3 A output, matching the planned
  supply rating. Loaded-screen stability remains untested.

The [tree plan](evidence/tree-plan-2026-10-30.json) records hashes, graph checks,
the exact audited property differences and protected-file baseline. The
published static DTBs do not prove what firmware fixups may be applied at boot.
The first rehearsal therefore keeps the firmware-provided tree. Raw runtime FDT
access was refused for the ordinary account; no privilege change or raw FDT
copy was attempted.

## Run the two rehearsal boots

These are explicit administrator operations, outside `torque.service`. The
existing unattended runtime-update grant does not cover `bootctl` or reboot.
Noninteractive sudo requires a password for these commands, so use the user's
normal SSH terminal; enter any password only into that terminal.

1. In the existing normal `arduino` SSH shell, run:

   ```bash
   sudo python3 -I ~/torque/projects/waveshare-2-8-dsi/boot_trial.py rehearse --reboot
   ```

   This freezes a protected helper/plan and backups under
   `/boot/efi/torque-dsi-trial/fb529266fba1a25a/`, creates the new control entry,
   verifies that only its one-shot selection is set, and reboots. It does not
   install the panel DTB, a display entry or any module. Existing boot files,
   the persistent default and service configuration remain intact. The SSH
   connection will close during reboot.

2. Reconnect normally. After Torque/controller readiness returns, run:

   ```bash
   sudo python3 -I /boot/efi/torque-dsi-trial/fb529266fba1a25a/boot_trial.py finish-control --reboot
   ```

   This requires the control entry to be selected, a new Linux boot ID, no
   pending one-shot selection, unchanged original files and boot defaults, and
   an idle/ready Torque controller. It records the observed control boot and
   performs an ordinary reboot without setting another one-shot selection.

3. Reconnect again. Read the result without sudo:

   ```bash
   python3 -I /boot/efi/torque-dsi-trial/fb529266fba1a25a/boot_trial.py inspect
   ```

   Acceptance requires `RECOVERY_REHEARSAL_PASSED`: the original normal entry
   selected in a third distinct Linux boot, no one-shot/default override, the
   expected kernel, intact original files, and Torque/controller readiness.
   MCU boot IDs naturally change across these reboots; the firmware is not
   uploaded or replaced.

The helper refuses active turns, pending approvals, maintenance and owned or
unready devices. It reports conflicts without cancellation. Repeating an
already started rehearsal refuses another selection/reboot. If a command fails,
retain its output and inspect the recorded phase instead of rerunning it.

## Recovery and restoration

The persistent normal entry and firmware tree are never overwritten. The test
entry is consumed through `LoaderEntryOneShot`; systemd-boot's documented
semantics remove a one-shot selection after reading it. The observed rehearsal
must verify that behavior on this board before a display-modified boot.

If a later one-shot display trial fails before SSH returns, the intended offline
recovery is one physical power cycle, returning to the untouched original
default. There is currently no UNO Q USB data or serial connection visible on
the Mac. Do not claim this recovery path is validated until the rehearsal has
actually passed, and do not activate the display while the gate is incomplete.

For a failed **control rehearsal**, stop and report the last observed phase;
do not repeat the selection command or improvise edits to boot files. The
original entry, loader configuration and configured DTB are backed up in the
protected trial directory, and their source files remain in place.

Restoration after a completed rehearsal requires no kernel, initrd, module,
service or boot-default rewrite. Its new control entry, helper, receipt and
backups are retained for evidence; their eventual cleanup is a separate explicit
operation. The next display trial still needs a reviewed activation procedure
and explicit authorization. This helper has no display activation operation.

Sources: [systemd-boot 257 boot interface](https://www.freedesktop.org/software/systemd/man/257/systemd-boot.html),
[loader.conf default selection](https://www.freedesktop.org/software/systemd/man/257/loader.conf.html),
[Anker A1653 output specifications](https://www.anker.com/products/a1653-usb-c-portable-charger-5000mah).
