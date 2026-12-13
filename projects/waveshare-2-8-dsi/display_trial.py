"""One-boot Linux display trial, with explicit administrator boot/load actions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import types


ROOT = Path(__file__).resolve().parent
DIRECTORY = Path('/boot/efi/torque-dsi-trial/fb529266fba1a25a')
CORE_HASH = '74731a77a215535b17957b5542c5f3f5fe56981c718ea69d949ce87560f4d5a1'
PLAN_HASH = '5a55c68175db92de6c2592670981348136088ac771090f5ce548db626a592e5e'
MODULE_HASH = '06ea129efa2f1d7ff4ae0772a389434cb0ca24e1680621ad61f2f71835a7c2c6'
TREE_HASH = 'ef7f939847f6152214398353528a9756cb77209c03aacbe612a23205d9ebf7ce'
ENTRY_HASH = '81e42d88b222de171c04b6841ded0a97ce5144929906b9907c8defee8e86f60c'
KERNEL = '7.0.0-g122c2c22d838'
PANEL_ID = 'torque-dsi-panel-fb529266fba1a25a.conf'
PANEL_NODE = Path('/sys/firmware/devicetree/base/soc@0/cci@5c1b000/i2c-bus@0/panel@45')
MODULE_NODE = Path('/sys/module/panel_waveshare_dsi')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def core_source():
    path = ROOT / ('display-core.py' if ROOT == DIRECTORY else 'boot_trial.py')
    source = path.read_bytes()
    if sha(source) != CORE_HASH:
        raise RuntimeError('Reviewed recovery-core checksum differs')
    return path, source


def core_module():
    path, source = core_source()
    module = types.ModuleType('verified_display_recovery_core')
    module.__file__ = str(path)
    # Execute the exact bytes whose digest was checked; do not re-read mutable
    # project imports as root. The protected copy is used after the trial boot.
    exec(compile(source, str(path), 'exec'), module.__dict__)
    return module


def plan():
    path = ROOT / ('display-plan.json' if ROOT == DIRECTORY else 'build/display-plan.json')
    data = path.read_bytes()
    if sha(data) != PLAN_HASH:
        raise RuntimeError('Reviewed display-plan checksum differs')
    value = json.loads(data)
    if (value['kernel'] != KERNEL or value['entry_id'] != PANEL_ID
            or not all(value['checks'].values()) or value['activated']):
        raise RuntimeError('Unexpected or incomplete display plan')
    if value['tree_sha256'] != TREE_HASH or value['module_sha256'] != MODULE_HASH:
        raise RuntimeError('Display plan artifact identities differ')
    return value, data


def receipt():
    path = DIRECTORY / 'display-trial.json'
    return json.loads(path.read_text()) if path.exists() else None


def save(value):
    temporary = DIRECTORY / 'display-trial.json.new'
    with temporary.open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(DIRECTORY / 'display-trial.json')
    os.sync()


def read(path):
    try:
        return path.read_text().rstrip('\0\n')
    except (FileNotFoundError, PermissionError):
        return None


def live_state(core):
    clients = []
    for path in Path('/sys/bus/i2c/devices').glob('*-0045'):
        if (path / 'of_node').resolve() != PANEL_NODE:
            continue
        driver = (path / 'driver').resolve().name if (path / 'driver').exists() else None
        module = (path / 'driver/module').resolve().name if (path / 'driver/module').exists() else None
        clients.append({'name': path.name, 'driver': driver, 'module': module})
    connectors = []
    for path in Path('/sys/class/drm').glob('*-DSI-*'):
        connectors.append({'name': path.name, 'status': read(path / 'status'),
                           'enabled': read(path / 'enabled'),
                           'modes': (read(path / 'modes') or '').splitlines()})
    lights = []
    for path in Path('/sys/class/backlight').glob('*'):
        if any(item['name'] == path.name for item in clients):
            lights.append({'name': path.name, 'brightness': read(path / 'brightness'),
                           'actual_brightness': read(path / 'actual_brightness'),
                           'max_brightness': read(path / 'max_brightness')})
    result = subprocess.run(['/usr/bin/systemctl', 'show', 'display-manager.service',
                             '-p', 'ActiveState', '-p', 'SubState'],
                            text=True, capture_output=True, timeout=10)
    return {
        'linux_boot_id': core.linux_boot_id(), 'kernel': os.uname().release,
        'selected_entry': core.efi('LoaderEntrySelected'),
        'runtime_one_shot': core.efi('LoaderEntryOneShot'),
        'stored_one_shot': core.stored_one_shot(core.STORE.read_bytes()),
        'trial_marker': read(Path('/sys/firmware/devicetree/base/chosen/torque,dsi-trial')),
        'module_loaded': MODULE_NODE.exists(), 'panel_clients': clients,
        'dsi_connectors': connectors, 'backlights': lights,
        'framebuffers': [p.name for p in Path('/dev').glob('fb*')],
        'display_manager': result.stdout.strip(), 'physical_image_confirmed': False,
    }


def binding_passes(state):
    return (len(state['panel_clients']) == 1 and
            state['panel_clients'][0]['driver'] == 'ws_touchscreen' and
            state['panel_clients'][0]['module'] == 'panel_waveshare_dsi' and
            any(c['status'] == 'connected' and '480x640' in c['modes'] for c in state['dsi_connectors']) and
            bool(state['backlights']))


def inspect():
    core = core_module()
    value, _ = plan()
    core.protected_files(value)
    stored = receipt()
    state = live_state(core)
    if stored is None:
        proof = core.inspect()
        phase = 'READY_FOR_DISPLAY_BOOT' if proof['state'] == 'RECOVERY_REHEARSAL_PASSED' else proof['state']
    else:
        phase = stored['phase']
        if (phase == 'RETURN_PENDING' and state['selected_entry'] == value['original_entry']
                and state['stored_one_shot'] is None and state['runtime_one_shot'] is None
                and state['trial_marker'] is None and not state['module_loaded']
                and state['linux_boot_id'] != stored['return_from_boot_id']):
            core.idle_ready()
            phase = 'NORMAL_BOOT_RESTORED'
    return {'phase': phase, 'live': state, 'protected_files_unchanged': True}


def boot():
    core = core_module()
    value, plan_data = plan()
    core.protected_files(value)
    if receipt() is not None:
        raise RuntimeError('A display trial already has a receipt; inspect instead of repeating a boot')
    proof = core.inspect()
    if proof['state'] != 'RECOVERY_REHEARSAL_PASSED' or os.uname().release != KERNEL:
        raise RuntimeError('Recovery/normal-kernel baseline is not verified')
    memory = Path('/sys/firmware/devicetree/base' + value['memory_node'] + '/reg').read_bytes()
    if sha(memory) != value['memory_reg_sha256']:
        raise RuntimeError('Firmware memory map differs from the prepared tree')
    health = core.idle_ready()
    before = core.STORE.read_bytes()
    if sha(before) != core.STORE_BASE_HASH:
        raise RuntimeError('Variable-store baseline changed')
    after = core.with_one_shot(before, PANEL_ID)
    space = os.statvfs('/boot/efi')
    if space.f_bavail * space.f_frsize < 2 * 1024**2:
        raise RuntimeError('Insufficient free space for the isolated EFI trial files')
    artifacts = [('display.dtb', TREE_HASH, DIRECTORY / 'display.dtb'),
                 ('panel-waveshare-dsi.ko', MODULE_HASH, DIRECTORY / 'panel-waveshare-dsi.ko'),
                 ('display-entry.conf', ENTRY_HASH, Path('/boot/efi/loader/entries') / PANEL_ID)]
    payloads = []
    for name, expected, destination in artifacts:
        data = (ROOT / 'build' / name).read_bytes()
        if sha(data) != expected:
            raise RuntimeError('Reviewed artifact differs: ' + name)
        payloads.append((destination, data))
    if DIRECTORY.is_symlink() or DIRECTORY.stat().st_uid != 0 or DIRECTORY.stat().st_mode & 0o022:
        raise RuntimeError('Protected trial directory ownership/permissions differ')
    for destination, data in payloads:
        core.write_new(destination, data)
    _, source = core_source()
    core.write_new(DIRECTORY / 'display-core.py', source)
    core.write_new(DIRECTORY / 'display_trial.py', Path(__file__).read_bytes())
    core.write_new(DIRECTORY / 'display-plan.json', plan_data)
    core.write_new(DIRECTORY / 'display-original-ubootefi.var', before)
    stored = {'phase': 'DISPLAY_PREPARED', 'initial_boot_id': core.linux_boot_id(),
              'recovery_evidence': proof, 'initial_health': health,
              'helper_sha256': sha(Path(__file__).read_bytes()), 'core_sha256': CORE_HASH,
              'plan_sha256': PLAN_HASH, 'store_before_sha256': sha(before), 'store_after_sha256': sha(after)}
    save(stored)
    core.replace_store(before, after)
    core.protected_files(value)
    core.idle_ready()
    stored['phase'] = 'PANEL_BOOT_PENDING'
    save(stored)
    print('Rebooting once with the display tree. The driver will be loaded separately after SSH returns.', flush=True)
    core.command('/usr/bin/systemctl', 'reboot')


def protected_trial(core, value):
    stored = receipt()
    if ROOT != DIRECTORY or stored is None or sha(Path(__file__).read_bytes()) != stored['helper_sha256']:
        raise RuntimeError('Use the frozen protected display helper')
    core.protected_files(value)
    if stored['core_sha256'] != CORE_HASH or stored['plan_sha256'] != PLAN_HASH:
        raise RuntimeError('Frozen trial identities differ')
    return stored


def kernel_messages():
    result = subprocess.run(['/usr/bin/dmesg'], text=True, capture_output=True, timeout=10)
    return [line for line in result.stdout.splitlines() if any(word in line.lower()
            for word in ('cci', 'ws_touchscreen', 'waveshare', 'msm_dsi'))][-20:]


def load():
    core = core_module()
    value, _ = plan()
    stored = protected_trial(core, value)
    state = live_state(core)
    if (state['kernel'] != KERNEL or state['selected_entry'] != PANEL_ID or
            state['trial_marker'] != 'waveshare-2-8-image-v1' or
            state['linux_boot_id'] == stored['initial_boot_id'] or
            state['runtime_one_shot'] is not None or state['stored_one_shot'] is not None):
        raise RuntimeError('Display tree/boot/one-shot consumption was not verified; no module load')
    health = core.idle_ready()
    module = DIRECTORY / 'panel-waveshare-dsi.ko'
    if sha(module.read_bytes()) != MODULE_HASH:
        raise RuntimeError('Frozen panel module differs')
    vermagic = core.command('/usr/sbin/modinfo', '-F', 'vermagic', str(module))
    if not vermagic.startswith(KERNEL + ' '):
        raise RuntimeError('Panel module does not match the running kernel')
    if not state['module_loaded']:
        if stored['phase'] != 'PANEL_BOOT_PENDING':
            raise RuntimeError('An earlier load attempt exists; inspect instead of replaying initialization')
        stored.update(phase='MODULE_LOAD_REQUESTED', load_boot_id=state['linux_boot_id'], load_health=health)
        save(stored)
        try:
            core.command('/usr/sbin/insmod', str(module))
        except RuntimeError as error:
            stored.update(phase='MODULE_LOAD_FAILED', error=str(error), kernel_messages=kernel_messages())
            save(stored)
            raise
    elif (stored.get('load_boot_id') != state['linux_boot_id'] or 'load_health' not in stored):
        raise RuntimeError('Loaded module has no matching trial receipt; inspect before proceeding')
    deadline = time.monotonic() + 10
    while True:
        state = live_state(core)
        if binding_passes(state) or time.monotonic() >= deadline:
            break
        time.sleep(0.25)
    after = core.idle_ready()
    continuity = all(stored['load_health'][key] == after[key]
                     for key in ('daemon_epoch', 'mcu_boot_id', 'release_id'))
    core.protected_files(value)
    stored.update(phase='DRIVER_BOUND' if binding_passes(state) and continuity else 'BINDING_NOT_READY',
                  last_state=state, load_continuity=continuity, kernel_messages=kernel_messages())
    save(stored)
    print(json.dumps({'phase': stored['phase'], 'live': state,
                      'torque_mcu_continuity': continuity, 'kernel_messages': stored['kernel_messages']}, indent=2), flush=True)
    if stored['phase'] != 'DRIVER_BOUND':
        raise RuntimeError('Software binding gate is incomplete; no automatic reload or service restart')


def return_normal():
    core = core_module()
    value, _ = plan()
    stored = protected_trial(core, value)
    if stored['phase'] == 'RETURN_PENDING':
        raise RuntimeError('Normal-return reboot was already requested; inspect instead of repeating it')
    core.idle_ready()
    before = core.STORE.read_bytes()
    if core.stored_one_shot(before) is not None:
        core.replace_store(before, core.without_our_one_shot(before, PANEL_ID))
    stored.update(phase='RETURN_PENDING', return_from_boot_id=core.linux_boot_id())
    save(stored)
    print('Rebooting normally to the untouched original entry; no trial module is installed for startup.', flush=True)
    core.command('/usr/bin/systemctl', 'reboot')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='inspect', choices=('inspect', 'boot', 'load', 'return-normal'))
    parser.add_argument('--reboot', action='store_true')
    args = parser.parse_args()
    if args.action == 'inspect':
        print(json.dumps(inspect(), indent=2))
        return
    if os.geteuid() != 0 or (args.action in ('boot', 'return-normal') and not args.reboot):
        parser.error('Use an administrator invocation; boot actions also require --reboot')
    {'boot': boot, 'load': load, 'return-normal': return_normal}[args.action]()


if __name__ == '__main__':
    try:
        main()
    except RuntimeError as error:
        print('Display trial stopped: ' + str(error), file=sys.stderr)
        sys.exit(1)
