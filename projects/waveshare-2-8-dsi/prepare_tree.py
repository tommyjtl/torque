"""Build and inspect separate trial DTBs; never modify live boot files."""
import argparse
import hashlib
import fnmatch
import json
from pathlib import Path
import shlex
import shutil
import struct
import subprocess

from prepare import KERNEL, ROOT, capture, sha256, snapshot


ESP = Path('/boot/efi')
BASE = ESP / 'dtb/qcom/qrb2210-arduino-imola-base.dtb'
CURRENT = ESP / 'dtb/qcom/qrb2210-arduino-imola.dtb'
BASE_HASH = 'a72833de0be6166f9ef96485f62c950891269ad7ba844a6d48fda9d42fcccf9b'
CURRENT_HASH = 'e6c798b76d0be6993ad01b9c383449416e5b9946a0763e893b492db5689fd5c5'
EFI_GUID = '4a67b082-0a4c-41cf-b6c7-440b29bb8c4f'
CCI = '/soc@0/cci@5c1b000'
BUS = CCI + '/i2c-bus@0'
PANEL = BUS + '/panel@45'
TOUCH = BUS + '/goodix@14'
DSI = '/soc@0/display-subsystem@5e00000/dsi@5e94000'
OUT = DSI + '/ports/port@1/endpoint'
IN = PANEL + '/port/endpoint'
ANX = '/soc@0/geniqup@4ac0000/i2c@4a84000/encoder@58'


def efi_text(name):
    p = Path('/sys/firmware/efi/efivars') / (name + '-' + EFI_GUID)
    return p.read_bytes()[4:].decode('utf-16-le').rstrip('\0') if p.exists() else None


def properties(blob):
    """Read FDT properties for an exact, byte-wise offline change audit."""
    data = Path(blob).read_bytes()
    magic, total, structure, strings, _, _, _, _, string_size, structure_size = struct.unpack_from('>10I', data)
    if magic != 0xd00dfeed or total > len(data):
        raise ValueError('Invalid flattened device tree')
    names = data[strings:strings + string_size]
    end = structure + structure_size
    pos, stack, result = structure, [], {}
    while pos < end:
        token, = struct.unpack_from('>I', data, pos)
        pos += 4
        if token == 1:
            stop = data.index(b'\0', pos, end)
            stack.append(data[pos:stop].decode())
            pos = (stop + 4) & ~3
        elif token == 2:
            stack.pop()
        elif token == 3:
            size, offset = struct.unpack_from('>II', data, pos)
            pos += 8
            name = names[offset:names.index(b'\0', offset)].decode()
            node = '/' + '/'.join(part for part in stack if part)
            result[node, name] = data[pos:pos + size]
            pos = (pos + size + 3) & ~3
        elif token == 4:
            continue
        elif token == 9:
            if stack:
                raise ValueError('Unclosed FDT node')
            return result
        else:
            raise ValueError('Unexpected FDT token')
    raise ValueError('Missing FDT end token')


def get(blob, node, prop, kind='s'):
    value = capture('fdtget', '-t', kind, str(blob), node, prop)
    return value if kind == 's' else [int(x, 16) for x in value.split()]


def audit_diff(before, after, allowed):
    old, new = properties(before), properties(after)
    changes = []
    for key in sorted(old.keys() | new.keys()):
        if old.get(key) == new.get(key):
            continue
        if not allowed(*key):
            raise RuntimeError('Unexpected DTB change: ' + str(key))
        changes.append({'node': key[0], 'property': key[1],
                        'before_sha256': hashlib.sha256(old[key]).hexdigest() if key in old else None,
                        'after_sha256': hashlib.sha256(new[key]).hexdigest() if key in new else None})
    return changes


def run(*args):
    result = subprocess.run(args, text=True, capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return result.stderr.splitlines()


def entry(original, title, dtb):
    lines = []
    for line in original.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            lines.append(line)
            continue
        key, _, value = line.partition(' ')
        if key in ('devicetree', 'devicetree-overlay', 'efi'):
            raise RuntimeError('Current boot entry has an unsupported override')
        if key == 'title':
            line = 'title ' + title
        elif key == 'options':
            for option in shlex.split(value):
                if not (option.startswith(('root=UUID=', 'systemd.machine_id=')) or
                        option in ('clk_ignore_unused', 'pd_ignore_unused', 'audit=0',
                                   'deferred_probe_timeout=30')):
                    raise RuntimeError('Review new kernel option before cloning: ' + option.split('=')[0])
        lines.append(line)
    return '\n'.join(lines) + ('\ndevicetree ' + dtb + '\n' if dtb else '\n')


def main():
    before = snapshot()
    arduino_default = json.loads(capture('arduino-app-cli', '--format', 'json',
                                         'properties', 'get', 'default'))['app']['FullPath']
    if before['kernel'] != KERNEL or sha256(BASE) != BASE_HASH or sha256(CURRENT) != CURRENT_HASH:
        raise RuntimeError('Board kernel/base DTB changed; reinspect before building')
    selected = efi_text('LoaderEntrySelected')
    if not selected or Path(selected).name != selected or selected.startswith('torque-dsi-'):
        raise RuntimeError('Build this plan from the original normal boot')
    if efi_text('LoaderEntryOneShot'):
        raise RuntimeError('An existing one-shot boot is pending; preserve it')
    loader = (ESP / 'loader/loader.conf').read_text()
    defaults = [line.split(None, 1)[1] for line in loader.splitlines() if line.startswith('default ')]
    if len(defaults) != 1 or defaults[0] == '@saved' or defaults[0].startswith('torque'):
        raise RuntimeError('Unexpected default selection policy')
    if efi_text('LoaderEntryDefault') is not None:
        raise RuntimeError('An EFI default override needs explicit review')
    selected_path = ESP / 'loader/entries' / selected
    original = selected_path.read_text()
    kernel_artifacts = {}
    for line in original.splitlines():
        fields = line.split(None, 1)
        if len(fields) == 2 and fields[0] in ('linux', 'initrd'):
            path = ESP / fields[1].lstrip('/')
            if not path.resolve().is_relative_to(ESP.resolve()):
                raise RuntimeError('Kernel artifact escapes the EFI system partition')
            kernel_artifacts[str(path)] = sha256(path)
    if len(kernel_artifacts) != 2:
        raise RuntimeError('Expected one existing kernel image and one initrd')
    module = ROOT / 'build/panel-waveshare-dsi.ko'
    compile_receipt = json.loads((ROOT / 'build-result.json').read_text())
    if sha256(module) != compile_receipt['module_sha256']:
        raise RuntimeError('Compiled module checksum changed')
    build = ROOT / 'build'
    warnings = {}
    for source, output in (('waveshare-2-8-unoq.dts', 'panel.dtbo'),
                           ('control-marker.dts', 'control.dtbo')):
        warnings[source] = run('dtc', '-@', '-I', 'dts', '-O', 'dtb',
                               '-o', str(build / output), str(ROOT / source))
    panel = build / 'panel.dtb'
    control = build / 'control.dtb'
    run('fdtoverlay', '-i', str(BASE), '-o', str(panel), str(build / 'panel.dtbo'))
    run('fdtoverlay', '-i', str(CURRENT), '-o', str(control), str(build / 'control.dtbo'))
    scalar = {(CCI, 'status'), (BUS, 'status'), (BUS, 'clock-frequency'),
              (DSI, 'vdda-supply'), (DSI, 'status'),
              (OUT, 'remote-endpoint'), (OUT, 'data-lanes'), (ANX, 'status'),
              ('/chosen', 'torque,dsi-trial')}
    def allowed(node, prop):
        return ((node, prop) in scalar or node == PANEL or node.startswith(PANEL + '/') or
                node == TOUCH or (node == '/__symbols__' and prop in ('ws_panel', 'ws_panel_in')))
    delta = audit_diff(BASE, panel, allowed)
    control_delta = audit_diff(CURRENT, control,
                               lambda n, p: (n, p) == ('/chosen', 'torque,dsi-control'))
    checks = {
        'cci_enabled': get(panel, CCI, 'status') == 'okay',
        'bus_enabled': get(panel, BUS, 'status') == 'okay',
        'bus_100khz': get(panel, BUS, 'clock-frequency', 'x') == [100000],
        'panel_compatible': get(panel, PANEL, 'compatible') == 'waveshare,2.8inch-panel',
        'panel_address': get(panel, PANEL, 'reg', 'x') == [0x45],
        'two_dsi_lanes': get(panel, OUT, 'data-lanes', 'x') == [0, 1],
        'dsi_to_panel': get(panel, OUT, 'remote-endpoint', 'x') == get(panel, IN, 'phandle', 'x'),
        'panel_to_dsi': get(panel, IN, 'remote-endpoint', 'x') == get(panel, OUT, 'phandle', 'x'),
        'usb_dp_bridge_disabled': get(panel, ANX, 'status') == 'disabled',
        'touch_address': get(panel, TOUCH, 'reg', 'x') == [0x14],
        'touch_disabled': get(panel, TOUCH, 'status') == 'disabled',
        'control_only_inert_marker': len(control_delta) == 1,
    }
    if not all(checks.values()):
        raise RuntimeError('DTB acceptance failed: ' + json.dumps(checks))
    trial_id = hashlib.sha256((sha256(panel) + sha256(control) + sha256(module) +
                               sha256(selected_path)).encode()).hexdigest()[:16]
    directory = '/torque-dsi-trial/' + trial_id
    entry_ids = {'control': 'torque-dsi-control-' + trial_id + '.conf',
                 'panel': 'torque-dsi-panel-' + trial_id + '.conf'}
    checks['trial_entries_excluded_from_default'] = all(
        not fnmatch.fnmatchcase(name.casefold(), defaults[0].casefold())
        for name in entry_ids.values())
    if not checks['trial_entries_excluded_from_default']:
        raise RuntimeError('Trial entries would match the normal default boot pattern')
    for kind, title in (('control', 'Torque DSI recovery control'),
                         ('panel', 'Torque Waveshare 2.8 image trial')):
        (build / (kind + '-entry.conf')).write_text(entry(
            original, title, None if kind == 'control' else directory + '/' + kind + '.dtb'))
    checks['control_entry_keeps_firmware_tree'] = not any(
        line.startswith('devicetree') for line in (build / 'control-entry.conf').read_text().splitlines())
    if not checks['control_entry_keeps_firmware_tree']:
        raise RuntimeError('The first recovery rehearsal must keep the firmware-provided tree')
    artifacts = {}
    for name in ('panel.dtb', 'control.dtb', 'panel-waveshare-dsi.ko'):
        artifacts[name] = {'sha256': sha256(build / name),
                           'bytes': (build / name).stat().st_size,
                           'destination': str(ESP) + directory + '/' + name}
    for kind in entry_ids:
        name = kind + '-entry.conf'
        artifacts[name] = {'sha256': sha256(build / name),
                           'bytes': (build / name).stat().st_size,
                           'destination': str(ESP / 'loader/entries' / entry_ids[kind])}
    after = snapshot()
    if (before != after or efi_text('LoaderEntryOneShot') is not None or
            efi_text('LoaderEntryDefault') is not None or
            efi_text('LoaderEntrySelected') != selected or
            any(sha256(Path(p)) != h for p, h in kernel_artifacts.items())):
        raise RuntimeError('Board baseline changed during offline preparation')
    report = {'trial_id': trial_id, 'kernel': KERNEL,
              'original_entry': selected, 'default_pattern': defaults[0],
              'entry_ids': entry_ids, 'directory': str(ESP) + directory,
              'artifacts': artifacts, 'checks': checks, 'panel_changes': delta,
              'control_changes': control_delta, 'dtc_warnings': warnings,
              'kernel_artifacts': kernel_artifacts,
              'arduino_boot_default': arduino_default,
              'baseline': before, 'baseline_unchanged': True,
              'recovery_verified': False, 'activated': False}
    (build / 'tree-plan.json').write_text(json.dumps(report, indent=2) + '\n')
    recovery = build / 'recovery-baseline'
    recovery.mkdir(exist_ok=True)
    for path in (BASE, CURRENT, selected_path, ESP / 'loader/loader.conf'):
        shutil.copy2(path, recovery / path.name)
    print(json.dumps({'result': 'OFFLINE_TREES_VALIDATED', 'trial_id': trial_id,
                      'checks': checks, 'baseline_unchanged': True,
                      'recovery_verified': False, 'activated': False}), flush=True)


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    main()
