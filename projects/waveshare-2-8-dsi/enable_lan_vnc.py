"""Prompt privately for a VNC password, then enable the reviewed LAN server."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import time

ROOT = Path(__file__).resolve().parent
STATE = Path('/var/lib/torque-display')
PASSWORD = STATE / 'vnc.passwd'
UNIT = Path('/etc/systemd/system/torque-vnc.service')
OLD_UNIT_SHA = 'd2a25aca5d578dc2cc34af71a3dff8e2d640b426ad3e26ddaa69936962f9ddf8'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace(path, data, mode=0o644):
    temporary = path.with_name(path.name + '.torque-new')
    with temporary.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(mode)
    temporary.replace(path)


def security_types(address):
    with socket.create_connection((address, 5900), timeout=3) as connection:
        def read(size):
            result = b''
            while len(result) < size:
                data = connection.recv(size - len(result))
                if not data:
                    raise RuntimeError('VNC closed before authentication negotiation')
                result += data
            return result
        if not read(12).startswith(b'RFB '):
            raise RuntimeError('Unexpected VNC protocol')
        connection.sendall(b'RFB 003.008\n')
        methods = list(read(read(1)[0]))
        if methods != [2]:
            raise RuntimeError('Expected password-only VNC authentication')
        return methods


def listener_addresses(output, address):
    addresses = {line.split()[3] for line in output.splitlines() if line.strip()}
    if addresses != {address + ':5900'}:
        raise RuntimeError('Unexpected VNC listener addresses')
    return addresses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage-only', action='store_true', help='Stop obsolete VNC and stage the password-gated LAN unit without prompting')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise RuntimeError('Run through sudo in your SSH terminal')
    os.umask(0o077)
    if not args.stage_only and not os.isatty(0):
        raise RuntimeError('A terminal is required for private password entry')
    new_unit = (ROOT / 'torque-vnc.service').read_bytes()
    old_unit = UNIT.read_bytes()
    if sha(old_unit) not in (OLD_UNIT_SHA, sha(new_unit)):
        raise RuntimeError('VNC service differs from the reviewed versions')
    network = json.loads(subprocess.check_output(
        ['/usr/bin/python3', '-I', str(ROOT / 'vnc_lan.py'), '--check'], text=True))
    baseline = {str(p): sha(p.read_bytes()) for p in (
        Path('/boot/efi/loader/loader.conf'), Path('/etc/systemd/system/torque.service'),
        Path('/home/arduino/.config/torque/settings.json'))}
    if args.stage_only:
        backup = STATE / 'vnc-loopback.service'
        if not backup.exists():
            backup.write_bytes(old_unit)
            backup.chmod(0o600)
        subprocess.run(['/usr/bin/systemctl', 'stop', 'torque-vnc.service'], check=True)
        replace(Path('/usr/local/libexec/torque-vnc-lan.py'), (ROOT / 'vnc_lan.py').read_bytes())
        replace(UNIT, new_unit)
        subprocess.run(['/usr/bin/systemd-analyze', 'verify', str(UNIT)], check=True)
        subprocess.run(['/usr/bin/systemctl', 'daemon-reload'], check=True)
        subprocess.run(['/usr/bin/systemctl', 'enable', 'torque-vnc.service'], check=True)
        if any(sha(Path(p).read_bytes()) != digest for p, digest in baseline.items()):
            raise RuntimeError('Display boot or Torque settings changed unexpectedly')
        print('Obsolete loopback VNC stopped. Direct LAN VNC staged; private password setup is required to start it.')
        return
    if not PASSWORD.exists():
        print('Choose a separate 8-character VNC password. Enter it only at the following terminal prompts.', flush=True)
        subprocess.run(['/usr/bin/x11vnc', '-storepasswd', str(PASSWORD)], check=True)
    if PASSWORD.is_symlink() or PASSWORD.stat().st_uid != 0 or PASSWORD.stat().st_size != 8:
        raise RuntimeError('Password file was not created as expected')
    PASSWORD.chmod(0o600)
    backup = STATE / 'vnc-loopback.service'
    if not backup.exists():
        backup.write_bytes(old_unit)
        backup.chmod(0o600)
    replace(Path('/usr/local/libexec/torque-vnc-lan.py'), (ROOT / 'vnc_lan.py').read_bytes())
    replace(UNIT, new_unit)
    subprocess.run(['/usr/bin/systemd-analyze', 'verify', str(UNIT)], check=True)
    subprocess.run(['/usr/bin/systemctl', 'daemon-reload'], check=True)
    subprocess.run(['/usr/bin/systemctl', 'enable', 'torque-vnc.service'], check=True)
    subprocess.run(['/usr/bin/systemctl', 'restart', 'torque-vnc.service'], check=True)
    deadline = time.monotonic() + 20
    while True:
        try:
            methods = security_types(network['address'])
            break
        except RuntimeError:
            subprocess.run(['/usr/bin/systemctl', 'stop', 'torque-vnc.service'], check=True)
            raise
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.5)
    listeners = subprocess.check_output(['/usr/bin/ss', '-H', '-ltn', 'sport = :5900'], text=True)
    try:
        listener_addresses(listeners, network['address'])
    except RuntimeError:
        subprocess.run(['/usr/bin/systemctl', 'stop', 'torque-vnc.service'], check=True)
        raise RuntimeError('Unexpected VNC listener addresses; server stopped')
    if any(sha(Path(p).read_bytes()) != digest for p, digest in baseline.items()):
        raise RuntimeError('Display boot or Torque settings changed unexpectedly')
    report = {'address': network['address'], 'network': network['network'], 'port': 5900,
              'security_types': methods, 'password_required': True, 'unit_sha256': sha(new_unit),
              'password_path': str(PASSWORD), 'password_mode': '0600', 'baseline_preserved': True}
    replace(STATE / 'lan-vnc.json', (json.dumps(report, indent=2) + '\n').encode(), 0o600)
    print('Direct VNC is ready and enabled on boot: vnc://' + network['address'])
    print('Use the VNC password you just set. No SSH tunnel is required.')


if __name__ == '__main__':
    main()
