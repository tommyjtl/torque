#!/usr/bin/env python3
"""Time a BlueZ HID profile request immediately after pairing one original Joy-Con."""

import argparse
from pathlib import Path
import re
import sys
import time

from gi.repository import Gio, GLib


BLUEZ = "org.bluez"
ADAPTER = "org.bluez.Adapter1"
DEVICE = "org.bluez.Device1"
PROPERTIES = "org.freedesktop.DBus.Properties"
HID = "00001124-0000-1000-8000-00805f9b34fb"
PRODUCTS = {"Joy-Con (L)": "2006", "Joy-Con (R)": "2007"}


class ProfileTrial:
    def __init__(self, address, adapter):
        self.address = address
        self.adapter = "/org/bluez/" + adapter
        self.path = self.adapter + "/dev_" + address.replace(":", "_")
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.loop = GLib.MainLoop()
        self.started = time.monotonic()
        self.scanning = False
        self.phase = "idle"
        self.device_name = None
        self.ever_bound = False
        self.ever_input = False

    def log(self, message):
        elapsed = (time.monotonic() - self.started) * 1000
        print(f"{elapsed:9.1f} ms  {message}", flush=True)

    def call(self, path, interface, method, args=None):
        return self.bus.call_sync(
            BLUEZ, path, interface, method, args, None, Gio.DBusCallFlags.NONE, 5000, None
        ).unpack()

    def request(self, method, args, callback):
        self.bus.call(
            BLUEZ, self.path, DEVICE, method, args, None,
            Gio.DBusCallFlags.NONE, 20000, None, callback,
        )

    def inventory(self):
        return self.call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")[0]

    def stop_scan(self):
        if self.scanning:
            self.scanning = False
            self.call(self.adapter, ADAPTER, "StopDiscovery")

    def discovered(self, props):
        if self.phase != "discover" or props.get("Name") not in PRODUCTS:
            return
        if props.get("Paired") or props.get("Connected") or props.get("Blocked"):
            self.log("Device state changed during discovery. Stopping.")
            self.loop.quit()
            return
        self.device_name = props["Name"]
        self.phase = "pair"
        self.log(f"Found {self.device_name}. Requesting Pair")
        self.request("Pair", None, self.paired)

    def added(self, bus, sender, path, interface, member, parameters):
        device_path, interfaces = parameters.unpack()
        if device_path == self.path:
            self.discovered(interfaces.get(DEVICE, {}))

    def changed(self, bus, sender, path, interface, member, parameters):
        name, changes, _ = parameters.unpack()
        if name != DEVICE:
            return
        if self.phase == "discover" and "Name" in changes:
            self.discovered(changes)
        for key in ("Connected", "ServicesResolved", "Bonded", "Paired", "Trusted"):
            if key in changes:
                self.log(f"{key} = {changes[key]}")

    def paired(self, bus, result):
        try:
            bus.call_finish(result)
        except GLib.Error as exc:
            self.log(f"Pair failed ({exc.message})")
            self.loop.quit()
            return
        # Avoid any property query, console output, or discovery round trip
        # between the Pair reply and the HID request.
        start = time.monotonic_ns()
        self.request("ConnectProfile", GLib.Variant("(s)", (HID,)), self.connected)
        dispatch_us = (time.monotonic_ns() - start) // 1000
        self.phase = "profile"
        self.log(f"Pair succeeded. Queued ConnectProfile(HID) in {dispatch_us} µs")
        try:
            self.stop_scan()
            self.call(self.path, PROPERTIES, "Set", GLib.Variant(
                "(ssv)", (DEVICE, "Trusted", GLib.Variant("b", True))
            ))
        except GLib.Error as exc:
            self.log(f"Post-pair setup failed ({exc.message})")

    def connected(self, bus, result):
        try:
            bus.call_finish(result)
            self.log("ConnectProfile succeeded")
        except GLib.Error as exc:
            self.log(f"ConnectProfile returned {exc.message}")
        self.phase = "observe"
        GLib.timeout_add_seconds(6, self.loop.quit)

    def check_input(self):
        if not self.device_name:
            return True
        product = PRODUCTS[self.device_name]
        for device in Path("/sys/bus/hid/devices").glob(f"0005:057E:{product}.*"):
            try:
                fields = (device / "uevent").read_text().upper().splitlines()
                if f"HID_UNIQ={self.address}" not in fields:
                    continue
                if not self.ever_bound and (device / "driver").resolve().name == "nintendo":
                    self.ever_bound = True
                    self.log("hid_nintendo bound")
                if not self.ever_input and any(device.glob("input/input*/event*")):
                    self.ever_input = True
                    self.log("Linux input device appeared")
            except FileNotFoundError:
                continue
        return True

    def run(self, fresh, scan_seconds):
        objects = self.inventory()
        radio = objects.get(self.adapter, {}).get(ADAPTER, {})
        if not radio.get("Powered"):
            raise RuntimeError("Bluetooth adapter unavailable or powered off")
        saved = objects.get(self.path, {}).get(DEVICE, {})
        if saved and saved.get("Name") not in PRODUCTS:
            raise RuntimeError("The selected Bluetooth device is not a recognized Joy-Con")
        if saved.get("Connected") or saved.get("Blocked"):
            raise RuntimeError("The selected device is already connected or blocked")
        if saved.get("Paired") and not fresh:
            raise RuntimeError("Existing pairing. Use --fresh to replace this Joy-Con's bond")
        if saved:
            self.call(self.adapter, ADAPTER, "RemoveDevice", GLib.Variant("(o)", (self.path,)))
            self.log("Cleared the selected Joy-Con entry")

        self.bus.signal_subscribe(
            BLUEZ, "org.freedesktop.DBus.ObjectManager", "InterfacesAdded",
            "/", None, Gio.DBusSignalFlags.NONE, self.added,
        )
        self.bus.signal_subscribe(
            BLUEZ, PROPERTIES, "PropertiesChanged", self.path, DEVICE,
            Gio.DBusSignalFlags.NONE, self.changed,
        )
        self.phase = "discover"
        self.call(self.adapter, ADAPTER, "StartDiscovery")
        self.scanning = True
        self.log("Scanning for the selected Joy-Con. Hold SYNC until the LEDs sweep.")
        GLib.timeout_add(50, self.check_input)
        GLib.timeout_add_seconds(scan_seconds, self.discovery_timeout)
        try:
            self.loop.run()
        finally:
            if self.phase == "pair":
                try:
                    self.call(self.path, DEVICE, "CancelPairing")
                except GLib.Error:
                    pass
            self.stop_scan()
        self.check_input()
        final = self.inventory().get(self.path, {}).get(DEVICE, {})
        self.log(f"Finished in {self.phase}. Paired={final.get('Paired', False)}, "
                 f"connected={final.get('Connected', False)}, driver seen={self.ever_bound}, "
                 f"input seen={self.ever_input}")
        return bool(final.get("Connected") and self.ever_input)

    def discovery_timeout(self):
        if self.phase == "discover":
            self.log("Discovery timeout. No pairing attempt was made.")
            self.loop.quit()
        return GLib.SOURCE_REMOVE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address", help="Bluetooth address of one original Nintendo Joy-Con")
    parser.add_argument("--adapter", default="hci0")
    parser.add_argument("--wait", type=int, default=90, help="Seconds to wait for discovery")
    parser.add_argument("--fresh", action="store_true", help="Replace the selected Joy-Con's saved bond")
    args = parser.parse_args()
    if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", args.address):
        parser.error("Expected a Bluetooth address")
    if not re.fullmatch(r"hci[0-9]+", args.adapter):
        parser.error("Expected an adapter name such as hci0")
    if not 1 <= args.wait <= 600:
        parser.error("--wait must be between 1 and 600 seconds")
    try:
        return 0 if ProfileTrial(args.address.upper(), args.adapter).run(args.fresh, args.wait) else 1
    except (RuntimeError, GLib.Error) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
