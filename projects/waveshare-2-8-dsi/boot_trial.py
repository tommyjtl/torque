"""Review or rehearse one-shot recovery. No display activation operation exists."""
import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import uuid
import zlib


ROOT = Path(__file__).resolve().parent
ESP = Path('/boot/efi')
TRIAL_ID = 'fb529266fba1a25a'
DIRECTORY = ESP / 'torque-dsi-trial' / TRIAL_ID
GUID = '4a67b082-0a4c-41cf-b6c7-440b29bb8c4f'
KERNEL = '7.0.0-g122c2c22d838'
CONTROL_ID = 'torque-dsi-control-' + TRIAL_ID + '.conf'
PANEL_ID = 'torque-dsi-panel-' + TRIAL_ID + '.conf'
# Freeze the reviewed control entry, which keeps the firmware-provided DTB.
# No DTB or panel file is installed, and no module-loading command exists here.
ENTRY_HASH = 'b8efbf7bad14e6317eec28dd930ed91cf40af434e2b67877a656fa5e5f52391e'
STORE = ESP / 'ubootefi.var'
STORE_BASE_HASH = '385599b74f4fd1f889bd00ae76fcca2278ff120384eb4cbce05eb35c23a9ba3d'
STORE_MAGIC = 0x0161566966456255


def direct_efi_writable():
    try:
        return not bool(os.statvfs('/sys/firmware/efi/efivars').f_flag & os.ST_RDONLY)
    except FileNotFoundError:
        return False


def store_records(data):
    """Validate U-Boot v1 format without printing or persisting variable data.

    Layout is documented by U-Boot v2024.01 tools/efivar.py and efi_var_file.c.
    Existing encoded records are retained verbatim; only the new record/header
    are constructed. This is not a general variable editing API.
    """
    if len(data) < 24 or len(data) > 65536:
        raise RuntimeError('Unsupported U-Boot variable-store size')
    reserved, magic, size, checksum = struct.unpack_from('<QQII', data)
    if (reserved or magic != STORE_MAGIC or size != len(data) or
            checksum != zlib.crc32(data[24:])):
        raise RuntimeError('Invalid U-Boot variable-store header/checksum')
    records, seen, pos = [], set(), 24
    while pos < size:
        start = pos
        if pos + 32 > size:
            raise RuntimeError('Truncated variable record')
        length, attrs, timestamp, vendor = struct.unpack_from('<IIQ16s', data, pos)
        pos += 32
        name_start = pos
        while pos + 2 <= size and data[pos:pos + 2] != b'\0\0':
            pos += 2
        if pos + 2 > size:
            raise RuntimeError('Unterminated variable name')
        try:
            name = data[name_start:pos].decode('utf-16-le')
        except UnicodeError as error:
            raise RuntimeError('Invalid variable name encoding') from error
        pos += 2
        value_end = pos + length
        end = (value_end + 7) & ~7
        if not name or end > size:
            raise RuntimeError('Invalid variable record bounds')
        vendor = str(uuid.UUID(bytes_le=vendor))
        key = vendor, name
        if key in seen:
            raise RuntimeError('Duplicate variable identity')
        seen.add(key)
        records.append({'guid': vendor, 'name': name, 'attrs': attrs,
                        'timestamp': timestamp, 'data': data[pos:value_end],
                        'raw': data[start:end]})
        pos = end
    if pos != size:
        raise RuntimeError('Invalid variable-store alignment')
    return records


def stored_one_shot(data):
    for item in store_records(data):
        if (item['guid'], item['name']) == (GUID, 'LoaderEntryOneShot'):
            value = item['data']
            if len(value) % 2 or not value.endswith(b'\0\0'):
                raise RuntimeError('Invalid stored one-shot encoding')
            return value.decode('utf-16-le').rstrip('\0')
    return None


def with_one_shot(data, entry_id=CONTROL_ID):
    if entry_id not in (CONTROL_ID, PANEL_ID):
        raise RuntimeError('Selection is outside this reviewed trial')
    records = store_records(data)
    if any((item['guid'], item['name']) == (GUID, 'LoaderEntryOneShot') for item in records):
        raise RuntimeError('A stored one-shot selection already exists; preserve it')
    value = (entry_id + '\0').encode('utf-16-le')
    body = 'LoaderEntryOneShot\0'.encode('utf-16-le') + value
    body += b'\0' * (-len(body) % 8)
    record = struct.pack('<IIQ16s', len(value), 7, 0, uuid.UUID(GUID).bytes_le) + body
    payload = data[24:] + record
    result = struct.pack('<QQII', 0, STORE_MAGIC, len(payload) + 24, zlib.crc32(payload)) + payload
    updated = store_records(result)
    if ([item['raw'] for item in updated[:-1]] != [item['raw'] for item in records] or
            stored_one_shot(result) != entry_id):
        raise RuntimeError('Existing variables were not preserved')
    return result


def without_our_one_shot(data, entry_id=CONTROL_ID):
    if entry_id not in (CONTROL_ID, PANEL_ID):
        raise RuntimeError('Selection is outside this reviewed trial')
    if stored_one_shot(data) != entry_id:
        raise RuntimeError('No matching trial selection to cancel')
    payload = b''.join(item['raw'] for item in store_records(data)
                       if (item['guid'], item['name']) != (GUID, 'LoaderEntryOneShot'))
    result = struct.pack('<QQII', 0, STORE_MAGIC, len(payload) + 24, zlib.crc32(payload)) + payload
    store_records(result)
    return result


def replace_store(before, after):
    if STORE.is_symlink() or STORE.stat().st_uid != 0 or STORE.read_bytes() != before:
        raise RuntimeError('Variable store changed or is not protected')
    temporary = STORE.with_name('ubootefi.var.torque-dsi-new')
    write_new(temporary, after)
    if STORE.read_bytes() != before:
        raise RuntimeError('Variable store changed before activation; original preserved')
    temporary.replace(STORE)
    os.sync()
    if STORE.read_bytes() != after:
        raise RuntimeError('Stored one-shot write did not verify')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def efi(name):
    path = Path('/sys/firmware/efi/efivars') / (name + '-' + GUID)
    return path.read_bytes()[4:].decode('utf-16-le').rstrip('\0') if path.exists() else None


def linux_boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def marker():
    path = Path('/sys/firmware/devicetree/base/chosen/torque,dsi-control')
    return path.read_bytes().rstrip(b'\0').decode() if path.exists() else None


def command(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'Command failed: ' + args[0])
    return result.stdout.strip()


def plan():
    path = DIRECTORY / 'frozen-plan.json'
    if not path.exists():
        path = ROOT / 'build/tree-plan.json'
    value = json.loads(path.read_text())
    if value['trial_id'] != TRIAL_ID or value['kernel'] != KERNEL:
        raise RuntimeError('Unexpected trial plan/kernel')
    if value['entry_ids'] != {'control': CONTROL_ID, 'panel': PANEL_ID}:
        raise RuntimeError('Unexpected trial entry names')
    if not all(value['checks'].values()) or not value['baseline_unchanged']:
        raise RuntimeError('Offline validation is incomplete')
    original = value['original_entry']
    if Path(original).name != original or not original.endswith('.conf'):
        raise RuntimeError('Invalid original entry name')
    if any(fnmatch.fnmatchcase(name.casefold(), value['default_pattern'].casefold())
           for name in (CONTROL_ID, PANEL_ID)):
        raise RuntimeError('A trial entry would match the normal default pattern')
    return value


def protected_files(value):
    allowed = {Path('/etc/systemd/system/torque.service'), Path('/var/lib/dpkg/status'),
               Path('/home/arduino/.config/torque/settings.json'), ESP / 'loader/loader.conf'}
    allowed.update((ESP / 'loader/entries').glob('*.conf'))
    allowed.update((ESP / 'dtb/qcom').glob('*arduino-imola*.dtb*'))
    hashes = value['baseline']['protected_file_hashes']
    for name, expected in hashes.items():
        path = Path(name)
        if path not in allowed or path.is_symlink() or digest(path.read_bytes()) != expected:
            raise RuntimeError('Protected baseline differs: ' + str(path))
    original = ESP / 'loader/entries' / value['original_entry']
    if str(original) not in hashes or str(ESP / 'loader/loader.conf') not in hashes:
        raise RuntimeError('Original loader files are not protected by the plan')
    defaults = [line.split(None, 1)[1] for line in (ESP / 'loader/loader.conf').read_text().splitlines()
                if line.startswith('default ')]
    if defaults != [value['default_pattern']] or efi('LoaderEntryDefault') is not None:
        raise RuntimeError('Persistent boot default changed')
    payloads = value.get('kernel_artifacts', {})
    if len(payloads) != 2:
        raise RuntimeError('Kernel/initrd baseline is missing')
    for name, expected in payloads.items():
        path = Path(name)
        if (not path.resolve().is_relative_to(ESP.resolve()) or
                KERNEL not in path.parts or
                path.name not in ('linux', 'initrd.img-' + KERNEL) or
                digest(path.read_bytes()) != expected):
            raise RuntimeError('Kernel/initrd baseline differs')


def idle_ready():
    args = ['/usr/local/bin/torque', 'status', '--json']
    if os.geteuid() == 0:
        args = ['/usr/sbin/runuser', '-u', 'arduino', '--', *args]
    value = json.loads(command(*args))
    if (value['active'] or value.get('pending') or value.get('maintenance') or
            value['device']['owner'] is not None or not value['device']['ready']):
        raise RuntimeError('Torque is busy or the controller is not ready; no reboot')
    app_command = ['arduino-app-cli', '--format', 'json', 'properties', 'get', 'default']
    if os.geteuid() == 0:
        app_command = ['/usr/sbin/runuser', '-u', 'arduino', '--', *app_command]
    selected = json.loads(command(*app_command))['app']['FullPath']
    if selected != '/var/lib/torque/device/uno-q/controller':
        raise RuntimeError('Arduino boot default changed; no reboot')
    return {'daemon_epoch': value['epoch'], 'mcu_boot_id': value['device']['snapshot']['boot_id'],
            'release_id': value['release_id'], 'device_ready': True, 'arduino_boot_default': selected}


def receipt():
    path = DIRECTORY / 'rehearsal.json'
    return json.loads(path.read_text()) if path.exists() else None


def write_new(path, data):
    if path.exists() or path.is_symlink():
        if path.is_symlink() or path.read_bytes() != data:
            raise RuntimeError('Refusing to replace existing file: ' + str(path))
        return
    with path.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def save_receipt(value):
    path = DIRECTORY / 'rehearsal.json'
    temporary = DIRECTORY / 'rehearsal.json.new'
    with temporary.open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
    os.sync()


def inspect():
    value = plan()
    protected_files(value)
    stored = receipt()
    state = 'READY_FOR_CONTROL_REHEARSAL'
    if stored:
        state = stored['phase']
        if (state == 'AWAITING_NORMAL_BOOT' and os.uname().release == KERNEL
                and efi('LoaderEntrySelected') == value['original_entry']
                and efi('LoaderEntryOneShot') is None and marker() is None
                and linux_boot_id() != stored['control_boot_id']
                and linux_boot_id() != stored['initial_boot_id']):
            idle_ready()
            state = 'RECOVERY_REHEARSAL_PASSED'
    stored_selection = stored_one_shot(STORE.read_bytes()) if STORE.exists() else None
    if state == 'RECOVERY_REHEARSAL_PASSED' and stored_selection is not None:
        state = 'STORED_ONE_SHOT_NOT_CONSUMED'
    return {'state': state, 'trial_id': TRIAL_ID,
            'selected_entry': efi('LoaderEntrySelected'), 'one_shot': efi('LoaderEntryOneShot'),
            'persistent_default_override': efi('LoaderEntryDefault'), 'control_marker': marker(),
            'direct_efi_writes_available': direct_efi_writable(), 'stored_one_shot': stored_selection,
            'protected_files_unchanged': True, 'display_activated': False}


def rehearse():
    if not direct_efi_writable():
        raise RuntimeError('EFI variable storage is read-only; no new boot files or reboot requested')
    value = plan()
    protected_files(value)
    if os.uname().release != KERNEL:
        raise RuntimeError('Wrong running kernel')
    if receipt() is not None:
        raise RuntimeError('This rehearsal already has a receipt; inspect it instead of restarting it')
    if efi('LoaderEntrySelected') != value['original_entry'] or efi('LoaderEntryOneShot') is not None:
        raise RuntimeError('Not in the original boot, or another one-shot selection is pending')
    health = idle_ready()
    entry = (ROOT / 'build/control-entry.conf').read_bytes()
    if digest(entry) != ENTRY_HASH or any(line.startswith(b'devicetree') for line in entry.splitlines()):
        raise RuntimeError('Reviewed control artifact checksum differs')
    if (ESP / 'loader/entries' / CONTROL_ID).exists():
        raise RuntimeError('The trial control entry already exists; inspect before changing it')
    for directory in (ESP / 'torque-dsi-trial', DIRECTORY):
        directory.mkdir(exist_ok=True)
        if directory.is_symlink() or directory.stat().st_uid != 0 or directory.stat().st_mode & 0o022:
            raise RuntimeError('Trial directory is not protected')
    write_new(DIRECTORY / 'boot_trial.py', Path(__file__).read_bytes())
    write_new(DIRECTORY / 'frozen-plan.json', (json.dumps(value, indent=2) + '\n').encode())
    # Back up only known loader/DT data. User settings and credentials are not copied.
    for name in ('loader/loader.conf', 'loader/entries/' + value['original_entry'],
                 'dtb/qcom/qrb2210-arduino-imola.dtb'):
        path = ESP / name
        write_new(DIRECTORY / ('original-' + path.name), path.read_bytes())
    write_new(ESP / 'loader/entries' / CONTROL_ID, entry)
    stored = {'phase': 'CONTROL_STAGED', 'initial_boot_id': linux_boot_id(),
              'initial_health': health, 'helper_sha256': digest(Path(__file__).read_bytes())}
    save_receipt(stored)
    command('/usr/bin/bootctl', '--esp-path=/boot/efi', 'set-oneshot', CONTROL_ID)
    if efi('LoaderEntryOneShot') != CONTROL_ID:
        raise RuntimeError('One-shot selection was not verified; no reboot')
    protected_files(value)
    stored['phase'] = 'CONTROL_BOOT_PENDING'
    save_receipt(stored)
    idle_ready()
    print('Rebooting once with the original kernel, initrd and firmware tree; no display driver is loaded.', flush=True)
    command('/usr/bin/systemctl', 'reboot')


def finish_control():
    value = plan()
    protected_files(value)
    stored = receipt()
    if ROOT != DIRECTORY or stored is None or stored['phase'] not in (
            'CONTROL_BOOT_PENDING', 'CONTROL_BOOT_PENDING_FILE'):
        raise RuntimeError('Use the protected staged helper after the control boot')
    field = 'file_helper_sha256' if stored['phase'].endswith('_FILE') else 'helper_sha256'
    if digest(Path(__file__).read_bytes()) != stored[field]:
        raise RuntimeError('Frozen helper checksum differs')
    if (efi('LoaderEntrySelected') != CONTROL_ID or efi('LoaderEntryOneShot') is not None
            or marker() is not None or linux_boot_id() == stored['initial_boot_id']):
        raise RuntimeError('Original-tree control boot/one-shot consumption was not verified')
    if field == 'file_helper_sha256' and stored_one_shot(STORE.read_bytes()) is not None:
        raise RuntimeError('Stored one-shot was not consumed; cancel it before another reboot')
    stored.update(phase='AWAITING_NORMAL_BOOT', control_boot_id=linux_boot_id(),
                  control_health=idle_ready())
    save_receipt(stored)
    idle_ready()
    print('Control boot verified. Rebooting normally to verify fallback to the original entry.', flush=True)
    command('/usr/bin/systemctl', 'reboot')


def file_store_plan():
    value = plan()
    protected_files(value)
    stored = receipt()
    if stored is None or stored['phase'] != 'CONTROL_STAGED':
        raise RuntimeError('This adapter resumes only the verified stopped control stage')
    if (efi('LoaderEntrySelected') != value['original_entry'] or efi('LoaderEntryOneShot') is not None
            or linux_boot_id() != stored['initial_boot_id']):
        raise RuntimeError('Board boot/selection changed since the stopped attempt')
    entry = ESP / 'loader/entries' / CONTROL_ID
    if digest(entry.read_bytes()) != ENTRY_HASH:
        raise RuntimeError('Staged control entry differs')
    before = STORE.read_bytes()
    if digest(before) != STORE_BASE_HASH:
        raise RuntimeError('Variable-store baseline changed; reinspect rather than overwrite')
    after = with_one_shot(before)
    return value, stored, before, after


def rehearse_file_store():
    value, stored, before, after = file_store_plan()
    health = idle_ready()
    write_new(DIRECTORY / 'original-ubootefi.var', before)
    write_new(DIRECTORY / 'boot_trial-file-store.py', Path(__file__).read_bytes())
    stored.update(phase='FILE_STORE_PREPARED', file_helper_sha256=digest(Path(__file__).read_bytes()),
                  variable_store_before_sha256=digest(before), variable_store_after_sha256=digest(after),
                  file_store_health=health)
    save_receipt(stored)
    replace_store(before, after)
    protected_files(value)
    stored['phase'] = 'CONTROL_BOOT_PENDING_FILE'
    save_receipt(stored)
    idle_ready()
    print('Verified file-backed one-shot selection. Rebooting into the unchanged control configuration.', flush=True)
    command('/usr/bin/systemctl', 'reboot')


def cancel_file_store():
    value = plan()
    protected_files(value)
    stored = receipt()
    if ROOT != DIRECTORY or stored is None or 'file_helper_sha256' not in stored:
        raise RuntimeError('No protected file-backed trial to cancel')
    if stored['phase'] == 'FILE_STORE_CANCELLED':
        raise RuntimeError('Trial cancellation is complete; no repeated reboot')
    if digest(Path(__file__).read_bytes()) != stored['file_helper_sha256']:
        raise RuntimeError('Frozen file helper checksum differs')
    idle_ready()
    before = STORE.read_bytes()
    if stored_one_shot(before) is not None:
        replace_store(before, without_our_one_shot(before))
    stored['phase'] = 'FILE_STORE_CANCELLED'
    save_receipt(stored)
    print('Trial one-shot cleared; rebooting to the unchanged normal default.', flush=True)
    command('/usr/bin/systemctl', 'reboot')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='inspect',
                        choices=('inspect', 'rehearse', 'finish-control', 'file-store-plan',
                                 'rehearse-file-store', 'cancel-file-store'))
    parser.add_argument('--reboot', action='store_true', help='Explicitly allow the selected recovery rehearsal reboot')
    args = parser.parse_args()
    if args.action == 'inspect':
        print(json.dumps(inspect(), indent=2))
        return
    if args.action == 'file-store-plan':
        _, _, before, after = file_store_plan()
        print(json.dumps({'state': 'READY_FOR_FILE_STORE_REHEARSAL',
                          'before_bytes': len(before), 'after_bytes': len(after),
                          'before_sha256': digest(before), 'after_sha256': digest(after),
                          'existing_records_preserved': True, 'live_store_written': False}, indent=2))
        return
    if not args.reboot or os.geteuid() != 0:
        parser.error('Rehearsal mutations require an interactive administrator invocation and --reboot')
    {'rehearse': rehearse, 'finish-control': finish_control,
     'rehearse-file-store': rehearse_file_store, 'cancel-file-store': cancel_file_store}[args.action]()


if __name__ == '__main__':
    main()
