"""Review, then explicitly install the pinned active-display VNC launcher."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import time

ROOT = Path(__file__).resolve().parent
LIVE = Path('/usr/local/libexec/torque-vnc-lan.py')
UNIT = Path('/etc/systemd/system/torque-vnc.service')
STATE = Path('/var/lib/torque-display')
SOURCE_SHA = 'c6ca926ce71b7c5f66471574603ffa857683cd7804d1e7c48755217f192c1f58'
OLD_SHA = 'a6a90841b2595729fc2f14d8cf3b8102e5498cc85820cdcb442ad90a3145bcb2'
UNIT_SHA = '5196c66655506a4a254fc65b251953b8378facf0b619ab294b3b6672d61c3a6d'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def private_metadata(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077 or info.st_size != 8:
        raise RuntimeError('Existing private VNC password metadata is invalid; it was not read or changed')
    return info.st_ino, info.st_mtime_ns, info.st_uid, stat.S_IMODE(info.st_mode), info.st_size


def replace(path, data):
    temporary = path.with_name(path.name + '.follow-new')
    with temporary.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(0o644)
    temporary.replace(path)


def security_types(address):
    with socket.create_connection((address, 5900), timeout=3) as connection:
        def read(size):
            data = b''
            while len(data) < size:
                block = connection.recv(size-len(data))
                if not block:
                    raise OSError('VNC changed displays during handshake')
                data += block
            return data
        if not read(12).startswith(b'RFB '):
            raise RuntimeError('Unexpected VNC protocol')
        connection.sendall(b'RFB 003.008\n')
        methods = list(read(read(1)[0]))
        if methods != [2]:
            raise RuntimeError('VNC did not require password-only authentication')
        return methods


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true', help='Requires sudo; restarts only VNC')
    args = parser.parse_args()
    source = (ROOT/'vnc_lan.py').read_bytes()
    if sha(source) != SOURCE_SHA:
        raise RuntimeError('Staged launcher differs from the reviewed source')
    for path in (LIVE, UNIT):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeError('Installed VNC files are not safely owned')
    previous = LIVE.read_bytes()
    if sha(previous) not in (OLD_SHA, SOURCE_SHA) or sha(UNIT.read_bytes()) != UNIT_SHA:
        raise RuntimeError('Installed VNC configuration differs from the reviewed baseline')
    subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet', 'torque-vnc.service'], check=True, timeout=5)
    spec = importlib.util.spec_from_file_location('reviewed_vnc', ROOT/'vnc_lan.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    interface = module.network()
    target = module.active_display()
    if not args.install:
        print(json.dumps({'check_only': True, 'address': str(interface.ip), 'active_display': target,
                          'launcher_sha256': SOURCE_SHA, 'unit_unchanged': True,
                          'restart_required': sha(previous) != SOURCE_SHA, 'reboot_required': False}, indent=2))
        return
    if os.geteuid() != 0:
        raise RuntimeError('Run --install with sudo in your own SSH terminal; do not send the password to an agent')
    module.validate_auth(target)
    password_before = private_metadata(module.PASSWORD)
    protected = [UNIT, Path('/etc/systemd/system/torque.service'), Path('/boot/efi/loader/loader.conf'),
                 Path('/etc/lightdm/lightdm.conf'), Path('/home/arduino/.config/torque/settings.json')]
    baseline = {str(p): sha(p.read_bytes()) for p in protected}
    if sha(previous) == SOURCE_SHA:
        print('Reviewed VNC follower is already installed; no restart performed.')
        return
    os.umask(0o077)
    backup = STATE/('vnc-follow-backup-'+str(time.time_ns()))
    backup.mkdir(mode=0o700)
    (backup/'vnc_lan.py').write_bytes(previous)
    try:
        replace(LIVE, source)
        subprocess.run(['/usr/bin/systemctl', 'restart', 'torque-vnc.service'], check=True, timeout=40)
        deadline = time.monotonic()+25
        while True:
            try:
                methods = security_types(str(interface.ip))
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RuntimeError('VNC listener did not become ready')
                time.sleep(.5)
        output = subprocess.check_output(['/usr/bin/ss', '-H', '-ltn', 'sport = :5900'], text=True)
        if {line.split()[3] for line in output.splitlines() if line.strip()} != {str(interface.ip)+':5900'}:
            raise RuntimeError('Unexpected VNC listener addresses')
        if any(sha(Path(path).read_bytes()) != digest for path, digest in baseline.items()):
            raise RuntimeError('Protected service, boot, login or Torque configuration changed')
        if private_metadata(module.PASSWORD) != password_before:
            raise RuntimeError('VNC password metadata changed')
        report = {'installed': True, 'launcher_sha256': SOURCE_SHA, 'previous_sha256': sha(previous),
                  'unit_sha256': UNIT_SHA, 'backup': str(backup), 'security_types': methods,
                  'address': str(interface.ip), 'port': 5900, 'password_preserved': True,
                  'protected_configuration_preserved': True, 'reboot_required': False}
        (STATE/'vnc-follow.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report, indent=2))
        print('Reconnect VNC at the same address. Enter the Linux account password only in its login screen.')
    except BaseException:
        replace(LIVE, previous)
        subprocess.run(['/usr/bin/systemctl', 'restart', 'torque-vnc.service'], check=True, timeout=40)
        raise


if __name__ == '__main__':
    main()
