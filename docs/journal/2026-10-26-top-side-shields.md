# Top-side shields and expansion options for UNO Q

**Date:** 2026-10-26, America/Los_Angeles

**Status:** Manufacturer-document and maker-project survey. No boards in this
catalog have been newly purchased, attached or tested on our UNO Q. The Media
Carrier and purchased 2.8-inch DSI bring-up remain separate work.

The user requested a broad list of expansion boards that can stack on the top
UNO headers and provide a base for further devices. This survey focuses on
UNO-form-factor shields rather than bottom carriers or Raspberry Pi HATs.

## What the top connectors provide

Arduino documents UNO-style shield headers on top and high-speed carrier
connectors below. Top-header peripherals primarily belong to the STM32 MCU.
Physical fit is only one compatibility layer: voltage, connector routing,
current budget, ArduinoCore-Zephyr libraries and conflicts with other devices
must also be checked for a selected board/revision.

UNO Q signals use 3.3 V logic and IOREF. Its published pinout describes most MCU
GPIO as 5 V tolerant, with A0/A1 exceptions; that does not change output levels
or imply that arbitrary 5 V analog signals are valid ADC inputs. Qwiic is a
3.3 V-only connection. Check each shield's pullups and sensor outputs rather
than infer compatibility from its power-rail label.

UNO Q has several I2C routes. A4/A5, the SDA/SCL header and Qwiic must not be
assumed to be one common bus. Some shields tie A4/A5 to the R3 SDA/SCL positions;
select the appropriate core bus and leave conflicting alternate pins unused.
Likewise, the published pinout notes that the JSPI connector and D11–D13 route
the same SPI2 MCU peripheral and cannot be used simultaneously as separate SPI
buses. Check the installed core's pin mux for an ICSP-connected shield.

## General-purpose connection shields

All entries below are candidates, not claims of verified plug-and-play UNO Q
support. Passive breakouts generally need less porting than active functions.

| Board | What it provides | Selection notes |
|---|---|---|
| [Seeed Grove Base Shield V2](https://wiki.seeedstudio.com/Base_Shield_V2/) | Plug-in Grove connectors for analog, digital, I2C and UART modules | UNO R3 footprint, 69 × 53 mm, selectable 3.3/5 V supply. Good first candidate for a sensor ecosystem. Use matching modules/cables and review I2C routing. |
| [DFRobot Gravity IO Expansion Shield V7.1, DFR0265](https://www.dfrobot.com/product-1009.html) | Color-coded sensor/servo connections, I2C/SPI interfaces and radio-module sockets | Manufacturer documents 3.3/5 V selection. Good first candidate for Gravity modules; verify power selection and UART routing for each attached device. |
| [DIYables Sensor Expansion Board V5.0](https://diyables.io/products/sensor-expansion-board-v5.0-for-arduino-uno-r3-r4-2.54mm-interface-shield-with-vcc-gnd-signal-ports) | Signal/VCC/GND headers and accessory connectors | Product page lists R3/R4; a sensor/servo expansion shield is also listed in its author's UNO Q TFT project. This is not independent verification of this exact revision on Q. Confirm signal and supply rails. |
| [DFRobot Terminal Block Shield, DFR0920](https://wiki.dfrobot.com/dfr0920) | Screw terminals for secure external wiring | UNO-sized 68.6 × 53.3 mm. Useful for a secured harness. Its documented power circuit is rated 10 W, so do not assume it can replace the supply for a Q plus display. |
| [DFRobot Screw Shield, DFR0060](https://www.dfrobot.com/product-71.html) | Terminal access to existing Arduino signals | Wiring/breakout option; review the exact assembly and power connections. It does not itself add GPIO channels. |
| [SparkFun Qwiic Shield for Arduino, DEV-14352](https://www.sparkfun.com/sparkfun-qwiic-shield-for-arduino.html) | Four Qwiic ports plus prototyping space | Requires header assembly. Official schematic uses IOREF for host-side I2C pullups and connects A4/A5 to R3 SDA/SCL. UNO Q already has Qwiic, so a small hub on that native port may be simpler. |
| [Arduino Proto Shield Rev3, TSX00083](https://store.arduino.cc/products/proto-shield-rev3-uno-size) | UNO-sized solder area, IOREF/GND rails and signal pads | For a custom permanent circuit or adapter. Components/headers may need soldering; attaching a breadboard is optional, not required. |

These boards mostly reorganize existing connections; they do not create new
independent GPIO or I2C buses. Grove and Gravity digital/analog connector systems
are not interchangeable merely because their cables look similar. A Qwiic hub
also shares one I2C bus; identical fixed-address devices may require a multiplexer.

## Shields that add a specific capability

These are documented UNO-shield products whose specific UNO Q electrical,
library and stacking compatibility remains to be qualified.

| Board | Added capability | UNO Q work to check |
|---|---|---|
| [Adafruit Motor/Stepper/Servo Shield v3, ID 1438](https://www.adafruit.com/product/1438) | DC motors and steppers, plus servo connections | Current revision uses IOREF; older boards differ. Check the library on Zephyr, I2C addresses and an appropriate motor power source. |
| [Adafruit 16-channel PWM/Servo Shield, ID 1411](https://www.adafruit.com/product/1411) | Hardware PWM channels for servos or LED control | Manufacturer supports 3.3 V hosts. Verify logic revision, I2C address, output power and headers. This adds hardware channels rather than merely duplicating pins. |
| [Arduino 4 Relays Shield](https://docs.arduino.cc/hardware/4-relays-shield) | Four relay-controlled outputs | Verify input thresholds, coil/power budget and the digital pins used. No Q-specific test was established in this survey. |
| [Arduino Ethernet Shield Rev2](https://docs.arduino.cc/hardware/ethernet-shield-rev2/) | Wired Ethernet and microSD for the MCU | Check SPI connector routing, chip-select pins and Ethernet/SD library behavior. It is not automatically a Linux network interface. |
| [Arduino UNO SPE Shield](https://docs.arduino.cc/hardware/spe-shield) | 10BASE-T1S Single Pair Ethernet and RS-485 | An industrial-network option, not ordinary RJ45 Ethernet. Verify MCU networking/library support and its larger pin allocation. |
| [Dragino LA66 LoRaWAN Shield](https://wiki.dragino.com/docs/LoRaWAN-End-Node/lora-modules-accessories/la66-lorawan-shield/) | LoRaWAN or peer-to-peer radio via AT commands | Documented 3.3 V I/O. Check frequency variant, UART selection, power and external antenna placement. |
| [Adafruit Data Logger Shield](https://learn.adafruit.com/adafruit-data-logger-shield?view=all) | SD storage plus a battery-backed RTC | Prefer a documented IOREF-aware revision; older revisions use different pullups. Verify SPI/I2C routing and libraries. The card is MCU storage, not automatically another Linux disk. |
| [Adafruit PN532 NFC/RFID Shield, ID 789](https://www.adafruit.com/product/789) | Read/write NFC tags and cards | Check library, IRQ/I2C or SPI selection and signal levels. Its roughly 117.7 × 53.3 mm board extends beyond the UNO footprint. |

Some named products are kits rather than fully assembled stackable boards.
Verify male lower pins, female pass-through/stacking headers and connector
clearance before ordering for a multi-shield stack. SPI slaves need distinct
chip selects; I2C devices need compatible addresses. Electrical stacking can be
valid while a connector or terminal block still obstructs the next board.

## Evidence and implications for Torque

The [DIYables UNO Q TFT maker project](https://projecthub.arduino.cc/diyables/arduino-uno-q-tft-lcd-touch-display-spi-36ee35)
demonstrates Linux-to-MCU display/touch control and lists sensor/servo and
screw-terminal shields among its components. It does not validate all products
or arbitrary combinations in this catalog. None of the catalog entries should
be marked tested on our board based only on a component list or R3/R4 label.

Torque's current controller exposes the matrix, MCU RGB LEDs and telemetry.
Active shield functions would need deliberate firmware/SDK support, preserving
the existing shared controller. A separate vendor example upload would replace
that controller and is not part of this research. Native Linux peripherals
such as the DSI display follow a different integration path from MCU shields.

The Media Carrier can remain the bottom-side expansion in the proposed layout;
coexistence with any selected top shield still requires pin/power and mechanical
checks. A GIGA display adapter, bottom Breakout Carrier or Pi camera/HAT board is
not a general-purpose top-header substitute. Extra Linux PCIe, NVMe or GPU
connectivity does not appear just by using a UNO-shaped shield.

## First choices to investigate

For the user's request to stack a base board and extend from it:

1. **Grove Base Shield V2** for many plug-in sensor/input modules.
2. **Gravity IO Expansion Shield V7.1** for Gravity modules and sensor/servo wiring.
3. **Terminal/screw shield** for a secure custom harness without a breadboard.
4. **The native Qwiic connector plus a hub** if the goal is only I2C/Modulino
   devices; this may avoid using a whole shield at all.

Select an exact board/revision and desired modules before an electrical review
or purchase. Battery/UPS shields are not shortlisted just on their footprint:
the UNO Q/display power budget is materially different from an AVR UNO build.
No new shield purchase, firmware deployment or change to the display plan was
made during this survey. The README and purchased-hardware inventory are unchanged.

## Additional primary references

- [UNO Q top and bottom connector overview](https://docs.arduino.cc/hardware/uno-q/)
- [UNO Q full pinout](https://docs.arduino.cc/resources/pinouts/ABX00162-full-pinout.pdf)
- [Arduino multi-board stacking compatibility](https://support.arduino.cc/hc/en-us/articles/4410110092818-Check-board-shield-and-carrier-compatibility)
- [Arduino Qwiic overview and supported products](https://support.arduino.cc/hc/en-us/articles/27742264847260-About-Qwiic)
- [SparkFun official Qwiic shield design](https://github.com/sparkfun/Qwiic_Shield_for_Arduino), including `Hardware/Qwiic Shield for Arduino.sch`
