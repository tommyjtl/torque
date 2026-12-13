"""Compile only, as arduino, using the existing private kernel build tools."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
KERNEL = '7.0.0-g122c2c22d838'
SOURCES = ('driver/Makefile', 'driver/torque_goodix_trial.c', 'driver/gt911_protocol.h',
           'probe.py', 'trial.py', 'build_trial.py', 'visual.py', 'visual_bridge.py',
           'desktop_input.py', 'desktop_renderer.py', 'desktop_bridge.py')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    if os.geteuid() == 0 or os.uname().release != KERNEL or os.uname().machine != 'aarch64':
        raise RuntimeError('Compile only as the normal arduino account on the reviewed ARM64 kernel')
    tools = ROOT.parent/'waveshare-2-8-dsi/.tools'
    headers = tools/'usr/src'/('linux-headers-' + KERNEL)
    build = ROOT/'build'
    build.mkdir(exist_ok=True)
    sources = {name: digest(ROOT/name) for name in SOURCES}
    resources = {'tools/usr/bin/xinput':digest(ROOT/'tools/usr/bin/xinput')}
    if resources['tools/usr/bin/xinput'] != '4b5a38570075530c3b79f3b55c766af70761c22fc7b3e5da31802a6de8899be7':
        raise RuntimeError('Private XInput tool differs from the reviewed Debian executable')
    for path in (ROOT/'driver').iterdir():
        if path.is_file():
            shutil.copy2(path, build/path.name)
    # Reuse tools read-only. No package installation or changes to the panel project.
    env = os.environ.copy()
    env.update(PATH=str(tools/'usr/bin') + ':/usr/sbin:/usr/bin:/bin',
               LD_LIBRARY_PATH=str(tools/'runtime-libs'), LC_ALL='C')
    prefix = str(tools/'usr/bin/aarch64-linux-gnu-')
    command = [str(tools/'usr/bin/make'), '-C', str(headers), 'M=' + str(build),
               'ARCH=arm64', 'CROSS_COMPILE=' + prefix, 'CC=' + prefix + 'gcc',
               'HOSTCC=' + prefix + 'gcc', '-j1', 'modules']
    with (ROOT/'build.log').open('w') as log:
        subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=180)
    module = build/'torque_goodix_trial.ko'
    def capture(*args):
        return subprocess.check_output(args, env=env, text=True, timeout=10).strip()
    vermagic = capture('/usr/sbin/modinfo', '-F', 'vermagic', str(module))
    aliases = capture('/usr/sbin/modinfo', '-F', 'alias', str(module)).splitlines()
    dependencies = capture('/usr/sbin/modinfo', '-F', 'depends', str(module))
    if not vermagic.startswith(KERNEL + ' ') or aliases != ['i2c:torque_gt911_trial']:
        raise RuntimeError('Unexpected module kernel identity or binding aliases')
    if dependencies:
        raise RuntimeError('Unexpected external module dependencies: ' + dependencies)
    if 'AArch64' not in capture(prefix + 'readelf', '-h', str(module)):
        raise RuntimeError('Wrong module architecture')
    if sources != {name: digest(ROOT/name) for name in SOURCES}:
        raise RuntimeError('Source changed during compilation; no receipt issued')
    receipt = {'schema': 1, 'kernel': KERNEL, 'sources': sources, 'resources':resources,
               'module': 'build/torque_goodix_trial.ko', 'module_sha256': digest(module),
               'module_bytes': module.stat().st_size, 'vermagic': vermagic,
               'aliases': aliases, 'dependencies': dependencies, 'command': command,
               'loaded': False, 'installed': False}
    (ROOT/'build-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    main()
