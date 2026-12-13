#!/usr/bin/env python3
"""Install the native game and its Xfce launchers for the UNO Q desktop user."""

import hashlib
import os
from pathlib import Path
import platform
import subprocess
import tempfile

from gi.repository import Gio, GLib


def publish(target, contents, mode):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        candidate = Path(staging) / target.name
        candidate.write_bytes(contents)
        candidate.chmod(mode)
        if target.suffix == ".desktop":
            subprocess.run(["desktop-file-validate", candidate], check=True)
        os.replace(candidate, target)


def install():
    if platform.system() != "Linux" or platform.machine() != "aarch64" or os.geteuid() == 0:
        raise SystemExit("Run as the UNO Q desktop user.")
    source = Path(__file__).resolve().parent
    binary = source / "build/unoq/apex-coast"
    subprocess.run([binary, "--check"], check=True)
    data = Path(GLib.get_user_data_dir())
    app = data / "torque/apex-coast"
    desktop = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
                   or Path.home() / "Desktop") / "Apex-Coast.desktop"
    entry = f"""[Desktop Entry]
Type=Application
Name=Apex Coast
Comment=Race the Cobalt Bay time trial with Joy-Cons or keyboard
Exec="{app}/apex-coast" --gpu
Icon={app}/apex-coast.png
Terminal=false
StartupNotify=false
Categories=Game;SportsGame;
Actions=Demo;Software;

[Desktop Action Demo]
Name=Watch one lap
Exec="{app}/apex-coast" --gpu --demo

[Desktop Action Software]
Name=Play with the Mojo software renderer
Exec="{app}/apex-coast"
""".encode()
    publish(app / "LICENSE", (source / "LICENSE").read_bytes(), 0o644)
    publish(app / "apex-coast.png", (source / "apex-coast.png").read_bytes(), 0o644)
    publish(app / "apex-coast", binary.read_bytes(), 0o755)
    publish(data / "applications/apex-coast.desktop", entry, 0o644)
    publish(desktop, entry, 0o755)
    launcher = Gio.File.new_for_path(str(desktop))
    try:
        launcher.set_attribute_string("metadata::xfce-exe-checksum",
                                      hashlib.sha256(entry).hexdigest(),
                                      Gio.FileQueryInfoFlags.NONE, None)
    except GLib.Error as exc:
        print(f"Xfce may ask to trust the launcher ({exc.message})")
    print(f"Installed {desktop}")


if __name__ == "__main__":
    install()
