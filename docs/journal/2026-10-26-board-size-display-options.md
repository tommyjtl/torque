# Displays near the UNO Q footprint

**Date:** 2026-10-26, America/Los_Angeles

**Status:** Research complete for the current selection. The user subsequently
purchased the 2.8-inch DSI model; wiring, drivers and firmware were not changed.
See the [functional bring-up plan](../design-spec/2026-10-26-compact-dsi-bring-up.md).

The user prefers a display roughly the size of the UNO Q or smaller and accepts
adapter boards or protocol conversion. A 5-inch panel does not meet that size
goal. This extends the [2.8-inch DSI investigation](2026-10-24-compact-dsi-display.md).
The user confirmed that either a normal Linux terminal or a dedicated Torque
interface is acceptable, so a compact MCU-driven UI is a viable primary route.
The user also clarified that a breakout plus breadboard would make the device
too bulky. Compare the complete assembly: display, interconnect, controller or
hub, mounting and cable clearance. A final device should use a ribbon, a direct
shield/carrier connection or a short secured harness rather than a breadboard.

## Physical fit

Use approximately **69 × 53 mm** as the UNO Q comparison footprint. Arduino's
datasheet gives 68.58 × 53.34 mm; its storefront gives 68.85 × 53.34 mm. A final
enclosure should use the particular board's mechanical drawing rather than
resolve that discrepancy by assumption.

The following dimensions describe the module/PCB footprint, not its diagonal or
the enclosure after cables, adapters and standoffs are included:

| Candidate | Footprint | Pixels | Connection and role |
|---|---|---|---|
| Waveshare 2.8inch DSI LCD, SKU 22028 | 71.3 × 52.9 mm | 480 × 640 | Linux display through carrier DSI; panel driver/overlay work remains |
| Waveshare 2.8inch HDMI LCD (H), SKU 21316 | 66.5 × 56 mm | 480 × 640 | Linux monitor through USB-C HDMI hub; USB supplies touch and power |
| Adafruit 2.4-inch ILI9341 breakout, ID 2478 | 60 × 53 mm PCB | 240 × 320 | MCU SPI display for a custom Torque UI; resistive touch |
| Pimoroni Pico Display Pack 2.0, PIM580 | 56 × 35 mm, about 11 mm thick | 320 × 240 | Pico accessory, four buttons; a candidate for a custom USB or serial display peripheral |

The two Waveshare dimensions were read directly from the manufacturer's product
drawings. The Adafruit and Pimoroni measurements are listed in their technical
details. The DSI screen is only about 3 mm longer than UNO Q. The HDMI screen
is slightly wider but shorter. The 2.4-inch SPI board and 2.0-inch Pico accessory
are smaller; they have fewer pixels and different integration requirements.

## Maker projects and evidence

### UNO Q driving an SPI TFT

DIYables' Arduino Project Hub build shows an UNO Q MCU driving an SPI TFT,
rendering text/graphics, reading touch and exposing commands to Linux through
RouterBridge. Its library lists UNO Q as tested and supports ILI9341, ILI9488 and
ST7789 controllers, including SPI-controlled and bare resistive touch.

This is direct evidence for the architecture on our platform, not a validation
of every breakout. The Adafruit board above is a concrete size reference; its
exact wiring/library combination remains to test. Torque would add display and
touch support to its shared MCU controller and public API. Uploading the maker
project's separate sketch would replace Torque's controller. This route does
not automatically expose a Linux DRM monitor or normal Linux console.

### Pico converting USB display traffic into SPI

`sennadevos/pico-w-gud-display` reports an end-to-end Linux DRM display using a
Pico over USB GUD, driving either a 3.2-inch LCDWIKI ILI9341V module or Waveshare's
Pico-ResTouch-LCD-2.8. Its reported host is Fedora/kernel 6.19. The firmware
supports partial updates and decompression; the author reports approximately
60–70 ms for full-screen repaint. Touch is unimplemented and the troubleshooting
section records kernel/USB fault cases. These results are the author's evidence,
not our measurements or a UNO Q demonstration.

The earlier `notro/gud-pico` implementation targets a Pimoroni Pico Display.
It and the original GUD repository are archived. The newer `fcjr/gudlet`
implementation supports 1.69-inch ESP32-S3 and RP2040 touch displays; its strongest
reported hardware testing is on macOS, and its RP2040 path records USB stalls.

These projects establish a useful conversion architecture:

```text
UNO Q Linux -> USB GUD -> Pico/ESP32 peripheral -> SPI LCD
```

The 56 × 35 mm Pico Display Pack 2.0 is a promising smaller peripheral candidate,
but it is not one of the two explicitly verified modules in the newer Pico
project. Adapting firmware and validating the selected panel are required.

A read-only check of our board's `7.0.0-g122c2c22d838` kernel returned:

```text
# CONFIG_DRM_GUD is not set
# CONFIG_DRM_UDL is not set
# CONFIG_DRM_PANEL_MIPI_DBI is not set
# CONFIG_FB_TFT is not set
CONFIG_SPI_SPIDEV=m
```

Thus a GUD peripheral would also require a matching Linux driver build/configuration.
The existence of `/dev/spidev0.0` does not establish access to the MCU-owned
Arduino header SPI pins; it must not be reassigned based on its name alone.

### Small DSI panels on other processors

Waveshare's ESP32-P4 display component explicitly lists the 2.8-inch DSI LCD as
tested. D-Robotics documents it on the RDK X5 with a DSI cable and a Linux panel
overlay. Together with Raspberry Pi's published driver, this is evidence that
the panel can be integrated outside Raspberry Pi. It does not establish UNO Q
compatibility. The existing UNO Q community DSI project verifies different
4.3/5-inch 800 × 480 panels and remains an implementation reference.

## HDMI and protocol conversion

Arduino documents DisplayPort video over UNO Q USB-C and HDMI output through a
powered multiport hub. The board already has an ANX7625 DSI-to-DisplayPort bridge.
A practical Linux-monitor prototype path is therefore:

```text
UNO Q USB-C -> powered HDMI/USB hub -> HDMI video -> 2.8-inch HDMI LCD (H)
                                 -> USB power/touch -> LCD
```

The display's USB connector carries power/touch; HDMI carries the picture.
The exact panel's EDID/video mode, USB touch, power and boot behavior still need
bench verification. This path uses the existing video stack but adds hub/cable
volume. It is an inference from the documented interfaces, not a tested pairing.

Direct DSI-to-HDMI conversion is also real: ST's B-LCDAD-HDMI1 uses an ADV7533
and accepts two, three or four DSI lanes; Espressif publishes an ESP32-P4 example
using an LT9611 bridge. These are active converters requiring power, control and
host configuration. The ST connector targets STM32 development boards, so a
UNO Media Carrier adapter and Linux bridge integration would still be needed.
Direction matters: an HDMI-input/DSI-output board cannot be assumed reversible.

## Assessment and next decision

- Given the complete-assembly constraint, prioritize the 2.8-inch DSI panel with
  a short mapped ribbon to the existing Media Carrier. The panel already includes
  its controller board. This is a compact packaging candidate that requires Linux
  driver/overlay work; actual stack height, cable bends, clearances and enclosure
  mounting still need a mechanical layout.
- A 2.4-inch MCU SPI display remains viable with a direct shield, purpose-made
  adapter or secured harness. Its module dimensions alone do not establish the
  size of that assembly. The UNO Q maker evidence is useful, but a breadboard
  prototype is not the proposed final packaging. Adafruit 2478 is a dimensional
  reference and its storefront currently reports out of stock.
- The 2.8-inch HDMI (H) remains useful for an early normal-Linux-display test,
  with a documented UNO Q hub route. Account for the hub, HDMI plug and separate
  USB power/touch connection before considering it for the compact enclosure.
- For a smaller normal Linux monitor, investigate a Pico USB GUD peripheral.
  Include the Pico, USB connector and display interconnect in its package. It
  requires kernel work and hardware/firmware validation; it is not ready-made
  compatibility on our current image.

The user subsequently selected and purchased the 2.8-inch DSI display. The BOM
records that purchase; functional bring-up is next. Enclosure/3D-print work is
deferred, and the user accepts covering the onboard matrix in a future compact
stack. These internal research notes are not added to the README.

## Primary references

- [UNO Q datasheet](https://docs.arduino.cc/resources/datasheets/ABX00162-datasheet.pdf), mechanical information
- [UNO Q storefront specifications](https://store.arduino.cc/products/uno-q)
- [2.8-inch DSI product](https://www.waveshare.com/2.8inch-dsi-lcd.htm) and [dimension drawing](https://www.waveshare.com/img/devkit/LCD/2.8inch-DSI-LCD/Exterior-Size.jpg)
- [2.8-inch HDMI (H) product](https://www.waveshare.com/2.8inch-hdmi-lcd-h.htm) and [dimension drawing](https://www.waveshare.com/img/devkit/LCD/2.8inch-HDMI-LCD-H/Exterior-Size.jpg)
- [Adafruit 2478](https://www.adafruit.com/product/2478)
- [Pico Display Pack 2.0](https://shop.pimoroni.com/products/pico-display-pack-2-0)
- [UNO Q SPI touchscreen maker project](https://projecthub.arduino.cc/diyables/arduino-uno-q-tft-lcd-touch-display-spi-36ee35)
- [DIYables SPI library and tested boards](https://github.com/DIYables/DIYables_TFT_SPI)
- [Pico W GUD display implementation](https://github.com/sennadevos/pico-w-gud-display)
- [Original Pico GUD implementation](https://github.com/notro/gud-pico) and [GUD project](https://github.com/notro/gud/wiki)
- [gudlet](https://github.com/fcjr/gudlet)
- [Waveshare ESP32-P4 DSI component](https://components.espressif.com/components/waveshare/esp_lcd_dsi/versions/1.0.4?language=en)
- [RDK X5 display guide](https://d-robotics.github.io/rdk_doc/en/Advanced_development/hardware_development/rdk_x5/display/)
- [UNO Q community DSI implementation](https://github.com/dcuartielles/uno_q_dsi_displays)
- [UNO Q USB-C video/hub documentation](https://docs.arduino.cc/tutorials/uno-q/user-manual/)
- [UNO Q power and ANX7625 documentation](https://docs.arduino.cc/tutorials/uno-q/power-specification)
- [ST DSI-to-HDMI adapter](https://www.st.com/en/evaluation-tools/b-lcdad-hdmi1.html)
- [Espressif LT9611 DSI-to-HDMI example](https://github.com/espressif/esp-idf/tree/master/examples/peripherals/lcd/dsi_hdmi_bridge)
