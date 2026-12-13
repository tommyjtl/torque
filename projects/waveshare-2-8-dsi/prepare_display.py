"""Prepare a display boot from the proven recovery baseline; no activation."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from prepare import ROOT, KERNEL, capture, sha256, snapshot
from prepare_tree import (BASE, BASE_HASH, CURRENT, CURRENT_HASH, ESP, CCI, BUS,
                          PANEL, TOUCH, DSI, OUT, IN, ANX, audit_diff, entry, get,
                          properties, run)


TRIAL_ID = 'fb529266fba1a25a'
DIRECTORY = ESP / 'torque-dsi-trial' / TRIAL_ID
PANEL_ID = 'torque-dsi-panel-' + TRIAL_ID + '.conf'
MEMORY = '/memory@40000000'
SYS_TREE = Path('/sys/firmware/devicetree/base')


def main():
    before = snapshot()
    proof = json.loads(capture('python3', '-I', str(DIRECTORY / 'boot_trial-file-store.py'), 'inspect'))
    if proof['state'] != 'RECOVERY_REHEARSAL_PASSED':
        raise RuntimeError('The actual recovery rehearsal has not passed')
    if (before['kernel'] != KERNEL or sha256(BASE) != BASE_HASH or sha256(CURRENT) != CURRENT_HASH
            or before['active'] or before['device_owner'] is not None or not before['device_ready']):
        raise RuntimeError('Normal idle/ready baseline changed')
    prior = json.loads((DIRECTORY / 'frozen-plan.json').read_text())
    original = (ESP / 'loader/entries' / prior['original_entry']).read_text()
    if proof['selected_entry'] != prior['original_entry']:
        raise RuntimeError('Not in the original working boot')
    # Audit firmware fixups without reading /chosen values or copying boot seeds.
    published = properties(CURRENT)
    differences = []
    for (node, prop), data in published.items():
        if node == '/chosen' or 'seed' in prop.lower():
            continue
        path = SYS_TREE / node.lstrip('/') / prop
        if not path.is_file() or path.read_bytes() != data:
            differences.append((node, prop))
    if differences != [(MEMORY, 'reg')]:
        raise RuntimeError('Unexpected firmware fixups; review before preparing a static DTB')
    memory_nodes = sorted(p.name for p in SYS_TREE.iterdir() if p.name.startswith('memory@'))
    if memory_nodes != [MEMORY.lstrip('/')]:
        raise RuntimeError('Unexpected live memory node topology')
    memory = (SYS_TREE / MEMORY.lstrip('/') / 'reg').read_bytes()
    if not memory or len(memory) % 16 or len(memory) > 128:
        raise RuntimeError('Unsupported firmware memory geometry')
    banks = [struct.unpack_from('>QQ', memory, offset) for offset in range(0, len(memory), 16)]
    if any(size == 0 or start + size > 2**64 for start, size in banks):
        raise RuntimeError('Invalid firmware memory bank')
    ordered = sorted(banks)
    if any(a + size > b for (a, size), (b, _) in zip(ordered, ordered[1:])):
        raise RuntimeError('Overlapping firmware memory banks')
    build = ROOT / 'build'
    warnings = run('dtc', '-@', '-I', 'dts', '-O', 'dtb', '-o', str(build / 'display.dtbo'),
                   str(ROOT / 'waveshare-2-8-unoq.dts'))
    if warnings:
        raise RuntimeError('Display overlay compiler warnings require review')
    output = build / 'display.dtb'
    run('fdtoverlay', '-i', str(BASE), '-o', str(output), str(build / 'display.dtbo'))
    words = [hex(value) for value in struct.unpack('>' + 'I' * (len(memory) // 4), memory)]
    run('fdtput', '-t', 'x', str(output), MEMORY, 'reg', *words)
    allowed = {(item['node'], item['property']) for item in prior['panel_changes']}
    allowed.add((MEMORY, 'reg'))
    changes = audit_diff(BASE, output, lambda node, prop: (node, prop) in allowed)
    checks = {
        'recovery_rehearsal_observed': proof['state'] == 'RECOVERY_REHEARSAL_PASSED',
        'firmware_memory_preserved': properties(output)[MEMORY, 'reg'] == memory,
        'cci_enabled': get(output, CCI, 'status') == 'okay',
        'bus_enabled_100khz': get(output, BUS, 'status') == 'okay' and get(output, BUS, 'clock-frequency', 'x') == [100000],
        'panel_compatible': get(output, PANEL, 'compatible') == 'waveshare,2.8inch-panel',
        'panel_address': get(output, PANEL, 'reg', 'x') == [0x45],
        'two_dsi_lanes': get(output, OUT, 'data-lanes', 'x') == [0, 1],
        'dsi_to_panel': get(output, OUT, 'remote-endpoint', 'x') == get(output, IN, 'phandle', 'x'),
        'panel_to_dsi': get(output, IN, 'remote-endpoint', 'x') == get(output, OUT, 'phandle', 'x'),
        'usb_dp_bridge_disabled': get(output, ANX, 'status') == 'disabled',
        'touch_disabled': get(output, TOUCH, 'status') == 'disabled',
        'trial_marker': get(output, '/chosen', 'torque,dsi-trial') == 'waveshare-2-8-image-v1',
    }
    if not all(checks.values()):
        raise RuntimeError('Display tree checks failed')
    draft = build / 'display-entry.conf'
    draft.write_text(entry(original, 'Torque Waveshare 2.8 image trial',
                            '/torque-dsi-trial/' + TRIAL_ID + '/display.dtb'))
    module = build / 'panel-waveshare-dsi.ko'
    if sha256(module) != '06ea129efa2f1d7ff4ae0772a389434cb0ca24e1680621ad61f2f71835a7c2c6':
        raise RuntimeError('Reviewed module artifact differs')
    manager = capture('systemctl', 'show', 'display-manager.service', '-p', 'ActiveState', '-p', 'FragmentPath')
    after = snapshot()
    if before != after or (SYS_TREE / MEMORY.lstrip('/') / 'reg').read_bytes() != memory:
        raise RuntimeError('Working baseline changed during preparation')
    report = {
        'trial_id': TRIAL_ID, 'kernel': KERNEL, 'entry_id': PANEL_ID,
        'original_entry': prior['original_entry'], 'default_pattern': prior['default_pattern'],
        'baseline': before, 'kernel_artifacts': prior['kernel_artifacts'],
        'checks': checks, 'changes': changes, 'recovery_evidence': proof,
        'memory_node': MEMORY, 'memory_reg_bytes': len(memory),
        'memory_reg_sha256': hashlib.sha256(memory).hexdigest(),
        'source_base_sha256': sha256(BASE), 'source_current_sha256': sha256(CURRENT),
        'tree_sha256': sha256(output), 'tree_bytes': output.stat().st_size,
        'entry_sha256': sha256(draft), 'module_sha256': sha256(module),
        'display_manager': manager, 'module_load_automatic': False, 'activated': False,
    }
    (build / 'display-plan.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'result': 'DISPLAY_PLAN_VALIDATED', 'checks': checks,
                      'tree_sha256': report['tree_sha256'], 'entry_sha256': report['entry_sha256'],
                      'memory_reg_bytes': len(memory), 'activated': False}), flush=True)


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    main()
