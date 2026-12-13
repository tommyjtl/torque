"""Start authenticated VNC on the board's private Wi-Fi IPv4 address."""
import argparse
import ipaddress
import json
from pathlib import Path
import re
import signal
import stat
import subprocess
import threading

PASSWORD = Path('/var/lib/torque-display/vnc.passwd')
PRIVATE = tuple(ipaddress.ip_network(x) for x in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))


def select_lan(devices):
    candidates = []
    for device in devices:
        if device.get('ifname') != 'wlan0' or device.get('operstate') != 'UP':
            continue
        for address in device.get('addr_info', []):
            if address.get('family') != 'inet' or address.get('scope') != 'global' or address.get('preferred_life_time') == 0:
                continue
            interface = ipaddress.ip_interface(str(address['local']) + '/' + str(address['prefixlen']))
            if any(interface.ip in net and interface.network.subnet_of(net) for net in PRIVATE):
                candidates.append(interface)
    if len(candidates) != 1:
        raise RuntimeError('Waiting for one private IPv4 address on wlan0')
    return candidates[0]


def allow_prefixes(network):
    bits = ((network.prefixlen + 7) // 8) * 8
    pieces = [network] if bits == network.prefixlen else network.subnets(new_prefix=bits)
    prefixes = []
    for subnet in pieces:
        address = str(subnet.network_address)
        prefixes.append(address if bits == 32 else '.'.join(address.split('.')[:bits // 8]) + '.')
    return prefixes


def network():
    data = subprocess.check_output(['/usr/sbin/ip', '-j', '-4', 'addr', 'show', 'dev', 'wlan0'], text=True)
    return select_lan(json.loads(data))


def session_display(session, properties):
    """Only follow the active local X11 login/desktop on the physical seat."""
    if not re.fullmatch(r'[A-Za-z0-9_-]+', session):
        raise RuntimeError('No valid active seat0 session')
    if (properties.get('Seat') != 'seat0' or properties.get('Active') != 'yes'
            or properties.get('Remote') != 'no' or properties.get('Type') != 'x11'
            or properties.get('Class') not in ('user', 'greeter')):
        raise RuntimeError('Active seat0 session is not a supported local X11 session')
    display = properties.get('Display', '')
    if not re.fullmatch(r':(?:0|[1-9][0-9]?)', display):
        raise RuntimeError('Active session has no valid local X display')
    return {'session': session, 'class': properties['Class'], 'display': display,
            'auth': '/var/run/lightdm/root/' + display}


def active_display():
    session = subprocess.check_output(
        ['/usr/bin/loginctl', 'show-seat', 'seat0', '-p', 'ActiveSession', '--value'],
        text=True, timeout=3).strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', session):
        raise RuntimeError('Waiting for an active seat0 session')
    output = subprocess.check_output(
        ['/usr/bin/loginctl', 'show-session', session, '-p', 'Seat', '-p', 'Active',
         '-p', 'Remote', '-p', 'Type', '-p', 'Class', '-p', 'Display'], text=True, timeout=3)
    return session_display(session, dict(line.split('=', 1) for line in output.splitlines() if '=' in line))


def validate_auth(target, *, owner=0):
    path = Path(target['auth'])
    directory = path.parent.stat()
    info = path.lstat()
    if (directory.st_uid != owner or directory.st_mode & 0o022
            or not stat.S_ISREG(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022):
        raise RuntimeError('Active display authentication file is not safely owned')
    return info.st_ino, info.st_mtime_ns


def vnc_command(interface, target):
    return ['/usr/bin/x11vnc', '-norc', '-display', target['display'], '-auth', target['auth'],
            '-listen', str(interface.ip), '-allow', ','.join(allow_prefixes(interface.network)),
            '-noipv6', '-rfbportv6', '-1', '-rfbport', '5900', '-rfbauth', str(PASSWORD),
            '-forever', '-shared']


def stop_child(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=3)
    else:
        child.wait()


class DisplayFollower:
    def __init__(self, *, start=subprocess.Popen, stop=stop_child):
        self.start, self.stop = start, stop
        self.child = self.identity = None

    def update(self, identity, command=None):
        if self.child is not None and (self.child.poll() is not None or identity != self.identity):
            self.stop(self.child)
            self.child = self.identity = None
        if identity is not None and self.child is None:
            self.child = self.start(command)
            self.identity = identity

    def close(self):
        self.update(None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    interface = network()
    allow = allow_prefixes(interface.network)
    if args.check:
        print(json.dumps({'address': str(interface.ip), 'network': str(interface.network),
                          'allowed_prefixes': allow, 'active_display': active_display()}))
        return
    info = PASSWORD.stat()
    if (PASSWORD.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_uid != 0
            or info.st_mode & 0o077 or info.st_size != 8):
        raise RuntimeError('VNC password file must be root-owned, private and valid')
    stopped = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopped.set())
    follower = DisplayFollower()
    last_error = None
    try:
        while not stopped.is_set():
            try:
                interface = network()
                target = active_display()
                identity = (str(interface), target['session'], target['display'], *validate_auth(target))
                follower.update(identity, vnc_command(interface, target))
                last_error = None
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                follower.close()
                if str(error) != last_error:
                    print('VNC waiting: ' + str(error), flush=True)
                    last_error = str(error)
            stopped.wait(1)
    finally:
        follower.close()


if __name__ == '__main__':
    main()
