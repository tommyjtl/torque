"""Compile the Waveshare panel module privately; never load or install it."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parent
KERNEL = '7.0.0-g122c2c22d838'
HEADERS = 'linux-headers-' + KERNEL
HEADER_VERSION = KERNEL + '-1'
HEADER_SHA256 = '4d1fb6b7f3b7633ac8d42b5c1d4638bccfc81a09e6a62c845f0609be264a82d6'
UPSTREAM_SHA256 = '9d6503a2bb10abb5d85b82bf575e9a0d87af5e39dfbcce6ff2c290eb5904140f'
# The reviewed apt simulation reported exactly these 22 new packages. Extracting
# their data archives runs no maintainer scripts and changes no package database.
PACKAGES = (
    'binutils', 'binutils-aarch64-linux-gnu', 'binutils-common', 'gcc', 'gcc-14',
    'gcc-14-aarch64-linux-gnu', 'gcc-aarch64-linux-gnu', 'libasan8', 'libbinutils',
    'libcc1-0', 'libctf-nobfd0', 'libctf0', 'libgcc-14-dev', 'libgprofng0',
    'libhwasan0', 'libitm1', 'liblsan0', 'libsframe1', 'libtsan2', 'libubsan1',
    HEADERS, 'make',
)


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def capture(*args, env=None):
    return subprocess.run(args, text=True, capture_output=True, env=env,
                          check=True, timeout=30).stdout.strip()


def snapshot():
    status = json.loads(capture('torque', 'status', '--json'))
    device = status['device']
    files = [Path('/etc/systemd/system/torque.service'),
             Path('/var/lib/dpkg/status'),
             Path.home() / '.config/torque/settings.json',
             Path('/boot/efi/loader/loader.conf')]
    files.extend(sorted(Path('/boot/efi/loader/entries').glob('*.conf')))
    files.extend(sorted(Path('/boot/efi/dtb/qcom').glob('*arduino-imola*.dtb*')))
    service = capture('systemctl', 'show', 'torque.service', '-p', 'MainPID',
                      '-p', 'ActiveState', '-p', 'SubState', '-p', 'User',
                      '-p', 'NoNewPrivileges', '-p', 'UnitFileState')
    return {
        'kernel': os.uname().release,
        'release': os.path.realpath('/opt/torque/current'),
        'daemon_epoch': status['epoch'],
        'active': status['active'],
        'device_ready': device['ready'],
        'device_owner': device['owner'],
        'mcu_boot_id': device['snapshot']['boot_id'],
        'display_mode': device.get('display_mode'),
        'retained_matrix': device.get('retained_matrix'),
        'service': service,
        'hardware_configuration': json.loads(capture(
            'arduino-linux-config', 'hw', 'show', '--format', 'json')),
        'panel_module_loaded': Path('/sys/module/panel_waveshare_dsi').exists(),
        'protected_file_hashes': {str(p): sha256(p) for p in files if p.is_file()},
    }


def stage_tools():
    import apt  # Installed python-apt reads the already configured package index.

    tools = ROOT / '.tools'
    downloads = ROOT / 'downloads'
    tools.mkdir(exist_ok=True)
    downloads.mkdir(exist_ok=True)
    cache = apt.Cache()
    lock_path = ROOT / 'packages-lock.json'
    locked = json.loads(lock_path.read_text()) if lock_path.exists() else {}
    if locked and set(locked) != set(PACKAGES):
        raise RuntimeError('Locked build package set differs from the reviewed set')
    selected = {}
    for name in PACKAGES:
        version = (cache[name].versions[locked[name]['version']]
                   if locked else cache[name].candidate)
        if name == HEADERS:
            version = cache[name].versions[HEADER_VERSION]
        if version is None:
            raise RuntimeError('No configured package candidate: ' + name)
        digest = version.record['SHA256']
        if locked and digest != locked[name]['sha256']:
            raise RuntimeError('Locked package hash changed: ' + name)
        if name == HEADERS and digest != HEADER_SHA256:
            raise RuntimeError('Exact kernel header hash changed')
        uri = version.uris[0]
        parsed = urllib.parse.urlsplit(uri)
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise RuntimeError('Package URL contains unsupported authentication or query')
        if parsed.hostname not in ('apt-repo.arduino.cc', 'deb.debian.org',
                                   'security.debian.org'):
            raise RuntimeError('Unexpected package repository')
        uri = urllib.parse.urlunsplit(('https', parsed.netloc, parsed.path, '', ''))
        selected[name] = {'version': version.version, 'bytes': version.size,
                          'sha256': digest, 'url': uri}
    total = sum(item['bytes'] for item in selected.values())
    if total > 100 * 1024**2 or shutil.disk_usage(ROOT).free < 600 * 1024**2:
        raise RuntimeError('Private build storage budget not available')
    lock_path.write_text(json.dumps(selected, indent=2) + '\n')
    print('PACKAGE_STAGE: ' + str(len(selected)) + ' archives, ' + str(total) + ' bytes', flush=True)
    for name, item in selected.items():
        path = downloads / (name + '_' + item['version'] + '.deb')
        if not path.exists() or sha256(path) != item['sha256']:
            temporary = path.with_suffix('.partial')
            with urllib.request.urlopen(item['url'], timeout=60) as response:
                with temporary.open('wb') as output:
                    shutil.copyfileobj(response, output)
            if temporary.stat().st_size != item['bytes'] or sha256(temporary) != item['sha256']:
                raise RuntimeError('Package checksum/size mismatch: ' + name)
            temporary.replace(path)
        print('EXTRACT: ' + name, flush=True)
        subprocess.run(['dpkg-deb', '--extract', str(path), str(tools)],
                       check=True, timeout=60)
    # cpp's backend is already installed. A normal gcc installation uses it,
    # but a relocated gcc searches only its private prefix. Reuse the matching
    # root-owned executable through a private symlink; do not alter /usr.
    backend = Path('/usr/libexec/gcc/aarch64-linux-gnu/14/cc1')
    backend_version = capture('dpkg-query', '-W', '-f=${Version}',
                              'cpp-14-aarch64-linux-gnu')
    if not backend.is_file() or backend_version != selected['gcc-14-aarch64-linux-gnu']['version']:
        raise RuntimeError('Installed cpp backend does not match the private GCC driver')
    link = tools / 'usr/libexec/gcc/aarch64-linux-gnu/14/cc1'
    link.parent.mkdir(parents=True, exist_ok=True)
    if not link.exists() and not link.is_symlink():
        link.symlink_to(backend)
    runtime = tools / 'runtime-libs'
    runtime.mkdir(exist_ok=True)
    excluded = ('libc.so', 'libm.so', 'libpthread', 'libdl.so', 'librt.so',
                'ld-linux', 'libresolv', 'libnss')
    for directory in (tools / 'usr/lib/aarch64-linux-gnu', tools / 'lib/aarch64-linux-gnu'):
        for path in directory.glob('*.so*'):
            if path.is_file() and not path.name.startswith(excluded):
                target = runtime / path.name
                if not target.exists() and not target.is_symlink():
                    target.symlink_to(path.resolve())
    return tools


def main():
    os.umask(0o077)
    if os.geteuid() == 0:
        raise RuntimeError('Run as the ordinary arduino account, without sudo')
    if os.uname().release != KERNEL or os.uname().machine != 'aarch64':
        raise RuntimeError('This compile experiment is pinned to the inspected UNO Q kernel')
    if sha256(ROOT / 'upstream/panel-waveshare-dsi.c') != UPSTREAM_SHA256:
        raise RuntimeError('Upstream source checksum mismatch')
    before = snapshot()
    if not before['device_ready'] or before['active'] or before['device_owner'] is not None:
        raise RuntimeError('Board is not idle/ready; do not cancel work to compile')
    (ROOT / 'baseline.json').write_text(json.dumps(before, indent=2) + '\n')
    tools = stage_tools()
    headers = tools / 'usr/src' / HEADERS
    build = ROOT / 'build'
    build.mkdir(exist_ok=True)
    for name in ('Makefile', 'panel-waveshare-dsi.c'):
        shutil.copy2(ROOT / name, build / name)
    env = os.environ.copy()
    env.update(PATH=str(tools / 'usr/bin') + ':/usr/sbin:/usr/bin:/bin',
               LD_LIBRARY_PATH=str(tools / 'runtime-libs'), LC_ALL='C')
    prefix = str(tools / 'usr/bin/aarch64-linux-gnu-')
    command = [str(tools / 'usr/bin/make'), '-C', str(headers),
               'M=' + str(build), 'ARCH=arm64', 'CROSS_COMPILE=' + prefix,
               'CC=' + prefix + 'gcc', 'HOSTCC=' + prefix + 'gcc',
               '-j1', 'modules']
    print('COMPILING: one job, no module loading or installation', flush=True)
    with (ROOT / 'build.log').open('w') as log:
        result = subprocess.run(command, env=env, stdout=log,
                                stderr=subprocess.STDOUT, timeout=180)
    if result.returncode:
        print('\n'.join((ROOT / 'build.log').read_text().splitlines()[-35:]), flush=True)
        raise RuntimeError('Module compile failed; inspect build.log')
    module = build / 'panel-waveshare-dsi.ko'
    vermagic = capture('/usr/sbin/modinfo', '-F', 'vermagic', str(module))
    if not vermagic.startswith(KERNEL + ' '):
        raise RuntimeError('Built module has the wrong kernel identity')
    elf_header = capture(prefix + 'readelf', '-h', str(module), env=env)
    if 'AArch64' not in elf_header:
        raise RuntimeError('Built module is not ARM64')
    after = snapshot()
    unchanged = {key: before[key] == after[key] for key in before}
    receipt = {
        'command': command, 'source_sha256': sha256(ROOT / 'panel-waveshare-dsi.c'),
        'module_sha256': sha256(module), 'module_bytes': module.stat().st_size,
        'vermagic': vermagic, 'elf_header': elf_header,
        'installed_cpp_backend': {
            'version': capture('dpkg-query', '-W', '-f=${Version}', 'cpp-14-aarch64-linux-gnu'),
            'sha256': sha256('/usr/libexec/gcc/aarch64-linux-gnu/14/cc1'),
        },
        'baseline_unchanged': unchanged, 'after': after,
        'scope': 'Private compile only; module not loaded or installed; no OS package registration',
    }
    (ROOT / 'build-result.json').write_text(json.dumps(receipt, indent=2) + '\n')
    if not all(unchanged.values()):
        raise RuntimeError('Board baseline changed during compile; inspect build-result.json')
    print(json.dumps({'result': 'MODULE_COMPILED_NOT_ACTIVATED',
                      'module_sha256': receipt['module_sha256'],
                      'module_bytes': receipt['module_bytes'], 'vermagic': vermagic,
                      'baseline_unchanged': True}), flush=True)


if __name__ == '__main__':
    main()
