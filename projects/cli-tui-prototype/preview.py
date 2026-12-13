"""Start or revisit the isolated local tmux preview."""
import argparse
import importlib.util
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time


SOCKET_NAME = 'torque-tui-preview'
SESSION = 'preview'
BASE = ['tmux', '-L', SOCKET_NAME]
TMUX_CONFIG = Path.home()/'.cache/torque/tui-prototype/tmux.conf'


def pane_state(session):
    result=subprocess.run([*BASE,'display-message','-p','-t',session+':0.0',
                           '#{pane_dead}:#{pane_dead_status}'],capture_output=True,text=True)
    return result.stdout.strip() if result.returncode==0 else None


def shell_command(command):
    # Keep a clean Bash prompt after the UI ends, so neither a normal exit nor
    # an error vanishes with the session. The starter reopens an ended preview.
    script=(command+'; torque_preview_exit=$?; '
            'printf "\\n[Preview ended: exit %s]\\nRun the start command to reopen; Ctrl-B then D detaches.\\n" "$torque_preview_exit"; '
            'exec /bin/bash --noprofile --norc')
    return shlex.join(['env','HISTFILE=/dev/null','/bin/bash','--noprofile','--norc','-c',script])


def ended_at_shell(session):
    result=subprocess.run([*BASE,'display-message','-p','-t',session+':0.0','#{pane_current_command}'],capture_output=True,text=True)
    if result.stdout.strip().lower() not in ('bash','sh'):return False
    captured=subprocess.run([*BASE,'capture-pane','-p','-t',session+':0.0'],capture_output=True,text=True)
    return '[Preview ended: exit ' in captured.stdout


def wait_ready(session,entry,seconds=40):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        state=pane_state(session)
        if state is None:return False
        if state.startswith('1:'):return False
        result=subprocess.run([*BASE,'capture-pane','-p','-t',session+':0.0'],capture_output=True,text=True)
        marker='Voice paused' if entry=='voice_preview.py' else 'Ready' if entry=='main.py' else 'Ask Torque to do something'
        if marker in result.stdout:return True
        time.sleep(.05)
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stop', action='store_true', help='Close only the preview session')
    parser.add_argument('--color', choices=('auto', 'always', 'never'), default='auto',
                        help='Color mode for a newly started preview')
    parser.add_argument('--layout', choices=('conversation', 'inline'), default='conversation',
                        help='Conversation viewport or the original inline prototype')
    parser.add_argument('--live', action='store_true', help='Real Modular text chat using the private local credential file')
    parser.add_argument('--voice', action='store_true', help='Simulated voice panel, meter and transcript review')
    parser.add_argument('--workspace-tools', action='store_true', help='Enable read-only tools in live mode')
    parser.add_argument('--session', choices=('preview','activity','voice'), help='Keep separate review sessions')
    parser.add_argument('--attach',action='store_true',help='Start or resume the preview and attach in this terminal')
    args = parser.parse_args(argv)
    if shutil.which('tmux') is None:
        parser.error('tmux is required')
    if args.live and args.layout != 'conversation':
        parser.error('--live uses the conversation layout')
    if args.voice and (args.live or args.layout != 'conversation'):
        parser.error('--voice uses the mock conversation layout')
    if args.session=='voice' and not args.voice and not args.stop:
        parser.error('Use --voice for the voice session')
    if args.workspace_tools and not args.live:parser.error('--workspace-tools requires --live')
    if args.attach and not sys.stdin.isatty():parser.error('--attach requires a terminal')
    session=args.session or ('voice' if args.voice else 'preview')
    exists = subprocess.run(
        [*BASE, 'has-session', '-t', session], capture_output=True,
    ).returncode == 0
    if args.stop:
        if exists:
            subprocess.run([*BASE, 'kill-session', '-t', session], check=True)
        print('Preview session closed.')
        return 0
    state=pane_state(session) if exists else None
    starting=not exists or bool(state and state.startswith('1:')) or ended_at_shell(session)
    if starting:
        if importlib.util.find_spec('prompt_toolkit') is None:
            parser.error('Use the preview virtual environment; see README.md')
        project = Path(__file__).resolve().parent
        entry = 'voice_preview.py' if args.voice else 'live.py' if args.live else 'conversation.py' if args.layout == 'conversation' else 'main.py'
        command = shlex.join([
            sys.executable, '-B', str(project / entry), '--color', args.color,
        ] + (['--workspace-tools'] if args.workspace_tools else []))
        shell = shell_command(command)
        # Retain even a failed outer shell. Only this private tmux server reads
        # this configuration; ordinary user tmux settings remain untouched.
        TMUX_CONFIG.parent.mkdir(parents=True,exist_ok=True)
        TMUX_CONFIG.write_text('set-option -g status off\nset-window-option -g remain-on-exit failed\n')
        if exists:
            subprocess.run([*BASE,'set-window-option','-t',session+':0','remain-on-exit','failed'],check=True)
            subprocess.run([*BASE,'respawn-pane','-k','-t',session+':0.0','-c',str(project.parents[1]),shell],check=True)
        else:
            subprocess.run([*BASE,'-f',str(TMUX_CONFIG),'new-session','-d','-s',session,
                '-x','80','-y','24','-c',str(project.parents[1]),shell],check=True)
        subprocess.run([*BASE,'set-window-option','-t',session+':0','remain-on-exit','failed'],check=True)
        subprocess.run([*BASE, 'set-option', '-g', 'status', 'off'], check=True)
        ready=wait_ready(session,entry)
        if not ready:
            print('Preview has not become ready. Its pane is retained for inspection.',file=sys.stderr)
            print('Attach: '+shlex.join([*BASE,'attach-session','-t',session]),file=sys.stderr)
            if not args.attach:return 1
    else:print('Existing session preserved.')
    print('Local preview session: '+session)
    print('Attach: ' + shlex.join([*BASE, 'attach-session', '-t', session]))
    print('Detach: Ctrl-B, then D.  Quit the UI: /exit or Ctrl-D.')
    if args.attach:
        sys.stdout.flush();sys.stderr.flush()
        os.execvp('tmux',[*BASE,'attach-session','-t',session])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
