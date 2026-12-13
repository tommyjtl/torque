# CAMERA0 IMX219: first test prepared

The user attached an existing Raspberry Pi Camera Module v2 to CAMERA0 with a
15-to-22-pin CSI ribbon and authorized camera experiments. This is the Linux
camera path on the Qualcomm MPU, independent of MCU firmware.

Read-only checks on the board found no camera in `cam -l`, no sensor DT nodes,
no media devices and no IMX219 binding. `/dev/video0` and `/dev/video1` are the
Venus decoder/encoder. The carrier CLI reports camera/display presets disabled;
the physical screen instead uses the custom `torque-display.conf` boot entry.

The vendor IMX219 CAMERA0 two-lane overlay merges into the display tree, but the
stronger validation showed the CSI host remains disabled. Its missing enable
and two supply references are present in the installed vendor carrier overlay.
The prepared candidate copies only that host fragment and adds the sensor
overlay. Review verifies exactly three changed properties on
`/soc@0/camss@5c11000`, eight new camera nodes, reciprocal CSI endpoints and
identical values for every other existing node/property. Display/touch are
preserved structurally; physical operation after a camera-enabled boot remains
unvalidated.

The matching `imx219` and `qcom-camss` modules are already installed. No OS
packages, modules, services, live boot files, default selections or firmware
were modified during preparation. The normal Torque release at preparation is
`0.2.0-d636f5ec077b`, epoch `90cd42cf91a3491082ed6205b0568766`, MCU boot ID
`281143716`; Torque is idle/ready and the five checked services are active.

The [experiment project](../../projects/camera0-imx219-2026-11-08/README.md)
contains the exact activation, inspection, return and cancellation steps.
Current trial: `4c7ce11c9de55498`; manifest SHA256
`3a7ab4659d2cf207e2de9efea7c4bc45ee86d2aa79855162325023d9122bfae7`.

Activation will stage a separate boot entry and DTB, preserve the normal display
default and select the candidate for one boot using the previously rehearsed
U-Boot variable-store mechanism. The root helper freezes its own payload and
backs up raw EFI data root-only outside the repository. It preserves unknown
EFI records, refuses foreign selections and busy/unready Torque state, refuses
repeated activation, and cancels its own selection if a reboot request fails.
The source has 20 offline tests, including temporary-filesystem transaction and
failure-path checks. The full suite passed: 761 tests in 14.868 seconds, with
16 skipped. Required shell syntax checks passed. Final live activation preflight
also passed: the prepared boot is still current, no pending one-shot selection,
no protected baseline differences, and the controller is idle/ready. No actual
privileged activation or camera capture has run.

At the end of preparation, administrator activation was pending because SSH
sudo requires the user's private password. The unattended runtime-update grant
does not cover kernel boot selection. This test does not broaden that grant.

## First camera test boot

The user completed the private sudo activation and the helper armed the one-boot
entry before requesting a reboot. Reconnection observed Linux boot
`d9e99206-5737-4b80-9378-8a5cdc67b016` selecting
`torque-camera0-4c7ce11c9de55498.conf`. Both one-shot selections were consumed;
the normal default and protected baseline are unchanged. All five checked
services are active. Torque is still `0.2.0-d636f5ec077b`, now at epoch
`ab8d20cc709242c5ba2d6d24f4241fca`, with MCU boot `752419521`.

The user separately confirmed the physical screen and touch both work. The
user identified the camera marking as Raspberry Pi Camera V2/V2.1.

The camera-controller gate passed: qcom-camss bound, `/dev/media0` exists and
eight capture video nodes are registered. The IMX219 sensor gate did not pass:
module loaded and DT/I2C client present at `0-0010`, but chip-ID register 0x0000
read failed with `-6`/`-ENXIO`, leaving the client unbound and libcamera empty.
No image was captured. No full-bus I2C scan, raw GPIO takeover, service restart
or firmware operation was performed. The user then ran the targeted sensor bind
retry twice. Both attempts failed with the same `-ENXIO` register 0x0000 read
(uptimes 714.347 s and 718.423 s), while the shell reported I/O error. Repeating
that command further is not useful. Physical ribbon/contact/port inspection is
the next gate. The sensor remains unbound.

Additional compatibility finding: the installed vendor carrier overlay uses
`vdda-csiphy-1p2-supply`/`vdda-pll-1p8-supply`; the running CAMSS driver requests
`vdd-csiphy-1p2`/`vdd-csiphy-1p8` and falls back to dummy consumers. The actual
PMIC rails report enabled at l5=1.232 V, l13=1.8 V. The
[QCM2290 binding](https://linux.googlesource.com/linux/kernel/git/torvalds/linux/+/refs/heads/master/Documentation/devicetree/bindings/media/qcom,qcm2290-camss.yaml)
confirms the newer names and corresponding supply purpose. This is a separate
configuration issue to correct before permanent camera support; it does not
prove why the sensor fails its I2C ID read. The installed test bundle stays
frozen. The installed IMX219 module's power-on disassembly was inspected and
confirmed it sets the reset/enable GPIO high and waits 6.2-7.2 ms before use.

Read-only verification also found the U-Boot store is again byte-identical to
the pre-test store (SHA256 `385599b74f4fd1f889bd00ae76fcca2278ff120384eb4cbce05eb35c23a9ba3d`).
The return-to-normal boot itself remains unobserved. Carrier schematic CAMERA0
connector J3_1 is Hirose TF31-22S-0.5SH(800), documented as bottom contact;
Arducam documents the V2.1 camera socket as lower contact. A physical photo can
check whether both ends' exposed contacts face the PCB and are fully seated.
