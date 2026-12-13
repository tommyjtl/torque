# First one-boot display trial

**State:** Ready for administrator boot/load commands. No display boot has
occurred, and the panel module is not loaded. The user accepts the existing
LightDM configuration for this test; a text console remains a suitable later
application. No display-manager service/configuration change is included.

## Recovery evidence and prepared artifacts

The [actual rehearsal](evidence/recovery-passed-2026-10-30.json) reports
`RECOVERY_REHEARSAL_PASSED`: the control entry booted, the one-shot was consumed
in both runtime EFI and the stored file, and the following normal reboot
selected the original entry. The variable store returned to its original
304-byte checksum. Original protected files/defaults, runtime release and
Arduino's Base Controller boot selection remain intact. MCU boot IDs changed
normally across the two authorized reboots; readiness returned.

Read-only inspection found one non-chosen property difference between the
published configured DTB and the working firmware tree: `/memory@40000000/reg`
contains three live RAM regions (48 bytes), versus one in the published DTB.
The display candidate preserves that exact live geometry. It does not copy
runtime `/chosen` contents, entropy or credentials. Other published non-chosen
properties match, and unexpected differences abort preparation.

Twelve [display checks](evidence/display-plan-2026-10-30.json) pass, including the
recovery proof, preserved memory, CCI bus 0 at 100 kHz, panel `0x45`, reciprocal
display graph, two lanes, disabled USB-C DP bridge and disabled touch. The
existing driver supplies the 480×640 RGB888 timings. Space on the EFI partition
was checked: approximately 316 MiB available. The helper requires 2 MiB free.

| Artifact | SHA-256 |
|---|---|
| Display DTB | `ef7f939847f6152214398353528a9756cb77209c03aacbe612a23205d9ebf7ce` |
| Display entry | `81e42d88b222de171c04b6841ded0a97ce5144929906b9907c8defee8e86f60c` |
| Kernel module | `06ea129efa2f1d7ff4ae0772a389434cb0ca24e1680621ad61f2f71835a7c2c6` |
| Frozen display plan | `5a55c68175db92de6c2592670981348136088ac771090f5ce548db626a592e5e` |
| Reviewed recovery core | `74731a77a215535b17957b5542c5f3f5fe56981c718ea69d949ce87560f4d5a1` |

The helper executes only the exact checksum-verified recovery-core bytes and
freezes that core under the protected trial directory. There are no imports
of mutable project code after the test boot.

## Boot and load

1. From the normal `arduino` SSH shell:

   ```bash
   sudo python3 -I ~/torque/projects/waveshare-2-8-dsi/display_trial.py boot --reboot
   ```

   This checks idle/ready state and the successful rehearsal, then stages the
   display DTB, module, helper/core, plan and entry under the protected trial
   namespace. It backs up the variable store outside the repository and selects
   the new entry through the already tested file-backed one-shot mechanism.
   It leaves the normal entry/default, kernel/initrd, Arduino presets and
   configured DTB intact. It reboots once. The panel module is not loaded yet.

2. Reconnect over SSH, then run the frozen helper:

   ```bash
   sudo python3 -I /boot/efi/torque-dsi-trial/fb529266fba1a25a/display_trial.py load
   ```

   This requires the expected test entry, marker, new Linux boot and consumed
   runtime/stored selection. It verifies module identity and running-kernel
   compatibility, then calls `insmod` once, without force flags. The module is
   not installed under `/lib/modules` or included in any initramfs/startup list.
   Existing LightDM remains in place; no raw framebuffer write or GUI change is
   performed. The screen may acquire a login view or console after binding.

   A `DRIVER_BOUND` result requires the driver at the actual device-tree-backed
   `0x45` client, a connected DSI connector offering 480×640, and its backlight
   interface. It also requires the same Torque epoch/release and MCU boot as
   before loading. A registered module by itself cannot satisfy acceptance.
   The helper never reports a person's observation of an image.

3. Observe the physical screen and report whether it lights and what appears.
   Stable colors/text, brightness, touch and cold-start validation remain
   separate later gates. The first trial will not show the live early boot
   sequence because the driver is loaded after Linux/SSH startup.

If the load fails or remains unbound, keep the output. The helper records the
attempt and bounded kernel diagnostics; it does not reload, reinitialize the
panel repeatedly, restart services or cancel other work to make a test fit.
Read-only inspection is available through the same helper's `inspect` action.

## Return to normal

With SSH available, use:

```bash
sudo python3 -I /boot/efi/torque-dsi-trial/fb529266fba1a25a/display_trial.py return-normal --reboot
```

This clears only a matching pending display selection, if one remains, and
reboots normally. A foreign selection is refused. The original entry/default
was never replaced, and the trial module has no startup installation. The
helper can subsequently report `NORMAL_BOOT_RESTORED` only after a new boot
with the original entry, no trial marker/module, no remaining selection and
controller readiness. Repeated reboot requests are refused.

If the test boot fails before SSH returns, one physical power cycle is the
intended offline fallback to the unchanged original entry. The preceding
rehearsal observed one-shot consumption and normal return on this firmware;
the first display-modified boot itself remains unvalidated. Do not apply
another trial selection while investigating an unexpected outcome.

## Software validation

The final suite passes **383 tests, 2 skipped**. Added checks cover unconsumed
selections/wrong trees, source integrity, failed/repeated module loads and
controller continuity. `display_trial.py inspect` reports
`READY_FOR_DISPLAY_BOOT` with original files intact, no pending selection and
no module loaded. Physical-image acceptance remains pending.
