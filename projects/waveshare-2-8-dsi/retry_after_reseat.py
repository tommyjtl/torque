"""One deliberate retry after the recorded failed trial and a physical correction."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


DIRECTORY = Path('/boot/efi/torque-dsi-trial/fb529266fba1a25a')
PROJECT = Path('/home/arduino/torque/projects/waveshare-2-8-dsi')
PREVIOUS_BOOT = 'f6937972-c7b6-4214-9967-513165dc6a59'
HELPER_SHA = 'ad0becf00a50929fc2bdef98498cef3b2599b074d1dea1b94dba148bc7cebf39'


def check_previous(previous, state, recovery):
    live = state['live']
    if previous['phase'] != 'BINDING_NOT_READY' or previous.get('load_boot_id') != PREVIOUS_BOOT:
        raise RuntimeError('This retry is only for the recorded failed attempt')
    if (recovery['state'] != 'RECOVERY_REHEARSAL_PASSED' or
            live['selected_entry'] != recovery['selected_entry'] or
            live['linux_boot_id'] in (previous['initial_boot_id'], PREVIOUS_BOOT) or
            live['module_loaded'] or live['trial_marker'] is not None or
            live['runtime_one_shot'] is not None or live['stored_one_shot'] is not None or
            not state['protected_files_unchanged']):
        raise RuntimeError('A new normal boot with cleared trial state is required')


def inspect(helper):
    result = subprocess.run(['/usr/bin/python3', '-I', str(helper), 'inspect'],
                            text=True, capture_output=True, check=True, timeout=30)
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reboot', action='store_true')
    args = parser.parse_args()
    if not args.reboot or os.geteuid() != 0:
        parser.error('This deliberate retry requires an administrator and --reboot')
    source = PROJECT / 'display_trial.py'
    frozen = DIRECTORY / 'display_trial.py'
    for path in (source, frozen):
        if hashlib.sha256(path.read_bytes()).hexdigest() != HELPER_SHA:
            raise RuntimeError('Reviewed display helper changed')
    path = DIRECTORY / 'display-trial.json'
    previous = json.loads(path.read_text())
    state = inspect(frozen)
    recovery = inspect(DIRECTORY / 'boot_trial-file-store.py')
    check_previous(previous, state, recovery)
    archive = DIRECTORY / ('display-trial.attempt-' + PREVIOUS_BOOT + '.json')
    if archive.exists() or archive.is_symlink():
        raise RuntimeError('The selected attempt was already archived; no repeated retry')
    path.rename(archive)
    os.sync()
    print('Previous attempt preserved. Starting the reviewed display trial after the connection correction.', flush=True)
    os.execv('/usr/bin/python3', ['python3', '-I', str(source), 'boot', '--reboot'])


if __name__ == '__main__':
    main()
