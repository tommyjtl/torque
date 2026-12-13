#!/usr/bin/env python3
"""Install the Joy-Con monitor and its XFCE launchers as the desktop user."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

import cairo
from gi.repository import Gio, GLib

from joycon_view import BACKGROUND, SHELL, box, disk


def write_icon(path):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 128, 128)
    ctx = cairo.Context(surface)
    box(ctx, 5, 5, 118, 118, 27, BACKGROUND)
    for x, side in [(21, "Left"), (69, "Right")]:
        box(ctx, x, 22, 38, 84, 17, SHELL[side])
        box(ctx, x+20 if side == "Left" else x, 22, 18, 84, 4, SHELL[side])
        stick, face = (46, 80) if side == "Left" else (80, 46)
        disk(ctx, x+19, stick, 10, BACKGROUND)
        for dx, dy in ((0,-9), (9,0), (0,9), (-9,0)):
            disk(ctx, x+19+dx, face+dy, 4, BACKGROUND)
    surface.write_to_png(str(path))


def install():
    if sys.platform != "linux" or os.geteuid() == 0:
        raise SystemExit("Run this installer as the UNO Q desktop user.")
    source = Path(__file__).resolve().parent
    data = Path(GLib.get_user_data_dir())
    app = data / "torque/joycon-input-check"
    apps = data / "applications"
    desktop = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
                   or Path.home() / "Desktop")
    for path in (app, apps, desktop):
        path.mkdir(parents=True, exist_ok=True)
    entry = f"""[Desktop Entry]
Version=1.0
Type=Application
Name=Joy-Con Test
Comment=See live button presses and stick directions for both Joy-Cons
Exec=/usr/bin/python3 -B "{app}/joycon_view.py"
Path={app}
Icon={app}/joycon.png
Terminal=false
StartupNotify=false
StartupWMClass=joycon-test
Categories=Utility;GTK;
"""
    with tempfile.TemporaryDirectory(dir=app) as stage:
        base = Path(stage)
        launcher = base / "joycon-test.desktop"
        launcher.write_text(entry)
        subprocess.run(["desktop-file-validate", str(launcher)], check=True)
        write_icon(base / "joycon.png")
        code = (source / "joycon_view.py").read_bytes()
        compile(code, "joycon_view.py", "exec")
        (base / "joycon_view.py").write_bytes(code)
        for file in ("joycon.png", "joycon_view.py"):
            os.replace(base / file, app / file)
        for target in (apps / launcher.name, desktop / "Joy-Con-Test.desktop"):
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
                temp.write(entry.encode())
            os.chmod(temp.name, 0o755 if target.parent == desktop else 0o644)
            os.replace(temp.name, target)
            print(f"Installed {target}")
    try:
        Gio.File.new_for_path(str(desktop / "Joy-Con-Test.desktop")).set_attribute_string(
            "metadata::trusted", "true", Gio.FileQueryInfoFlags.NONE, None
        )
    except GLib.Error as exc:
        print(f"Desktop trust metadata is unavailable ({exc.message})")


if __name__ == "__main__":
    install()
