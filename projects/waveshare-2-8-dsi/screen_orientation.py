#!/usr/bin/env python3
"""Configure the UNO Q panel orientation in XFCE."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time


ROTATION_PROPERTY = "/Default/DSI-1/Rotation"
ROTATIONS = {"0": "normal", "90": "left", "180": "inverted", "270": "right"}
LABELS = {"0": "Portrait", "90": "Landscape left", "180": "Upside-down portrait", "270": "Landscape right"}
SETTING_ERRORS = (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired)
TOUCH_DEVICE = "Waveshare UNO Q Touch"
CTM = "Coordinate Transformation Matrix"
# The installed GT911 driver already reports coordinates for the 90° left
# desktop. These are XInput transforms relative to that calibrated position.
MATRICES = {
    "0":   (0, 1, 0, -1, 0, 1, 0, 0, 1),
    "90":  (1, 0, 0, 0, 1, 0, 0, 0, 1),
    "180": (0, -1, 1, 1, 0, 0, 0, 0, 1),
    "270": (-1, 0, 1, 0, -1, 1, 0, 0, 1),
}


def command(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=5)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{args[0]} failed")
    return result.stdout.strip()


def preference_file():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "torque-screen-orientation"


def saved_angle():
    try:
        angle = preference_file().read_text(encoding="ascii").strip()
    except FileNotFoundError:
        # Existing installations keep their XFCE setting until the next save.
        angle = command("xfconf-query", "-c", "displays", "-p", ROTATION_PROPERTY)
    if angle not in ROTATIONS:
        raise RuntimeError(f"Unexpected saved DSI-1 rotation: {angle!r}")
    return angle


def validate_choice(angle):
    if angle not in ROTATIONS:
        raise ValueError(f"Unsupported rotation: {angle!r}")
    if command("xfconf-query", "-c", "displays", "-p", "/ActiveProfile") != "Default":
        raise RuntimeError("Select the UNO Q's Default XFCE display profile first")


def write_preference(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Flush both the contents and rename before reporting success.
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".screen-orientation-")
    pending = Path(temporary)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        pending.unlink(missing_ok=True)


def save_angle(angle):
    validate_choice(angle)
    write_preference(preference_file(), f"{angle}\n".encode("ascii"))


def panel_ready(outputs, angle):
    # XRandR omits "normal" for an unrotated output. The parenthesized
    # directions list capabilities, so only inspect the text before it.
    size = "480x640" if angle in ("0", "180") else "640x480"
    active = [line.split(" (", 1)[0] for line in outputs.splitlines()
              if re.search(r" connected (primary )?\d+x\d+[+-]\d+[+-]\d+", line)]
    direction = "(?: normal)?" if angle == "0" else " " + ROTATIONS[angle]
    return len(active) == 1 and bool(re.fullmatch(
        rf"DSI-1 connected (?:primary )?{size}\+0\+0{direction}", active[0]))


def current_angle():
    outputs = command("xrandr", "--query")
    return next((angle for angle in ROTATIONS if panel_ready(outputs, angle)), None)


def touch_matrix(xinput):
    props = command(xinput, "list-props", TOUCH_DEVICE)
    match = re.search(rf"^\s*{CTM} \(\d+\):\s*(.+)$", props, re.MULTILINE)
    if not match:
        raise RuntimeError(f"{TOUCH_DEVICE} has no {CTM}")
    return tuple(float(field) for field in match[1].split(","))


def sync_touch(angle):
    xinput = shutil.which("xinput") or str(
        Path.home() / "torque/projects/waveshare-touch-2026-11-06/tools/usr/bin/xinput")
    deadline = time.monotonic() + 10
    while True:
        try:
            if current_angle() != angle:
                raise RuntimeError(f"Waiting for the single DSI-1 desktop at {angle}°")
            current = touch_matrix(xinput)
            break
        except RuntimeError:
            if time.monotonic() >= deadline:
                raise
        time.sleep(0.2)
    target = MATRICES[angle]
    if current != target:
        command(xinput, "set-prop", "--type=float", TOUCH_DEVICE, CTM, *map(str, target))
        if touch_matrix(xinput) != target:
            raise RuntimeError("Touchscreen transform did not match the selected angle")


def apply_session_angle(angle, live):
    if live != angle:
        command("xrandr", "--output", "DSI-1", "--rotate", ROTATIONS[angle])
    sync_touch(angle)


def read_preference(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def apply_and_save(angle):
    validate_choice(angle)
    previous_angle = current_angle()
    if previous_angle is None:
        raise RuntimeError("Apply & Save requires the single Waveshare DSI-1 desktop")
    path = preference_file()
    previous_preference = read_preference(path)
    saving = False
    try:
        apply_session_angle(angle, previous_angle)
        saving = True
        write_preference(path, f"{angle}\n".encode("ascii"))
    except SETTING_ERRORS as error:
        rollback_errors = []
        try:
            apply_session_angle(previous_angle, current_angle())
        except SETTING_ERRORS as failure:
            rollback_errors.append(f"desktop: {failure}")
        if saving:
            try:
                # A directory flush can fail after the new file is visible.
                if read_preference(path) != previous_preference:
                    if previous_preference is None:
                        path.unlink(missing_ok=True)
                    else:
                        write_preference(path, previous_preference)
            except SETTING_ERRORS as failure:
                rollback_errors.append(f"saved orientation: {failure}")
        if rollback_errors:
            details = "; ".join(rollback_errors)
            raise RuntimeError(
                f"{error}\nRestoring the previous settings failed ({details})."
            ) from error
        raise


def apply_startup():
    # XFCE may restore its own prior layout during login. Wait for its
    # settings daemon and the panel before applying the user's startup choice.
    deadline = time.monotonic() + 30
    while True:
        try:
            owner = command("busctl", "--user", "call", "org.freedesktop.DBus",
                            "/org/freedesktop/DBus", "org.freedesktop.DBus",
                            "NameHasOwner", "s", "org.xfce.SettingsDaemon")
            if owner != "b true":
                raise RuntimeError("XFCE settings daemon was not ready at login")
            live = current_angle()
            if live is None:
                raise RuntimeError("The single DSI-1 desktop was not ready at login")
            break
        except (RuntimeError, subprocess.TimeoutExpired):
            if time.monotonic() >= deadline:
                raise
        time.sleep(0.25)

    if command("xfconf-query", "-c", "displays", "-p", "/ActiveProfile") != "Default":
        raise RuntimeError("The startup orientation requires the Default XFCE display profile")
    angle = saved_angle()
    if command("xfconf-query", "-c", "displays", "-p", ROTATION_PROPERTY) != angle:
        command("xfconf-query", "-c", "displays", "-p", ROTATION_PROPERTY, "-s", angle)
    apply_session_angle(angle, live)


def build_window(app, Gtk):
    window = Gtk.ApplicationWindow(application=app, title="Screen Orientation")
    window.set_icon_name("preferences-desktop-display")
    window.set_default_size(380, -1)
    window.set_position(Gtk.WindowPosition.CENTER)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=16)
    window.add(body)

    summary = Gtk.Grid(column_spacing=18, row_spacing=4)
    body.pack_start(summary, False, False, 0)
    current = Gtk.Label(xalign=0)
    saved = Gtk.Label(xalign=0)
    for row, (title, value) in enumerate((("On screen now", current), ("Saved for next login", saved))):
        summary.attach(Gtk.Label(label=title, xalign=0), 0, row, 1, 1)
        summary.attach(value, 1, row, 1, 1)
    body.pack_start(Gtk.Separator(), False, False, 0)

    grid = Gtk.Grid(column_spacing=8, row_spacing=4, column_homogeneous=True)
    body.pack_start(grid, False, False, 0)
    choices = {}
    first = None
    for index, (angle, title) in enumerate(LABELS.items()):
        radio = Gtk.RadioButton.new_from_widget(first)
        if first is None:
            first = radio
        label = Gtk.Label(xalign=0)
        label.set_markup(f"<b>{angle}°</b>\n{title}")
        radio.add(label)
        radio.set_size_request(-1, 48)
        radio.get_accessible().set_name(f"{angle} degrees, {title}")
        grid.attach(radio, index % 2, index // 2, 1, 1)
        choices[angle] = radio

    actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    body.pack_end(actions, False, False, 0)
    close = Gtk.Button.new_with_label("Close")
    close.set_size_request(74, 44)
    close.connect("clicked", lambda *_: window.close())
    save = Gtk.Button.new_with_label("Apply & Save")
    save.set_size_request(-1, 44)
    save.get_style_context().add_class(Gtk.STYLE_CLASS_SUGGESTED_ACTION)
    for button in (close, save):
        actions.pack_start(button, False, False, 0)

    stored = None
    live = None

    def describe(angle):
        return f"{angle}° · {LABELS[angle]}"

    def update_save(*_):
        save.set_sensitive(
            stored is not None and live is not None
            and (stored != live or not choices[stored].get_active()
                 or not preference_file().exists())
        )

    def refresh(*_):
        nonlocal stored, live
        try:
            live = current_angle()
        except SETTING_ERRORS:
            live = None
        current.set_text(describe(live) if live is not None else "Unavailable")
        try:
            previous = stored
            stored = saved_angle()
            saved.set_markup(f"<b>{describe(stored)}</b>")
            saved.set_tooltip_text(None)
            if stored != previous:
                choices[stored].set_active(True)
        except SETTING_ERRORS as error:
            stored = None
            saved.set_text("Unavailable")
            saved.set_tooltip_text(str(error))
        grid.set_sensitive(stored is not None)
        update_save()
        return False

    def commit(*_):
        selected = next(angle for angle, radio in choices.items() if radio.get_active())
        try:
            apply_and_save(selected)
        except SETTING_ERRORS as error:
            dialog = Gtk.MessageDialog(transient_for=window, modal=True,
                                       message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
                                       text="Couldn’t apply and save the orientation")
            dialog.format_secondary_text(str(error))
            dialog.connect("response", lambda widget, _: widget.destroy())
            dialog.show()
        refresh()

    for radio in choices.values():
        radio.connect("toggled", update_save)
    save.connect("clicked", commit)
    window.connect("focus-in-event", refresh)
    refresh()
    return window


def show_settings():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    app = Gtk.Application(application_id="org.torque.ScreenOrientation")

    def activate(app):
        window = app.get_active_window() or build_window(app, Gtk)
        window.show_all()
        window.present()

    app.connect("activate", activate)
    return app.run([sys.argv[0]])


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "0 = native portrait, 90 = left, 180 = upside down, 270 = right. "
        "Omit the angle to show the saved choice."))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("angle", choices=ROTATIONS, nargs="?", help="startup angle in degrees")
    group.add_argument("--sync-touch", action="store_true", help="align the touchscreen at XFCE login")
    group.add_argument("--apply-startup", action="store_true", help="apply the saved panel and touch orientation")
    group.add_argument("--gui", action="store_true", help="open the desktop settings window")
    args = parser.parse_args()
    # SSH and the local XFCE session use the same per-user D-Bus on the UNO Q.
    os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{os.getuid()}/bus")
    if args.gui:
        return show_settings()
    if args.apply_startup:
        apply_startup()
        return
    if args.sync_touch:
        sync_touch(saved_angle())
        return
    if args.angle is not None:
        save_angle(args.angle)
    angle = saved_angle()
    print(f"XFCE startup orientation: {angle}° ({ROTATIONS[angle]}).")
    if args.angle is not None:
        print("Takes effect at your next desktop login.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SETTING_ERRORS as error:
        sys.exit(f"screen-orientation: {error}")
