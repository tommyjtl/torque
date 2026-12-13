# Bring up the purchased 2.8-inch DSI display

**Date:** 2026-10-26, America/Los_Angeles

**Status:** Functional bring-up plan. Purchase confirmed by the user; hardware
has not been connected or validated. Linux inspection was read-only.

## Goal and scope

Make the purchased Waveshare `2.8inch DSI LCD` (SKU 22028, Amazon ASIN
`B0B2LKQ2QB`) show a stable image on UNO Q, then validate backlight and touch.
The user accepts either a Linux terminal or a dedicated Torque interface.
Enclosure/3D-print design is deferred. A future compact stack may cover the
onboard LED matrix; initial testing uses the screen beside the board on
insulated supports.

This display belongs to the Qualcomm/Linux side. No new Torque MCU sketch or
firmware flash is required by this integration. Preserve the existing controller
app, its boot selection, Torque service configuration, projects and credentials.

## Wiring on arrival

```mermaid
flowchart LR
    P["5 V / 3 A supply"] --> Q["UNO Q"]
    Q -->|"Existing JMEDIA/JMISC stack"| C["UNO Media Carrier"]
    C -->|"DISPLAY: 22-pin to 15-pin DSI ribbon"| L["2.8-inch DSI LCD"]
```

1. Shut down Linux and disconnect all power before inserting/removing the ribbon.
2. Confirm the delivered board is the DSI model and inspect its revision, ribbon
   connector and supplied cables. The user confirmed the manufacturer's
   **Package Content** section shows **item 3: `DSI-Cable-12cm`**, the orange
   ribbon labelled **3** in the package image. This is the included adapter cable
   we expect to use; no additional adapter purchase is currently expected.
   Verify its actual 22-pin/15-pin ends and orientation when the shipment arrives.
   If the box contains only 15-to-15-pin cables, obtain the correct DSI cable.
3. Use a correctly mapped **DSI display** cable: 22-pin/0.5 mm at the carrier,
   15-pin/1.0 mm at the panel. Camera/CSI adapter wiring is different. A generic
   same-pin ribbon is not the required adapter.
   No separate active video-converter or level-shifter module is expected for
   the published revision. The cable adapts the connector/pin routing; the pin
   table is for verification, not a request to wire individual jumper leads.
4. Connect the carrier port labelled **DISPLAY**, not CAMERA0/CAMERA1, to the
   panel DSI socket. Fully seat both ends and close their latches. Verify each
   connector's metal-contact orientation independently; blue-tab direction is
   not a sufficient rule. Confirm it against the actual hardware on arrival.
5. The published panel revision gets 3.3 V power and I2C through the ribbon,
   along with DSI video. No breadboard, HDMI hub or separate GPIO harness is
   expected. Verify any delivered I2C selector uses the ribbon path; an I2C0
   label on the panel is not a Linux bus-number assignment.
6. Keep exposed PCBs from touching each other. Use a stable 5 V / 3 A supply for
   initial tests; validate the intended power bank separately afterward.

The [pin mapping and voltage translation](../journal/2026-10-24-compact-dsi-display.md#2026-10-26-connector-and-installed-driver-check)
were checked against published documents. Cable continuity, actual revision and
power margin remain hardware checks.

## Current board and software preparation

Read-only observations on 2026-10-26:

- Kernel: `7.0.0-g122c2c22d838`; matching build headers are not installed.
- The local package index contains
  `linux-headers-7.0.0-g122c2c22d838`, version `7.0.0-g122c2c22d838-1`, ARM64.
  Fetch/validate that exact package and its dependencies. Generic Debian ARM64
  headers refer to other kernels and are not interchangeable.
- `goodix_ts`, `panel-simple` and the Waveshare GPIO helper exist, but the
  required `panel-waveshare-dsi` driver and 2.8-inch preset do not.
- Torque is active at release `0.2.0-58ff3c5d6158`; controller 0.4.0/protocol 1.3
  reports ready. Service configuration is unchanged.
- Bootloader entries for both the running 7.0.0 kernel and an older 6.16.7 kernel
  exist. The older entry is not a tested recovery path for this work.

Before activation:

1. Build a minimal port of the Raspberry Pi Waveshare panel driver against the
   exact UNO Q headers, checking module version/symbol compatibility.
2. Create a UNO Q device-tree overlay for two DSI lanes, RGB888, the panel's
   published timings, its I2C controller at 0x45 and Goodix touch at 0x14.
   The Raspberry Pi overlay uses Broadcom nodes and cannot be applied unchanged.
3. Discover the carrier I2C controller by device-tree/sysfs identity. Verify
   touch polling without a ribbon IRQ/reset wire and Qualcomm CCI transfer-size
   behavior. Begin with one-finger touch; do not assume an existing Goodix
   module alone proves full multitouch support.
4. Preserve the active kernel, modules, DTBs, boot entries and loader settings,
   with a restore manifest and commands. Stage a separate test boot configuration
   where supported. Verify the actual boot-selection/offline recovery method
   before the first modified boot; SSH alone cannot recover a boot failure.
5. Prepare a narrowly scoped activation/restore procedure. The stock App Lab
   5-/8-/10.1-inch presets do not describe this panel. Establish any temporary
   slot reuse explicitly rather than overwriting an existing preset implicitly.

Driver installation and boot configuration require a separate administrator
operation. The existing unattended Torque updater delegates only a Torque
service restart; it does not authorize kernel, bootloader or OS-package changes.
No such changes have been made as part of this plan.

## Validation gates

| Gate | Test | Pass evidence |
|---|---|---|
| 1. Hardware and baseline | Confirm cable/revision, connect unpowered, boot and reach SSH | Normal Linux startup; Torque/controller ready; no unexpected reset or sustained power fault. An unconfigured panel may remain dark. |
| 2. Driver binding | Activate the reviewed driver/test configuration and reboot | Matching module bound, DRM connector/mode present, expected I2C devices bound, no continuing DSI/CCI errors. This alone is not a visible-image pass. |
| 3. First image | Render black/white/red/green/blue, a labelled grid and fine text | Person confirms correct colors, all edges, orientation and stable image; no shifted rows, tearing or corruption. Run for at least ten minutes. |
| 4. Backlight | Low/mid/high brightness and off/on through the Linux backlight interface | Person confirms actual brightness changes and restoration; no reboot. This control is independent of the MCU matrix's 0–7 brightness levels. |
| 5. Touch | Tap corners/center, drag and release; then try multiple contacts | Coordinates align with the image, release clears contact and there are no stuck presses. Record single-touch and multitouch results separately. |
| 6. Useful application | Show a terminal or small Torque display; exercise the Keychron | Readable text and usable input while Torque and the MCU controller remain healthy. Landscape 640 × 480 is a useful text-layout candidate. |
| 7. Repeated startup | Five cold starts and three warm reboots | Visible image, backlight and touch recover each time; record time to first image and inspect logs. Repeat on the intended power bank. |

The first milestone is a visible, stable test pattern. Touch, application layout
and startup reliability follow as separate gates rather than debugging all
layers at once. Delay the enclosure and automatic UI launch until the hardware
path is stable. Avoid changing login policy as a side effect of a display test.

Cold starts change MCU boot IDs and clear volatile animation slots. Across
reboots, validate controller version/protocol/readiness and restored status cues;
an unchanged boot ID is not the acceptance condition. A claimed visible image or
brightness change requires the person's observation, not just a framebuffer or
successful command.

Known diagnostic branches: dark display despite healthy DRM can be backlight or
I2C initialization; corrupted image can be lane/timing configuration; working
image with absent/misaligned touch is a separate input path. The community UNO Q
project reports cold-boot CCI/backlight issues on other panels. Treat these as
test targets, not proof the same patches or recovery service fit this panel.

## References

- [Purchased listing](https://www.amazon.com/dp/B0B2LKQ2QB)
- [Manufacturer package contents](https://www.waveshare.com/2.8inch-dsi-lcd.htm)
- [Panel wiring, pinout and setup](https://www.waveshare.com/wiki/2.8inch_DSI_LCD)
- [Carrier user manual](https://docs.arduino.cc/tutorials/uno-media-carrier/user-manual/)
- [Arduino display configuration](https://docs.arduino.cc/software/app-lab/configure/display/)
- [Raspberry Pi panel driver](https://github.com/raspberrypi/linux/blob/rpi-6.12.y/drivers/gpu/drm/panel/panel-waveshare-dsi.c)
- [Raspberry Pi overlay](https://github.com/raspberrypi/linux/blob/rpi-6.12.y/arch/arm/boot/dts/overlays/vc4-kms-dsi-waveshare-panel-overlay.dts)
- [UNO Q community implementation details](https://github.com/dcuartielles/uno_q_dsi_displays/blob/main/docs/HOW-IT-WORKS.md)
- [Physical size and other maker options](../journal/2026-10-26-board-size-display-options.md)
