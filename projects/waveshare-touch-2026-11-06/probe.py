"""Bounded Goodix identity reads. Default preflight never opens an I2C device."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

KERNEL = '7.0.0-g122c2c22d838'
MODULE_SHA = '4ea464546479a779ef7af57a9fc7e3643812e62c34b06d81f24470ac8b41f1e0'
BUS_NODE = 'soc@0/cci@5c1b000/i2c-bus@0'
ADDRESSES = (0x14, 0x5d)
EXPECTED_IDS = ('911', '9110', '9111')
PROTECTED = ('/etc/systemd/system/torque.service', '/etc/systemd/system/torque-display.service',
             '/etc/systemd/system/torque-vnc.service', '/etc/lightdm/lightdm.conf',
             '/boot/efi/loader/loader.conf', '/home/arduino/.config/torque/settings.json')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def discover_bus(devices=Path('/sys/bus/i2c/devices'), tree=Path('/sys/firmware/devicetree/base')):
    target = (tree/BUS_NODE).resolve()
    matches = [int(p.name[4:]) for p in devices.glob('i2c-*')
               if re.fullmatch(r'i2c-[0-9]{1,3}', p.name) and (p/'of_node').is_dir()
               and (p/'of_node').resolve() == target]
    if len(matches) != 1:
        raise RuntimeError('Expected one I2C adapter matching the reviewed CCI device-tree node')
    return matches[0]


def command(bus, address, register, length):
    if type(bus) is not int or not 0 <= bus <= 999 or address not in ADDRESSES:
        raise ValueError('Only the discovered adapter and two reviewed touch addresses are allowed')
    if (register, length) not in ((0x8140, 4), (0x8047, 8)):
        raise ValueError('Only the product ID and short configuration header may be read')
    return ['/usr/sbin/i2ctransfer', '-y', str(bus), f'w2@0x{address:02x}',
            f'0x{register >> 8:02x}', f'0x{register & 255:02x}', f'r{length}']


def transfer(bus, address, register, length):
    result = subprocess.run(command(bus, address, register, length), text=True,
                            capture_output=True, timeout=3)
    if result.returncode:
        return {'ok': False, 'error': result.stderr.strip()[:500]}
    tokens = result.stdout.split()
    if len(tokens) != length or any(not re.fullmatch(r'0x[0-9a-fA-F]{2}', t) for t in tokens):
        raise RuntimeError('Unexpected i2ctransfer response; stopping')
    return {'ok': True, 'bytes': [int(t, 16) for t in tokens]}


def identify(bus, *, read=transfer):
    results = []
    for address in ADDRESSES:
        result = read(bus, address, 0x8140, 4)
        results.append({'address': f'0x{address:02x}', 'product_id_read': result})
        if not result['ok']:
            # Only an address/data NACK permits the one alternative address.
            if not any(t in result.get('error', '').lower() for t in ('no such device or address', 'remote i/o error')):
                break
            continue
        raw = bytes(result['bytes']).rstrip(b'\0')
        if not re.fullmatch(rb'[0-9A-Za-z]{3,4}', raw):
            results[-1]['product_id_valid'] = False
            break
        results[-1]['product_id'] = raw.decode('ascii')
        results[-1]['product_id_valid'] = True
        results[-1]['expected_gt911_family'] = raw.decode('ascii') in EXPECTED_IDS
        if not results[-1]['expected_gt911_family']:
            break
        header = read(bus, address, 0x8047, 8)
        results[-1]['config_header_read'] = header
        if header['ok']:
            b = header['bytes']
            results[-1]['config_summary'] = {
                'version': b[0], 'size_x': b[1] | b[2] << 8,
                'size_y': b[3] | b[4] << 8, 'max_contacts': b[5] & 15}
        break
    return results


def torque_status():
    cmd = ['/usr/local/bin/torque', 'status', '--json']
    if os.geteuid() == 0:
        cmd = ['/usr/sbin/runuser', '-u', 'arduino', '--', *cmd]
    result = subprocess.run(cmd, text=True, capture_output=True, timeout=8, check=True)
    s = json.loads(result.stdout)
    d = s['device']
    return {'release': s['release_id'], 'daemon_epoch': s['epoch'], 'active': s['active'],
            'pending': len(s['pending']), 'maintenance': s.get('maintenance'),
            'owner': d.get('owner'), 'ready': d['ready'], 'mcu_boot_id': d['snapshot']['boot_id']}


def preflight():
    bus = discover_bus()
    tree = Path('/sys/firmware/devicetree/base')
    touch = tree/BUS_NODE/'goodix@14'
    module = Path('/lib/modules')/KERNEL/'kernel/drivers/input/touchscreen/goodix_ts.ko'
    binary = module.read_bytes()
    hashes = {}
    files = [Path(p) for p in PROTECTED]
    files += sorted(Path('/boot/efi/loader/entries').glob('*.conf'))
    files += sorted(Path('/boot/efi/dtb/qcom').glob('*arduino-imola*.dtb*'))
    for p in files:
        try: hashes[str(p)] = digest(p)
        except FileNotFoundError: hashes[str(p)] = 'absent'
        except PermissionError: hashes[str(p)] = 'permission-denied'
    return {'kernel': os.uname().release,
            'linux_boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
            'bus': bus, 'bus_node': BUS_NODE,
            'touch_status': (touch/'status').read_bytes().rstrip(b'\0').decode(),
            'touch_compatible': (touch/'compatible').read_bytes().rstrip(b'\0').decode(),
            'touch_clients_present': [f'{bus}-{a:04x}' for a in ADDRESSES
                                      if (Path('/sys/bus/i2c/devices')/f'{bus}-{a:04x}').exists()],
            'panel_driver': (Path('/sys/bus/i2c/devices')/f'{bus}-0045/driver').resolve().name,
            'goodix_module_sha256': hashlib.sha256(binary).hexdigest(),
            'polling_symbols': {s: s.encode() in binary for s in
                                ('input_setup_polling', 'input_set_poll_interval', 'goodix_ts_work_i2c_poll')},
            'protected_hashes': hashes, 'torque': torque_status(),
            'i2c_accessible': os.access(f'/dev/i2c-{bus}', os.R_OK | os.W_OK)}


def guard(state):
    if state['kernel'] != KERNEL or state['goodix_module_sha256'] != MODULE_SHA:
        raise RuntimeError('Kernel/module differs from the reviewed baseline')
    if state['touch_status'] != 'disabled' or state['touch_compatible'] != 'goodix,gt911':
        raise RuntimeError('Touch configuration changed; review before probing')
    if state['touch_clients_present'] or state['panel_driver'] != 'ws_touchscreen':
        raise RuntimeError('Touch address is reserved or the working panel is not bound')
    s = state['torque']
    if not s['ready'] or s['active'] or s['pending'] or s['maintenance'] or s['owner']:
        raise RuntimeError('Torque is busy or unavailable; no probe performed')
    if not state['i2c_accessible']:
        raise PermissionError('I2C access requires administrator authentication in your own SSH terminal')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--identify', action='store_true', help='At most two product-ID reads and one 8-byte config-header read')
    args = parser.parse_args()
    before = preflight()
    report = {'phase': 'preflight', 'bus_opened': False, 'state': before}
    if args.identify:
        guard(before)
        report['phase'] = 'identity-probe'
        report['bus_opened'] = True
        started = time.monotonic()
        try:
            report['reads'] = identify(before['bus'])
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            report['probe_error'] = type(error).__name__ + ': ' + str(error)[:500]
        report['elapsed_seconds'] = time.monotonic()-started
        after = preflight()
        report['after'] = after
        unchanged = all(before[k] == after[k] for k in
                        ('kernel', 'linux_boot_id', 'bus', 'touch_status', 'touch_clients_present',
                         'panel_driver', 'goodix_module_sha256', 'protected_hashes'))
        unchanged &= all(before['torque'][k] == after['torque'][k] for k in
                         ('release', 'daemon_epoch', 'mcu_boot_id', 'ready'))
        report['baseline_preserved'] = unchanged
        if not unchanged:
            report['phase'] = 'concurrent-state-change-review-required'
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
