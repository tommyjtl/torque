# Compact Linux display for Arduino UNO Q

**Date:** 2026-10-24, America/Los_Angeles

**Status:** The Waveshare **2.8inch DSI LCD** remains the compact candidate.
Published connector definitions can be mapped through a suitable 22-to-15-pin
DSI cable. The installed UNO Q lacks its panel driver/preset, so operation is
still unverified and requires Linux integration. The user confirmed purchase on
2026-10-26; no display has been connected or tested. The
[bring-up plan](../design-spec/2026-10-26-compact-dsi-bring-up.md) now defines the
wiring and validation gates; enclosure work is deferred.

**Source:** Originally a user-provided investigation handoff. Its claims are
retained as historical context; the 2026-10-26 connector and driver check below
independently reviews manufacturer documents, Raspberry Pi driver source and
the running UNO Q through read-only SSH.

## Goal and selection

Add a compact screen for the Linux shell and terminal applications, preferably
without a full desktop environment. Display output belongs to the UNO Q's
Qualcomm/Linux side; this investigation is separate from the STM32 matrix
controller and its firmware.

The later [board-size display comparison](2026-10-26-board-size-display-options.md)
checks physical dimensions and maker projects for HDMI, MCU SPI and USB display
conversion as alternatives to this DSI integration.

The handoff identifies Arduino's documented Media Carrier presets for Waveshare
5-inch, 8-inch and 10.1-inch DSI Touch A panels. Those are too large for the
intended device, so the selected smaller candidate is:

| Item | Selected candidate |
|---|---|
| Model | Waveshare `2.8inch DSI LCD` |
| Resolution | 480 × 640 |
| Panel | IPS, capacitive touch, optical bonding |
| Connection | MIPI-DSI through the UNO Media Carrier |
| Compatibility | Experimental; not established on our UNO Q |
| Purchase | Confirmed by the user, 2026-10-26; awaiting bring-up |

The Amazon candidate in the handoff was the **$56.99 listing explicitly labelled
"DSI Interface."** That is the quoted listing price at the time of the handoff,
not a newly checked price. Similar-looking **DPI/DPI666** products use a different
interface and are not the selected product. No exact Amazon URL was supplied.

## Compatibility investigation

Debian can host the terminal application, but a usable screen also needs kernel
support for the panel and its connection to the Qualcomm display controller.
The integration may require:

- A panel driver and panel-specific initialization commands.
- Correct display timings, DSI lane configuration and device-tree description.
- Backlight control, touch support and the appropriate device-tree overlay.
- A verified carrier pinout, power arrangement and display ribbon.

Raspberry Pi support is useful groundwork. Its configuration cannot be assumed
to transfer unchanged to UNO Q. The handoff found no demonstrated UNO Q
integration for this exact 2.8-inch panel; that does not establish incompatibility.

### Community reference

The [community UNO Q DSI display project](https://github.com/dcuartielles/uno_q_dsi_displays)
reports working Waveshare **4.3-inch/5-inch, 800 × 480 DSI panels**, including
multitouch, using the Media Carrier. The handoff describes driver patches,
overlays, installation/reversal scripts and boot-recovery workarounds.

That project reports Debian 13 and kernel 7.0.0. It is a reference for the
integration approach, not confirmation that its patches support the 2.8-inch
candidate.

### Kernel observation correction

The incoming handoff used **6.16.7** as its last-observed board kernel. A fresh,
read-only SSH check during this entry returned:

```text
$ uname -r
7.0.0-g122c2c22d838
```

Use **7.0.0-g122c2c22d838** as the current observation for `tommy-uno-q` when
comparing driver/BSP requirements. The version series aligns with the community
project's report, but that alone does not prove matching patches, kernel
configuration or panel compatibility. Recheck the running build before preparing
an actual driver change.

### 2026-10-26: Connector and installed-driver check

The user's latest product screenshot identifies the DSI version of Waveshare's
480 × 640 display, matching manufacturer SKU 22028. The earlier DPI listing
uses a Raspberry Pi GPIO header and is a different product.

Arduino's carrier pinout (page 3) and schematic (DSI connector sheet, PDF page 9)
expose four DSI data pairs, a clock pair, I2C and 3.3 V on a 22-pin, 0.5 mm
connector. Waveshare's panel definition exposes two data pairs, clock, I2C and
3.3 V on a 15-pin connector. The following is the required signal mapping,
derived from those documents; it is not a continuity measurement of an actual
cable:

| Signal | Carrier DISPLAY, 22-pin | Panel, 15-pin |
|---|---|---|
| Data lane 0, negative / positive | 2 / 3 | 8 / 9 |
| Data lane 1, negative / positive | 5 / 6 | 2 / 3 |
| Clock, negative / positive | 8 / 9 | 5 / 6 |
| I2C SCL / SDA | 20 / 21 | 11 / 12 |
| 3.3 V | 22 | 14 and 15 |
| Ground | 1, 4, 7, 10, 13, 16, 19 | 1, 4, 7, 10, 13 |

Carrier lanes 2 and 3 are unused by this panel. The carrier schematic's top-level
and translator sheets route display I2C through a TCA9406 from the Qualcomm
1.8 V side to the 3.3 V connector side. The pinout drawing's general MPU logic
annotation must not be interpreted as proof of a 1.8 V-only display I2C bus.

**Assessment:** no signal-definition mismatch was found when using a correctly
mapped DSI adapter cable. This does not establish total power margin, cable
orientation/continuity, signal integrity or actual panel operation. A same-pin
straight-through cable is not the mapping above. Waveshare documents its
DSI-Cable-12cm for this panel on 22-pin Raspberry Pi hosts; verify the supplied
kit's cable and contact orientation before connecting with power disconnected.
A CSI camera adapter is not interchangeable.

The Raspberry Pi `panel-waveshare-dsi.c` definition has a
`waveshare,2.8inch-panel` entry: two lanes, RGB888, 480 × 640, a 50 MHz pixel
clock and explicit video/clock flags. Its overlay places the panel controller
at I2C 0x45 and Goodix touch at 0x14. These are concrete porting inputs; the Pi
overlay targets Broadcom nodes and cannot be installed unchanged on Qualcomm.

A fresh read-only check of the actual UNO Q still reports kernel
`7.0.0-g122c2c22d838`. Its installed modules include `panel-simple`,
`gpio-waveshare-dsi` and `goodix_ts`, but no `panel-waveshare-dsi` module or
matching panel-simple alias. Installed display overlays cover the 5-, 8- and
10.1-inch Touch A models. The similarly named GPIO helper is not the missing
2.8-inch panel driver.

The next implementation step is a matching panel-driver build and a UNO Q
device-tree overlay, followed by deliberate image/backlight/touch and cold-boot
tests on the actual panel. No module was loaded, no I2C probe was issued, and no
driver, device-tree, firmware, service or boot setting was changed by this check.

## Alternatives considered

| Option | Assessment from the handoff |
|---|---|
| USB-C to HDMI | Easier monitor integration, with additional hub/cable bulk |
| DSI-to-HDMI bridge | Possible, but adds a converter board and integration work |
| SPI TFT | Compact; additional integration is needed to show the Linux shell |
| Officially documented 5-inch DSI panel | Simplest documented path among these candidates, but too large |

## Next steps and tracking

- [x] Compare the published carrier and 2.8-inch DSI signal definitions.
- [x] Locate the panel's driver/overlay definition and inspect our installed kernel/modules.
- [ ] Verify the supplied panel/cable revision, continuity, contact orientation and power margin.
- [ ] Build/validate a matching panel driver and UNO Q device-tree overlay.
- [ ] Prepare reversible driver/device-tree changes and a recovery procedure.
- [ ] Test image output, backlight, touch and repeated cold boots.
- [ ] Configure a full-screen terminal or text console.

The selected direction is an investigation candidate, not a validated bill of
materials or installation recipe. This entry made no driver, device-tree,
firmware, service or boot-configuration changes.

## References

- [UNO Media Carrier — Micro Center](https://www.microcenter.com/product/709918/arduino-uno-media-carrier#tab-reviews-bm)
- [UNO Media Carrier — Arduino Store](https://store-usa.arduino.cc/products/uno-media-carrier)
- [Official Arduino MIPI-DSI display configuration](https://docs.arduino.cc/software/app-lab/configure/display/)
- [Waveshare 2.8-inch DSI LCD — product page](https://www.waveshare.com/2.8inch-dsi-lcd.htm)
- [Waveshare 2.8-inch DSI LCD — technical wiki](https://www.waveshare.com/wiki/2.8inch_DSI_LCD)
- [UNO Media Carrier — full pinout](https://docs.arduino.cc/resources/pinouts/ASX00083-full-pinout.pdf)
- [UNO Media Carrier — schematics](https://docs.arduino.cc/resources/schematics/ASX00083-schematics.pdf)
- [Raspberry Pi 6.12 panel driver](https://github.com/raspberrypi/linux/blob/rpi-6.12.y/drivers/gpu/drm/panel/panel-waveshare-dsi.c)
- [Raspberry Pi panel overlay](https://github.com/raspberrypi/linux/blob/rpi-6.12.y/arch/arm/boot/dts/overlays/vc4-kms-dsi-waveshare-panel-overlay.dts)
- [Waveshare DSI cable options](https://www.waveshare.com/product/displays/dsi-cable-12cm.htm)
- [Waveshare DSI interface and cable distinctions](https://docs.waveshare.com/Displays/LCD/DSI)
- [Community UNO Q DSI display integration](https://github.com/dcuartielles/uno_q_dsi_displays)
- [ST B-LCDAD-HDMI1 DSI-to-HDMI adapter — alternative explored](https://www.st.com/en/evaluation-tools/b-lcdad-hdmi1.html)
