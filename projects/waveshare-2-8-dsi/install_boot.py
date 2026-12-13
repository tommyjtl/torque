"""Install persistent display and password-gated LAN VNC startup."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
TRIAL = Path('/boot/efi/torque-dsi-trial/fb529266fba1a25a')
BACKUP = Path('/var/lib/torque-display')
KERNEL = '7.0.0-g122c2c22d838'
LOADER_SHA = '8c91943843df2c44f225fad846286c88fe43c1727e55f6766a5de0db8c31567b'
TREE_SHA = 'ef7f939847f6152214398353528a9756cb77209c03aacbe612a23205d9ebf7ce'
MODULE_SHA = '06ea129efa2f1d7ff4ae0772a389434cb0ca24e1680621ad61f2f71835a7c2c6'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def command(*args):
    return subprocess.run(args, text=True, capture_output=True, check=True, timeout=45).stdout


def write_new(path, data, mode=0o644):
    if path.exists() or path.is_symlink():
        if path.is_symlink() or path.read_bytes() != data:
            raise RuntimeError('Refusing to replace unexpected file: ' + str(path))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    if not str(path).startswith('/boot/efi/'):
        path.chmod(mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if not args.apply or os.geteuid() != 0:
        parser.error('Explicit --apply and administrator privileges required')
    if os.uname().release != KERNEL:
        raise RuntimeError('Running kernel differs')
    if (BACKUP / 'installation.json').exists():
        raise RuntimeError('Installation already recorded; verify it instead of repeating changes')
    status = json.loads(command('/usr/sbin/runuser', '-u', 'arduino', '--', '/usr/local/bin/torque', 'status', '--json'))
    if status['active'] or status['pending'] or status['maintenance'] or status['device']['owner'] is not None or not status['device']['ready']:
        raise RuntimeError('Torque is busy or the controller is not ready')
    selected = json.loads(command('/usr/sbin/runuser', '-u', 'arduino', '--', 'arduino-app-cli', '--format', 'json', 'properties', 'get', 'default'))['app']['FullPath']
    if selected != '/var/lib/torque/device/uno-q/controller':
        raise RuntimeError('Unexpected Arduino boot default')
    efivars = Path('/sys/firmware/efi/efivars')
    if list(efivars.glob('LoaderEntryOneShot-*')) or list(efivars.glob('LoaderEntryDefault-*')):
        raise RuntimeError('An EFI selection override is present')
    loader = Path('/boot/efi/loader/loader.conf')
    original = loader.read_bytes()
    if sha(original) != LOADER_SHA:
        raise RuntimeError('Original loader configuration differs')
    tree = (TRIAL / 'display.dtb').read_bytes()
    module = (TRIAL / 'panel-waveshare-dsi.ko').read_bytes()
    if sha(tree) != TREE_SHA or sha(module) != MODULE_SHA:
        raise RuntimeError('Reviewed display artifact differs')
    entry = Path('/boot/efi/loader/entries/torque-dsi-panel-fb529266fba1a25a.conf').read_text()
    if sha(entry.encode()) != '81e42d88b222de171c04b6841ded0a97ce5144929906b9907c8defee8e86f60c':
        raise RuntimeError('Reviewed boot entry differs')
    entry = entry.replace('Torque Waveshare 2.8 image trial', 'Torque Waveshare 2.8 display')
    entry = entry.replace('/torque-dsi-trial/fb529266fba1a25a/display.dtb', '/torque-display/waveshare-2-8.dtb')
    baseline = {str(p): sha(p.read_bytes()) for p in (
        Path('/etc/systemd/system/torque.service'), Path('/home/arduino/.config/torque/settings.json'))}
    BACKUP.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_new(BACKUP / 'original-loader.conf', original, 0o600)
    destinations = {
        Path('/boot/efi/torque-display/waveshare-2-8.dtb'): tree,
        Path('/boot/efi/loader/entries/torque-display.conf'): entry.encode(),
        Path('/lib/modules') / KERNEL / 'extra/torque-display/panel-waveshare-dsi.ko': module,
        Path('/usr/local/libexec/torque-display-start.py'): (ROOT / 'start_display.py').read_bytes(),
        Path('/usr/local/libexec/torque-vnc-lan.py'): (ROOT / 'vnc_lan.py').read_bytes(),
        Path('/etc/systemd/system/torque-display.service'): (ROOT / 'torque-display.service').read_bytes(),
        Path('/etc/systemd/system/torque-vnc.service'): (ROOT / 'torque-vnc.service').read_bytes(),
    }
    for path, data in destinations.items():
        if path.exists() and (path.is_symlink() or path.read_bytes() != data):
            raise RuntimeError('Existing destination differs: ' + str(path))
    for path, data in destinations.items():
        write_new(path, data)
    command('/usr/sbin/depmod', '-a', KERNEL)
    command('/usr/bin/systemd-analyze', 'verify', '/etc/systemd/system/torque-display.service', '/etc/systemd/system/torque-vnc.service')
    command('/usr/bin/systemctl', 'daemon-reload')
    command('/usr/bin/systemctl', 'enable', 'torque-display.service', 'torque-vnc.service')
    command('/usr/bin/systemctl', 'start', 'torque-display.service', 'torque-vnc.service')
    lines = original.decode().splitlines()
    if sum(line.startswith('default ') for line in lines) != 1:
        raise RuntimeError('Unexpected default selection syntax')
    updated = ('\n'.join('default torque-display.conf' if line.startswith('default ') else line for line in lines) + '\n').encode()
    if loader.read_bytes() != original:
        raise RuntimeError('Loader configuration changed during installation')
    temporary = loader.with_name('loader.conf.torque-new')
    write_new(temporary, updated)
    temporary.replace(loader)
    os.sync()
    if any(sha(Path(path).read_bytes()) != expected for path, expected in baseline.items()):
        raise RuntimeError('Torque service/settings changed during installation')
    manifest = {'kernel': KERNEL, 'files': {str(p): sha(data) for p, data in destinations.items()},
                'original_loader_sha256': sha(original), 'new_loader_sha256': sha(updated),
                'protected_baseline': baseline, 'arduino_boot_default': selected,
                'vnc_access': 'Private Wi-Fi IPv4:5900; requires /var/lib/torque-display/vnc.passwd',
                'before_epoch': status['epoch'], 'before_mcu_boot': status['device']['snapshot']['boot_id']}
    write_new(BACKUP / 'installation.json', (json.dumps(manifest, indent=2) + '\n').encode(), 0o600)
    print('Persistent display and LAN VNC startup configured. Complete enable_lan_vnc.py to set its password.')


if __name__ == '__main__':
    main()
