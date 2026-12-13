# Compact speaker output through the Media Carrier

**Date:** 2026-10-30, America/Los_Angeles

**Status:** Draft for later bring-up. Speaker listing selected for planning;
amplifier proposed. Purchase, delivery, exact solder points, power connection
and audible playback have not been verified. This document does not install
software, change routing, activate playback or modify firmware.

## Goal and selected parts

Add a small speaker for local audio playback, voice responses and sound cues
on the UNO Q. Keep the hardware compact and allow soldered connections instead
of a protruding 3.5 mm cable. The initial prototype uses one mono speaker and
one amplifier module; enclosure design can follow after playback works.

| Part | Proposed quantity in the build | Reference and evidence |
| --- | --- | --- |
| UNO Q and UNO Media Carrier | One existing stack | Linux/Qualcomm audio path; preserve the existing microphone and display work |
| Shutao round speaker, listed as 28 mm, 8 Ω, 2 W | One speaker | [User-provided Amazon listing, ASIN B0C49QZ99X](https://www.amazon.com/Speaker-Speakers-Compatible-Loudspeaker-Player/dp/B0C49QZ99X/); sold as an eight-pack |
| JESSINIE PAM8302 mono amplifier module | One module | [Discussed Amazon listing, ASIN B0BG2F3LMP](https://www.amazon.com/dp/B0BG2F3LMP); sold as a five-pack; actual board/pinout still to verify |
| Short insulated wires and a suitable mounting method | As needed | Exact lengths, strain relief and mounting chosen after inspecting the parts |
| Verified regulated 5 V supply connection and ground | One power connection | Source and available current budget remain open; no carrier power pad is selected yet |

The speaker has pre-attached wire leads in the listing. Treat dimensions,
impedance and power as seller specifications until the received part is
identified. The listing does not establish continuous power capability,
measured sensitivity or audible quality in our enclosure.

The 28 mm unit is a candidate for fuller sound than the previously considered
15 × 10 mm and 20 mm speakers. That is a development choice based on size and
listed power handling, not a measured loudness comparison. A 2 W rating is not
a claim that it is twice as loud as a 1 W speaker.

## Electrical decision

### Size-first branch added November 7

The user now prioritizes the size of the entire added assembly. Before buying
the external-amplifier design below, the smallest practical candidate is one
**Soberton SP-1304, nominal 32 Ω, 200 mW**, using the Media Carrier's existing
**Earphone Output** driver. The manufacturer specifies a **13 mm diameter ×
4.3 mm height** and wire termination. This removes the extra amplifier PCB,
separate amplifier power wires and protruding plug/breakout from the proposed
compact permanent assembly. It is a candidate, not a verified wired/audio result.

Arduino documents direct tiny-speaker loads of **10.67–32 Ω** on Earphone Output.
Connect the speaker across that differential output pair, after verifying actual
jack/pad mapping. This route uses Earphone Output, rather than feeding a passive
speaker from Line Out. Neither speaker wire is a 5 V power connection. No exact
solder points have been approved, and listening volume must be tested at low
initial source level. Enclosure/ear-out output performance is not established.

The Micro Center 15 mm SPKR-006 is nominal **8 Ω** and still needs the external
amplifier path below; its small speaker diameter does not remove that extra PCB.
No 16/32 Ω candidate was verified in the searched Santa Clara stock. The exact
32 Ω SP-1304 is available as an online procurement candidate:

- [Soberton SP-1304 specifications](https://www.soberton.com/sp-1304/)
- [DigiKey SP-1304 / 433-1095-ND](https://www.digikey.com/en/products/detail/soberton-inc/SP-1304/3973689)

If the direct-output listening test cannot provide the required level, retain
the following 8 Ω plus differential-amplifier design as the next option. The
PAM8302 #2130 board footprint is 15×24 mm without headers; direct soldering avoids
terminal/header height and an external jack adapter but does not eliminate that
board. No purchase, wiring, mixer change or playback was performed in this review.

### External-amplifier branch for the previously selected 8 Ω speaker

Use the external PAM8302 for the selected **8 Ω speaker**. Arduino documents
the carrier's direct Earphone Output for small speakers from **10.67–32 Ω**;
8 Ω is outside that specified range. Directly soldering an 8 Ω speaker to
that output does not change its electrical load. See the
[Media Carrier audio manual](https://github.com/arduino/docs-content/blob/main/content/hardware/uno/carriers/uno-media-carrier/tutorials/01.user-manual/content.md#audio).

Use the carrier's **Line Out** as the amplifier input. It is a differential
mono pair, `LINEOUT_P` / `LINEOUT_M`, rather than ordinary stereo left/right.
The PAM8302 reference board accepts differential audio on `A+` / `A−` and
drives a speaker through bridge-tied `OUT+` / `OUT−` outputs. The reference
board also has an input-volume trimmer. Verify those features on the received
JESSINIE module rather than assume every compatible board is identical.
[PAM8302 reference wiring](https://learn.adafruit.com/adafruit-pam8302-mono-2-5w-class-d-audio-amplifier/pinouts).

```mermaid
flowchart LR
    L["Media Carrier differential Line Out"] -->|"Audio pair"| A["PAM8302 mono amplifier"]
    P["Verified regulated 5 V and ground"] --> A
    A -->|"OUT+ and OUT−"| S["One 8 Ω speaker"]
```

The amplifier listing advertises 2.5 W into **4 Ω at 5 V and 10% THD**. Do not
interpret that as 2.5 W into 8 Ω or as a low-distortion listening level. Output
into 8 Ω will be lower; a speaker rated for 2 W can still be driven at lower
power. Set gain/volume conservatively during initial tests.

## Functional wiring, pending physical verification

This table identifies signals, not approved solder-pad locations or a jack
tip/ring assignment.

| Source | Destination | Bring-up constraint |
| --- | --- | --- |
| Carrier `LINEOUT_P` | Amplifier `A+` | Confirm actual jack/pad net from carrier schematic and continuity |
| Carrier `LINEOUT_M` | Amplifier `A−` | This is the differential signal partner, not ground |
| Verified regulated 5 V | Amplifier `VIN` | Check actual module supply rating and source current budget |
| Verified system/audio reference ground | Amplifier `GND` | Confirm common reference and suitable return path |
| Amplifier `OUT+` | Speaker positive terminal | Verify speaker/module markings; do not rely only on wire color |
| Amplifier `OUT−` | Speaker negative terminal | Bridge-tied output; do not connect this terminal to ground |

Both speaker wires go to amplifier output terminals. Neither speaker wire goes
to supply, GPIO or system ground. Do not join `LINEOUT_M` to ground as though it
were an unbalanced cable return. The amplifier's power ground is a separate
connection.

Soldered connections may tap suitable carrier audio-jack connections if the
actual layout provides accessible, mechanically sound solder points. Inspect
the [carrier schematic](https://docs.arduino.cc/resources/schematics/ASX00083-schematics.pdf),
board revision and physical pads before specifying locations. Keep the jack
installed if practical; removing it is not required by this design. A temporary
properly mapped 3.5 mm breakout remains an option for validating the circuit
before permanent soldering.

Do wiring and continuity checks with power disconnected. Plan insulation and
strain relief so the speaker and amplifier wires cannot pull on tiny carrier
pads. A breadboard is not required for the final compact assembly.

## Processor and software boundary

Playback belongs to the UNO Q's **Linux MPU audio/ALSA path**. The amplifier
accepts analog audio and requires no firmware or digital control protocol.
The speaker is not an MCU GPIO peripheral. No base-controller sketch change
or Arduino app replacement is needed for this path.

The current `torque.audio` API provides microphone capture and level metadata;
it does not yet provide a public playback API. Initial playback should be an
isolated, finite Linux diagnostic before deciding how to expose output in the
SDK. Keep MCU matrix/RGB operations on the existing public `Board` API.

Arduino's manual identifies Line Out with the MultiMedia2 playback route.
Discover the actual ALSA card/device and mixer controls on the installed board;
do not assume the card remains numeric index zero or apply every command from
an online example blindly. Use an already available player such as `aplay`
when suitable; no package/service changes are part of this draft.

Before changing routing, check for active capture/playback consumers and
coordinate ownership. Preserve the microphone setup and avoid competing with
another program. Snapshot the exact touched mixer values, make bounded
temporary changes, and verify restoration after completion, errors or Ctrl-C.
Use the lifecycle approach in the
[microphone design](2026-10-29-local-microphone-input.md) as a reference; full-duplex
capture/playback has not been validated and is not assumed.

## Bring-up sequence for later execution

1. Identify the received speaker and module, inspect their markings and verify
   the amplifier's input coupling, volume control, output topology and supply
   limits. Confirm the carrier schematic matches the actual board revision.
2. Select and document exact audio solder points or a temporary breakout.
   Verify signal mapping and the 5 V/ground connection with power off. Check
   available power margin for the UNO Q, display, microphone and amplifier.
3. Connect one speaker across the amplifier outputs. Start with low amplifier
   input level and low source volume; do not begin with a maximum-amplitude
   tone or assume a trimmer's direction.
4. With execution requested and the user ready to listen, run one short WAV
   playback through the verified Line Out route. Distinguish successful process
   completion, electrical/readback evidence and the user's audible observation.
5. Test a short spoken clip and sound cue. Adjust gain within the speaker's
   usable range, noting distortion, hiss, supply noise and practical listening
   distance. Record the supply, signal level, mounting and test conditions.
6. Stop playback, reap owned processes and restore/verify routing. Confirm the
   microphone example and normal Torque status still work when subsequently
   tested; preserve service configuration, boot defaults and MCU identity.

If the direct solder points or power budget are unsuitable, revise that part
of the plan before connecting the circuit. The purchase links alone do not
validate a finished assembly.

## Acceptance and open decisions

Acceptance requires audible output from the selected speaker, a useful speech
level at the intended distance, acceptable distortion/noise, and clean shutdown
without disrupting other outputs. Repeated playback must not require manual
repairs to mixer state. No particular SPL, room-filling volume or hi-fi quality
is claimed before measurement and listening.

Still open:

- Confirm purchase/delivery and the exact received speaker/amplifier variants.
- Map accessible carrier audio solder points and the amplifier pin labels.
- Choose the regulated 5 V source, shared ground and adequate current budget.
- Establish initial gain, useful volume and mounting for the speaker.
- Decide whether a later reusable playback API, example, TTS integration or
  simultaneous recording/playback is needed after the hardware works.

Keep this design separate from the concurrently developed display driver and
camera tools. Implementation should add a journal with verified wiring,
playback conditions, restoration evidence and the person's audible feedback.
