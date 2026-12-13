"""Prepare and inspect a CAMERA0 test; activation is an explicit root operation.

No Arduino app, MCU program, service, package or persistent boot default is changed.
The U-Boot store codec follows the recovery adapter already rehearsed on this board.
Unknown EFI records remain opaque and are never printed or saved in the workspace.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import uuid
import zlib


ROOT = Path(__file__).resolve().parent
ESP = Path('/boot/efi')
STATE = Path('/var/lib/torque-camera-trial')
KERNEL = '7.0.0-g122c2c22d838'
ORIGINAL_ENTRY = 'torque-display.conf'
BASE = ESP / 'torque-display/waveshare-2-8.dtb'
OVERLAY = ESP / 'dtb/qcom/qrb2210-arduino-imola-carrier-media-camera-imx219-csi0-2lanes.dtbo'
CORE_OVERLAY = ESP / 'dtb/qcom/qrb2210-arduino-imola-carrier-media.dtbo'
GUID = '4a67b082-0a4c-41cf-b6c7-440b29bb8c4f'
STORE = ESP / 'ubootefi.var'
STORE_MAGIC = 0x0161566966456255
SENSOR = '/soc@0/cci@5c1b000/i2c-bus@0/sensor@10'
ENDPOINT = SENSOR + '/port/endpoint'
CSI_ENDPOINT = '/soc@0/camss@5c11000/ports/port@0/endpoint'
CAMSS = '/soc@0/camss@5c11000'
NEW_NODES = {
    '/cam-pwr-csi0', '/cam-pwr-csi1', '/clocks/cam-clk', CSI_ENDPOINT,
    '/soc@0/cci@5c1b000/i2c-bus@0/gpio@26', SENSOR, SENSOR + '/port', ENDPOINT,
}
SERVICES = ('torque.service', 'torque-display.service', 'torque-touch.service',
            'torque-vnc.service', 'lightdm.service')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def command(*args, timeout=30):
    r = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-1500:] or f'{args[0]} failed ({r.returncode})')
    return r.stdout


def user_command(*args):
    if os.geteuid() == 0:
        return command('/usr/sbin/runuser', '-u', 'arduino', '--', *args)
    return command(*args)


def boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def efi(name):
    p = Path('/sys/firmware/efi/efivars') / (name + '-' + GUID)
    if not p.exists():
        return None
    return p.read_bytes()[4:].decode('utf-16-le').rstrip('\0')


def fdt_tree(data):
    """Read node/property bytes for comparison; never edit or normalize an FDT."""
    if len(data) < 40:
        raise RuntimeError('Truncated FDT header')
    h = struct.unpack_from('>10I', data)
    if h[0] != 0xD00DFEED or h[1] != len(data) or h[5] != 17:
        raise RuntimeError('Unexpected FDT header/version')
    if h[2] + h[9] > len(data) or h[3] + h[8] > len(data):
        raise RuntimeError('FDT block outside file')
    s, strings = data[h[2]:h[2] + h[9]], data[h[3]:h[3] + h[8]]
    i, stack, out = 0, [], {}
    try:
        while i + 4 <= len(s):
            token = struct.unpack_from('>I', s, i)[0]
            i += 4
            if token == 1:
                end = s.index(b'\0', i)
                name = s[i:end].decode('ascii')
                i = (end + 4) & ~3
                if (not stack and name) or '/' in name:
                    raise RuntimeError('Unexpected FDT node name')
                stack.append(name)
                path = '/' + '/'.join(stack[1:])
                if path in out:
                    raise RuntimeError('Duplicate FDT node')
                out[path] = {}
            elif token == 2:
                stack.pop()
            elif token == 3:
                n, offset = struct.unpack_from('>II', s, i)
                i += 8
                end = strings.index(b'\0', offset)
                key = strings[offset:end].decode('ascii')
                path = '/' + '/'.join(stack[1:])
                if not stack or i + n > len(s) or key in out[path]:
                    raise RuntimeError('Invalid FDT property')
                out[path][key] = s[i:i + n]
                i = (i + n + 3) & ~3
            elif token == 4:
                pass
            elif token == 9:
                if stack or '/' not in out:
                    raise RuntimeError('Unbalanced FDT nodes')
                return out
            else:
                raise RuntimeError('Unknown FDT structure token')
    except (ValueError, IndexError, UnicodeError, struct.error) as error:
        raise RuntimeError('Malformed FDT structure') from error
    raise RuntimeError('FDT end token missing')


def review_trees(base, candidate):
    old, new = fdt_tree(base), fdt_tree(candidate)
    host = dict(old[CAMSS])
    host['status'] = b'okay\0'
    for key, symbol in [('vdda-csiphy-1p2-supply', 'pm4125_l5'),
                        ('vdda-pll-1p8-supply', 'pm4125_l13')]:
        node = old['/__symbols__'][symbol].rstrip(b'\0').decode('ascii')
        handle = old[node].get('phandle', b'')
        if len(handle) != 4 or handle == b'\0' * 4:
            raise RuntimeError('Camera supply has no valid phandle')
        host[key] = handle
    for node, props in old.items():
        expected = host if node == CAMSS else props
        if new.get(node) != expected:
            raise RuntimeError('An existing node/property changed: ' + node)
    added = set(new) - set(old)
    if added != NEW_NODES:
        raise RuntimeError('Camera overlay added an unexpected set of nodes')
    if new[SENSOR].get('compatible') != b'sony,imx219\0' or new[SENSOR].get('status') != b'okay\0':
        raise RuntimeError('Expected enabled IMX219 sensor missing')
    if new[ENDPOINT].get('data-lanes') != struct.pack('>II', 1, 2):
        raise RuntimeError('CAMERA0 must use two data lanes')
    for a, b in [(ENDPOINT, CSI_ENDPOINT), (CSI_ENDPOINT, ENDPOINT)]:
        handle = new[b].get('phandle', b'')
        if len(handle) != 4 or handle == b'\0' * 4 or new[a].get('remote-endpoint') != handle:
            raise RuntimeError('Camera graph is not reciprocal')
    if new[ENDPOINT]['phandle'] == new[CSI_ENDPOINT]['phandle']:
        raise RuntimeError('Camera endpoints share a phandle')
    for node in old:
        if 'status' in new[node] and node in ('/soc@0/camss@5c11000',
                '/soc@0/cci@5c1b000', '/soc@0/cci@5c1b000/i2c-bus@0'):
            if new[node]['status'] != b'okay\0':
                raise RuntimeError('Camera ancestor is not enabled: ' + node)
    return {'all_non_camera_host_nodes_and_properties_unchanged': True,
            'camera_host_changes': ['status: disabled -> okay',
                                    'vdda-csiphy-1p2-supply: pm4125_l5',
                                    'vdda-pll-1p8-supply: pm4125_l13'],
            'added_nodes': sorted(added), 'sensor': 'sony,imx219', 'data_lanes': [1, 2],
            'reciprocal_camera_graph': True}


def store_records(data):
    """Validate U-Boot v1; retain every pre-existing record byte verbatim."""
    if not 24 <= len(data) <= 65536:
        raise RuntimeError('Unsupported U-Boot store size')
    reserved, magic, size, checksum = struct.unpack_from('<QQII', data)
    if reserved or magic != STORE_MAGIC or size != len(data) or checksum != zlib.crc32(data[24:]):
        raise RuntimeError('Invalid U-Boot store header/checksum')
    records, seen, pos = [], set(), 24
    while pos < size:
        start = pos
        if pos + 32 > size:
            raise RuntimeError('Truncated EFI record')
        n, attrs, timestamp, vendor = struct.unpack_from('<IIQ16s', data, pos)
        pos += 32
        name_start = pos
        while pos + 2 <= size and data[pos:pos + 2] != b'\0\0':
            pos += 2
        if pos + 2 > size:
            raise RuntimeError('Unterminated EFI variable name')
        try:
            name = data[name_start:pos].decode('utf-16-le')
        except UnicodeError as error:
            raise RuntimeError('Invalid EFI variable name') from error
        pos += 2
        end_value = pos + n
        end = (end_value + 7) & ~7
        vendor = str(uuid.UUID(bytes_le=vendor))
        key = vendor, name
        if not name or key in seen or end > size:
            raise RuntimeError('Invalid/duplicate EFI record')
        seen.add(key)
        records.append({'guid': vendor, 'name': name, 'value': data[pos:end_value],
                        'attrs': attrs, 'timestamp': timestamp, 'raw': data[start:end]})
        pos = end
    return records


def stored(data, name):
    for r in store_records(data):
        if (r['guid'], r['name']) == (GUID, name):
            v = r['value']
            if len(v) % 2 or not v.endswith(b'\0\0'):
                raise RuntimeError('Invalid boot-selection value')
            return v.decode('utf-16-le').rstrip('\0')
    return None


def trial_entry_id(value):
    entry = 'torque-camera0-' + value + '.conf'
    if not re.fullmatch(r'torque-camera0-[0-9a-f]{16}\.conf', entry):
        raise RuntimeError('Invalid camera trial identity')
    return entry


def change_selection(data, entry, remove=False):
    if not re.fullmatch(r'torque-camera0-[0-9a-f]{16}\.conf', entry):
        raise RuntimeError('Only a camera trial selection may be changed')
    records = store_records(data)
    current = stored(data, 'LoaderEntryOneShot')
    if stored(data, 'LoaderEntryDefault') is not None:
        raise RuntimeError('Preserve the existing EFI default override')
    if remove:
        if current != entry:
            raise RuntimeError('Only this trial selection may be removed')
        payload = b''.join(r['raw'] for r in records
                           if (r['guid'], r['name']) != (GUID, 'LoaderEntryOneShot'))
    else:
        if current is not None:
            raise RuntimeError('Preserve the pending one-shot selection')
        value = (entry + '\0').encode('utf-16-le')
        body = 'LoaderEntryOneShot\0'.encode('utf-16-le') + value
        body += b'\0' * (-len(body) % 8)
        record = struct.pack('<IIQ16s', len(value), 7, 0, uuid.UUID(GUID).bytes_le) + body
        payload = data[24:] + record
    result = struct.pack('<QQII', 0, STORE_MAGIC, len(payload) + 24, zlib.crc32(payload)) + payload
    after = store_records(result)
    expected = [r['raw'] for r in records if (r['guid'], r['name']) != (GUID, 'LoaderEntryOneShot')]
    actual = [r['raw'] for r in after if (r['guid'], r['name']) != (GUID, 'LoaderEntryOneShot')]
    if actual != expected or stored(result, 'LoaderEntryOneShot') != (None if remove else entry):
        raise RuntimeError('EFI selection update did not preserve other records')
    return result


def write_new(path, data, mode=0o644):
    if path.is_symlink():
        raise RuntimeError('Refusing a symlink destination: ' + str(path))
    if path.exists():
        if path.read_bytes() != data:
            raise RuntimeError('Refusing to overwrite an existing file: ' + str(path))
        return
    with path.open('xb') as f:
        if not path.is_relative_to(ESP):
            os.fchmod(f.fileno(), mode)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def atomic_json(path, value):
    payload = (json.dumps(value, indent=2) + '\n').encode()
    temp = path.with_name(path.name + '.new')
    write_new(temp, payload)
    temp.replace(path)
    os.sync()


def replace_store(before, after):
    if STORE.is_symlink() or STORE.stat().st_uid != 0 or STORE.read_bytes() != before:
        raise RuntimeError('EFI store changed or is not root owned')
    temp = STORE.with_name('ubootefi.var.torque-camera-new')
    write_new(temp, after, 0o600)
    if STORE.read_bytes() != before:
        temp.unlink()
        raise RuntimeError('EFI store changed before selection; original preserved')
    temp.replace(STORE)
    os.sync()
    if STORE.read_bytes() != after:
        raise RuntimeError('EFI store write verification failed')


def safe_esp_path(value):
    if not value.startswith('/') or '..' in Path(value).parts:
        raise RuntimeError('Invalid ESP-relative path')
    p = ESP / value.lstrip('/')
    if p.is_symlink() or not p.resolve().is_relative_to(ESP.resolve()):
        raise RuntimeError('ESP artifact escapes its filesystem')
    return p


def entry_fields(text):
    out = {}
    for line in text.splitlines():
        if line.strip() and not line.lstrip().startswith('#'):
            key, _, value = line.partition(' ')
            if key in ('linux', 'initrd', 'devicetree', 'title'):
                if key in out:
                    raise RuntimeError('Duplicate boot entry field: ' + key)
                out[key] = value.strip()
    if set(out) != {'linux', 'initrd', 'devicetree', 'title'}:
        raise RuntimeError('Incomplete boot entry')
    return out


def make_entry(text, trial):
    fields = entry_fields(text)
    if safe_esp_path(fields['devicetree']) != BASE:
        raise RuntimeError('Normal entry does not use the expected display tree')
    lines = []
    for line in text.splitlines():
        if line.startswith('title '):
            line = 'title Torque display + CAMERA0 IMX219 (one-boot test)'
        elif line.startswith('devicetree '):
            line = f'devicetree /torque-camera0/{trial}/display-camera0.dtb'
        lines.append(line)
    result = '\n'.join(lines) + '\n'
    # Only the title and DT path may differ; kernel/initrd/options remain exact.
    a = [x for x in text.splitlines() if not x.startswith(('title ', 'devicetree '))]
    b = [x for x in result.splitlines() if not x.startswith(('title ', 'devicetree '))]
    if a != b:
        raise RuntimeError('Unexpected change to boot entry')
    return result.encode()


def runtime():
    v = json.loads(user_command('/usr/local/bin/torque', 'status', '--json'))
    device = v.get('device', {})
    return {'release': v.get('release_id'), 'epoch': v.get('epoch'),
            'active': v.get('active'), 'pending': bool(v.get('pending')),
            'maintenance': v.get('maintenance'), 'owner': device.get('owner'),
            'ready': device.get('ready'), 'mcu_boot_id': device.get('snapshot', {}).get('boot_id')}


def idle_ready():
    r = runtime()
    if r['active'] or r['pending'] or r['maintenance'] or r['owner'] is not None or not r['ready']:
        raise RuntimeError('Torque is busy, owned or unready; no reboot')
    app = json.loads(user_command('/usr/bin/arduino-app-cli', '--format', 'json',
                                  'properties', 'get', 'default'))
    if app['app']['FullPath'] != '/var/lib/torque/device/uno-q/controller':
        raise RuntimeError('Arduino boot default differs; no reboot')
    return r


def selection_clear():
    if efi('LoaderEntryOneShot') is not None or efi('LoaderEntryDefault') is not None:
        raise RuntimeError('Preserve the existing runtime boot selection')
    data = STORE.read_bytes()
    if stored(data, 'LoaderEntryOneShot') is not None or stored(data, 'LoaderEntryDefault') is not None:
        raise RuntimeError('Preserve the existing stored boot selection')
    return data


def baseline_paths():
    entry = ESP / 'loader/entries' / ORIGINAL_ENTRY
    fields = entry_fields(entry.read_text())
    paths = [BASE, OVERLAY, CORE_OVERLAY, entry, ESP / 'loader/loader.conf',
             safe_esp_path(fields['linux']), safe_esp_path(fields['initrd']),
             Path('/home/arduino/.config/torque/settings.json')]
    paths += [Path('/etc/systemd/system') / s for s in SERVICES[:-1]]
    paths += [Path('/etc/lightdm/lightdm.conf'),
              Path('/usr/local/libexec/torque-display-start.py')]
    return paths


def hashes(paths):
    return {str(p): sha(p.read_bytes()) for p in paths}


def verify_baseline(plan):
    allowed = {str(p) for p in baseline_paths()}
    if set(plan['baseline']) != allowed:
        raise RuntimeError('Manifest baseline paths differ from the reviewed set')
    if hashes([Path(p) for p in plan['baseline']]) != plan['baseline']:
        raise RuntimeError('Working boot/service/settings baseline changed')
    defaults = [l.split(None, 1)[1] for l in (ESP / 'loader/loader.conf').read_text().splitlines()
                if l.startswith('default ')]
    if defaults != [ORIGINAL_ENTRY]:
        raise RuntimeError('Normal boot default must remain torque-display.conf')
    if os.uname().release != KERNEL:
        raise RuntimeError('Kernel changed; this test is pinned to the prepared kernel')


def prepare():
    if os.geteuid() == 0:
        raise RuntimeError('Preparation must run as the ordinary arduino account')
    if os.uname().release != KERNEL or efi('LoaderEntrySelected') != ORIGINAL_ENTRY:
        raise RuntimeError('Preparation requires the normal working display boot')
    store = selection_clear()
    paths = baseline_paths()
    before = hashes(paths)
    command('/usr/sbin/modinfo', 'imx219')
    command('/usr/sbin/modinfo', 'qcom-camss')
    for service in SERVICES:
        if command('/usr/bin/systemctl', 'is-active', service).strip() != 'active':
            raise RuntimeError('Service is inactive: ' + service)
    source = Path(__file__).read_bytes()
    host_source = (ROOT / 'camera-host.dts').read_bytes()
    # Verify the three host properties against the installed vendor overlay.
    core = fdt_tree(CORE_OVERLAY.read_bytes())
    if core['/fragment@2/__overlay__'] != {
            'status': b'okay\0', 'vdda-csiphy-1p2-supply': b'\xff' * 4,
            'vdda-pll-1p8-supply': b'\xff' * 4}:
        raise RuntimeError('Vendor camera-host fragment changed; review it again')
    for label, expected in {
            'camss': b'/fragment@2:target:0\0',
            'pm4125_l5': b'/fragment@2/__overlay__:vdda-csiphy-1p2-supply:0\0',
            'pm4125_l13': b'/fragment@2/__overlay__:vdda-pll-1p8-supply:0\0'}.items():
        if core['/__fixups__'].get(label) != expected:
            raise RuntimeError('Vendor camera-host supply/target fixup changed')
    with tempfile.TemporaryDirectory(prefix='torque-camera-prepare-') as td:
        host_overlay = Path(td) / 'camera-host.dtbo'
        command('/usr/bin/dtc', '-@', '-I', 'dts', '-O', 'dtb', '-o',
                str(host_overlay), str(ROOT / 'camera-host.dts'))
        host_binary = host_overlay.read_bytes()
        merged = Path(td) / 'candidate.dtb'
        command('/usr/bin/fdtoverlay', '-i', str(BASE), '-o', str(merged),
                str(host_overlay), str(OVERLAY))
        candidate = merged.read_bytes()
    review = review_trees(BASE.read_bytes(), candidate)
    identity = sha(source + host_source + candidate + boot_id().encode() + uuid.uuid4().bytes +
                   json.dumps(before, sort_keys=True).encode())[:16]
    entry = make_entry((ESP / 'loader/entries' / ORIGINAL_ENTRY).read_text(), identity)
    plan = {'trial_id': identity, 'entry_id': trial_entry_id(identity), 'kernel': KERNEL,
            'prepared_boot_id': boot_id(), 'baseline': before, 'store_before_sha256': sha(store),
            'files': {'trial.py': sha(source), 'display-camera0.dtb': sha(candidate),
                      'camera-host.dts': sha(host_source), 'camera-host.dtbo': sha(host_binary),
                      'camera-test.conf': sha(entry)}, 'tree_review': review}
    verify_baseline(plan)
    if hashes(paths) != before or STORE.read_bytes() != store:
        raise RuntimeError('Baseline changed during preparation')
    bundle = ROOT / 'bundle' / identity
    bundle.mkdir(parents=True, exist_ok=True)
    for name, data in [('trial.py', source), ('display-camera0.dtb', candidate),
                       ('camera-host.dts', host_source), ('camera-host.dtbo', host_binary),
                       ('camera-test.conf', entry)]:
        write_new(bundle / name, data)
    write_new(bundle / 'manifest.json', (json.dumps(plan, indent=2) + '\n').encode())
    print(json.dumps({'prepared': True, 'bundle': str(bundle), 'trial_id': identity,
                      'manifest_sha256': sha((bundle / 'manifest.json').read_bytes()),
                      'tree_review': review, 'normal_boot_unchanged': True,
                      'runtime': runtime()}, indent=2))


def load_plan(expected=None):
    p = ROOT / 'manifest.json'
    if not p.exists():
        raise RuntimeError('Run the helper from a prepared bundle, not the source directory')
    data = p.read_bytes()
    if expected is not None and sha(data) != expected:
        raise RuntimeError('Prepared manifest hash differs from the reviewed command')
    plan = json.loads(data)
    if plan['kernel'] != KERNEL or plan['entry_id'] != trial_entry_id(plan['trial_id']):
        raise RuntimeError('Unexpected trial identity/kernel')
    if set(plan['files']) != {'trial.py', 'display-camera0.dtb', 'camera-test.conf',
                             'camera-host.dts', 'camera-host.dtbo'}:
        raise RuntimeError('Unexpected bundle contents')
    for name, digest in plan['files'].items():
        p = ROOT / name
        if p.is_symlink() or sha(p.read_bytes()) != digest:
            raise RuntimeError('Prepared artifact changed: ' + name)
    review_trees(BASE.read_bytes(), (ROOT / 'display-camera0.dtb').read_bytes())
    expected_entry = make_entry((ESP / 'loader/entries' / ORIGINAL_ENTRY).read_text(), plan['trial_id'])
    if (ROOT / 'camera-test.conf').read_bytes() != expected_entry:
        raise RuntimeError('Camera boot entry differs from reviewed construction')
    return plan


def root_directory(path, mode=0o755):
    if path.is_symlink():
        raise RuntimeError('Refusing symlink directory')
    path.mkdir(mode=mode, parents=True, exist_ok=True)
    st = path.stat()
    if st.st_uid != 0 or st.st_mode & 0o022 or (mode == 0o700 and st.st_mode & 0o077):
        raise RuntimeError('Directory is not root protected: ' + str(path))


def install_and_boot(expected):
    if os.geteuid() != 0 or not expected:
        raise RuntimeError('Administrator privileges and --expect-plan SHA256 are required')
    plan = load_plan(expected)
    verify_baseline(plan)
    if boot_id() != plan['prepared_boot_id'] or efi('LoaderEntrySelected') != ORIGINAL_ENTRY:
        raise RuntimeError('The board rebooted since preparation; prepare a fresh plan')
    before = selection_clear()
    if sha(before) != plan['store_before_sha256']:
        raise RuntimeError('EFI store changed since preparation; preserve it')
    r = idle_ready()
    for service in SERVICES:
        command('/usr/bin/systemctl', 'is-active', service)
    directory = STATE / plan['trial_id']
    root_directory(STATE)
    root_directory(directory)
    receipt_path = directory / 'receipt.json'
    if receipt_path.exists():
        raise RuntimeError('Trial already recorded; inspect it instead of repeating activation')
    for name in ['manifest.json', *plan['files']]:
        write_new(directory / name, (ROOT / name).read_bytes(), 0o444)
    private = directory / 'private'
    root_directory(private, 0o700)
    write_new(private / 'ubootefi-before.var', before, 0o600)
    target = ESP / 'torque-camera0' / plan['trial_id']
    root_directory(target)
    write_new(target / 'display-camera0.dtb', (ROOT / 'display-camera0.dtb').read_bytes())
    entry_path = ESP / 'loader/entries' / plan['entry_id']
    write_new(entry_path, (ROOT / 'camera-test.conf').read_bytes())
    receipt = {'phase': 'STAGED', 'trial_id': plan['trial_id'], 'before_boot_id': boot_id(),
               'runtime_before': r, 'entry_id': plan['entry_id'],
               'normal_default': ORIGINAL_ENTRY, 'store_before_sha256': sha(before)}
    atomic_json(receipt_path, receipt)
    verify_baseline(plan)
    idle_ready()
    selection_clear()
    after = change_selection(before, plan['entry_id'])
    receipt.update(phase='ARMING', store_armed_sha256=sha(after))
    atomic_json(receipt_path, receipt)
    replace_store(before, after)
    receipt['phase'] = 'ARMED'
    atomic_json(receipt_path, receipt)
    try:
        verify_baseline(plan)
        idle_ready()
        if STORE.read_bytes() != after or efi('LoaderEntryOneShot') is not None:
            raise RuntimeError('Selection changed after arming')
    except Exception:
        if STORE.read_bytes() == after:
            replace_store(after, change_selection(after, plan['entry_id'], remove=True))
            receipt['phase'] = 'CANCELLED_BEFORE_REBOOT'
            atomic_json(receipt_path, receipt)
        raise
    print(json.dumps({'trial': plan['trial_id'], 'phase': 'ARMED',
                      'rebooting': True, 'normal_default_unchanged': True,
                      'recovery': 'A subsequent power cycle uses torque-display.conf.'}), flush=True)
    try:
        command('/usr/bin/systemctl', '--no-wall', 'reboot')
    except Exception:
        if STORE.read_bytes() == after:
            replace_store(after, change_selection(after, plan['entry_id'], remove=True))
            receipt['phase'] = 'REBOOT_REQUEST_FAILED_CANCELLED'
            atomic_json(receipt_path, receipt)
        raise


def inspect():
    if not (ROOT / 'manifest.json').exists():
        print(json.dumps({'source_only': True, 'next': 'Use --prepare as arduino; no changes made.'}))
        return
    plan = load_plan()
    problems = []
    try:
        verify_baseline(plan)
    except RuntimeError as error:
        problems.append(str(error))
    selected = efi('LoaderEntrySelected')
    try:
        store = STORE.read_bytes()
        pending = stored(store, 'LoaderEntryOneShot')
        default = stored(store, 'LoaderEntryDefault')
    except PermissionError:
        pending = default = 'unreadable'
    r = {'trial_id': plan['trial_id'], 'boot_id': boot_id(), 'selected_entry': selected,
         'camera_trial_boot': selected == plan['entry_id'] and boot_id() != plan['prepared_boot_id'],
         'stored_one_shot': pending, 'runtime_one_shot': efi('LoaderEntryOneShot'),
         'stored_default_override': default, 'baseline_problems': problems,
         'services': {}, 'camera_nodes': [], 'bound_imx219': []}
    for service in SERVICES:
        v = subprocess.run(['/usr/bin/systemctl', 'is-active', service], text=True, capture_output=True)
        r['services'][service] = v.stdout.strip()
    for p in Path('/sys/firmware/devicetree/base').rglob('sensor@*'):
        if p.is_dir():
            r['camera_nodes'].append(str(p.relative_to('/sys/firmware/devicetree/base')))
    d = Path('/sys/bus/i2c/drivers/imx219')
    if d.exists():
        r['bound_imx219'] = [p.name for p in d.glob('*-*') if p.is_symlink()]
    for key, args in [('cameras', ['/usr/bin/cam', '-l']),
                      ('video_devices', ['/usr/bin/v4l2-ctl', '--list-devices'])]:
        v = subprocess.run(args, text=True, capture_output=True, timeout=20)
        r[key] = {'rc': v.returncode, 'stdout': v.stdout[-7000:], 'stderr': v.stderr[-2000:]}
    r['runtime'] = runtime()
    receipt = STATE / plan['trial_id'] / 'receipt.json'
    r['receipt'] = json.loads(receipt.read_text()) if receipt.exists() else None
    print(json.dumps(r, indent=2))


def return_to_normal():
    if os.geteuid() != 0:
        raise RuntimeError('Administrator privileges are required to return/reboot')
    plan = load_plan()
    verify_baseline(plan)
    directory = STATE / plan['trial_id']
    if ROOT != directory or ROOT.stat().st_uid != 0 or ROOT.stat().st_mode & 0o022:
        raise RuntimeError('Return must use the protected installed helper')
    receipt_path = directory / 'receipt.json'
    receipt = json.loads(receipt_path.read_text())
    if receipt['phase'] != 'ARMED' or efi('LoaderEntrySelected') != plan['entry_id']:
        raise RuntimeError('Not in the recorded camera trial boot; no reboot')
    if boot_id() == receipt['before_boot_id']:
        raise RuntimeError('Camera trial has not booted')
    selection_clear()
    idle_ready()
    receipt.update(phase='RETURN_REQUESTED', camera_boot_id=boot_id())
    atomic_json(receipt_path, receipt)
    print('Returning to the unchanged normal display boot.', flush=True)
    try:
        command('/usr/bin/systemctl', '--no-wall', 'reboot')
    except Exception:
        receipt['phase'] = 'ARMED'
        receipt['return_request_failed'] = True
        atomic_json(receipt_path, receipt)
        raise


def cancel():
    if os.geteuid() != 0:
        raise RuntimeError('Administrator privileges are required to cancel')
    plan = load_plan()
    directory = STATE / plan['trial_id']
    if ROOT != directory or ROOT.stat().st_uid != 0 or ROOT.stat().st_mode & 0o022:
        raise RuntimeError('Cancellation must use the protected installed helper')
    before = STORE.read_bytes()
    current = stored(before, 'LoaderEntryOneShot')
    if efi('LoaderEntryOneShot') is not None:
        raise RuntimeError('Runtime one-shot exists; preserve it')
    if current == plan['entry_id']:
        replace_store(before, change_selection(before, plan['entry_id'], remove=True))
    elif current is not None:
        raise RuntimeError('Foreign pending selection; preserve it')
    receipt_path = directory / 'receipt.json'
    receipt = json.loads(receipt_path.read_text())
    receipt['phase'] = 'CANCELLED'
    atomic_json(receipt_path, receipt)
    print('This trial has no pending stored selection. Normal default is unchanged; no reboot performed.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group()
    g.add_argument('--prepare', action='store_true')
    g.add_argument('--install-and-boot', action='store_true')
    g.add_argument('--return-to-normal', action='store_true')
    g.add_argument('--cancel', action='store_true')
    p.add_argument('--expect-plan', help='Reviewed manifest SHA256; required for activation')
    args = p.parse_args()
    try:
        if args.prepare:
            prepare()
        elif args.install_and_boot:
            install_and_boot(args.expect_plan)
        elif args.return_to_normal:
            return_to_normal()
        elif args.cancel:
            cancel()
        else:
            inspect()
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        p.exit(1, 'Camera trial stopped: ' + str(error) + '\n')


if __name__ == '__main__':
    main()
