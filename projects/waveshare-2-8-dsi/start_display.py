"""Load the reviewed Linux panel module once and verify software binding."""
import hashlib
import os
from pathlib import Path
import subprocess
import time

KERNEL = '7.0.0-g122c2c22d838'
MODULE_SHA = '06ea129efa2f1d7ff4ae0772a389434cb0ca24e1680621ad61f2f71835a7c2c6'
PANEL_NODE = Path('/sys/firmware/devicetree/base/soc@0/cci@5c1b000/i2c-bus@0/panel@45')


def ready():
    clients = [p for p in Path('/sys/bus/i2c/devices').glob('*-0045')
               if (p / 'of_node').resolve() == PANEL_NODE]
    bound = len(clients) == 1 and (clients[0] / 'driver/module').resolve() == Path('/sys/module/panel_waveshare_dsi')
    modes = any('480x640' in (p / 'modes').read_text().splitlines()
                and (p / 'status').read_text().strip() == 'connected'
                for p in Path('/sys/class/drm').glob('*-DSI-*'))
    return bound and modes and (Path('/sys/class/backlight') / clients[0].name).exists()


def main():
    if os.uname().release != KERNEL:
        raise RuntimeError('Panel module requires its reviewed kernel; rebuild after a kernel upgrade')
    marker = Path('/sys/firmware/devicetree/base/chosen/torque,dsi-trial')
    if marker.read_bytes().rstrip(b'\0') != b'waveshare-2-8-image-v1':
        raise RuntimeError('Expected panel tree is not active')
    module = Path('/lib/modules') / KERNEL / 'extra/torque-display/panel-waveshare-dsi.ko'
    if hashlib.sha256(module.read_bytes()).hexdigest() != MODULE_SHA:
        raise RuntimeError('Installed panel module checksum differs')
    subprocess.run(['/usr/sbin/modprobe', 'panel_waveshare_dsi'], check=True, timeout=30)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if ready():
            print('Waveshare 480x640 panel bound with backlight; physical image requires observation.')
            return
        time.sleep(0.25)
    raise RuntimeError('Panel binding did not complete; inspect kernel messages, no automatic reset/reload')


if __name__ == '__main__':
    main()
