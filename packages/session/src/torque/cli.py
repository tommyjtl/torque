"""Torque terminal frontend. Disconnecting the frontend does not resend a turn."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import signal
from .protocol import Connection
from . import control_cli
from .terminal import Spinner,PROMPT,brand,label
from . import terminal


def show(connection, cursor, *, interactive, epoch=None,active=True):
    answered = set()
    partial=False;failed=False;streaming=False
    with Spinner('Working',active=active) as spinner:
        while True:
            batch = connection.request('events', after=cursor)
            if epoch and epoch != batch['epoch']:
                raise RuntimeError('Torque restarted. Inspect torque status before resuming; no prompt was resent.')
            epoch = batch['epoch']
            if batch['session'].get('activity'):terminal.trace(batch['session']['activity'])
            if batch['session']['active'] and not streaming and not failed:spinner.resume()
            if batch['gap']:
                spinner.pause()
                print('\n[Some earlier output is unavailable; current state was refreshed.]')
                partial=False;streaming=False
                if batch['session']['active'] and not failed:spinner.resume()
            for event in batch['events']:
                if event['type'] == 'engine.output':
                    output = event['event']
                    if output['type'] == 'text_delta':
                        spinner.pause()
                        if not terminal.assistant_delta(output['delta']):print(output['delta'], end='', flush=True)
                        streaming=True
                        if output['delta']:partial=not output['delta'].endswith('\n')
                    elif output['type'] in ('tool_start','tool_end') and batch['session']['active'] and not failed:
                        spinner.resume(new_line=partial);partial=False;streaming=False
                elif event['type'] == 'worker.error':
                    spinner.pause();failed=True
                    print('\nEngine error: ' + event['error']);partial=False
            cursor = batch['cursor']
            for pending in batch['session']['pending']:
                token = pending['request_id']
                if token in answered:continue
                spinner.pause()
                if not terminal.approval_action(pending):
                    print('\nApprove ' + pending['tool'] + ': ' + json.dumps(pending['arguments'], ensure_ascii=False))
                allow = interactive and terminal.read_input('Run this exact action once? [y/N] ',kind='approval').strip().lower() == 'y'
                connection.request('approve', request_id=token, session_id=pending['session_id'], allow=allow)
                answered.add(token);partial=False;streaming=False
                if batch['session']['active'] and not failed:spinner.resume()
            if not batch['session']['active']:
                terminal.turn_finished()
                spinner.pause();print()
                return batch['session']
            time.sleep(0.15)


def interrupt_in_chat(connection):
    # A signal may interrupt a partial socket read; discard that stream first.
    connection.reconnect()
    print('\nStopping active work and resetting outputs…', flush=True)
    with control_cli.timeout(connection, 65):
        result = connection.request('reset', blank=False)
    state = connection.request('status')
    if state.get('activity'):terminal.trace(state['activity'])
    if result['passed']:
        print('Work stopped; managed outputs reset to standby.')
    else:
        print('Work stopped; output reset incomplete: ' + result.get('error', 'readback failed'))
    return state


def chat_turn(connection, cursor, *, epoch):
    try:
        return show(connection, cursor, interactive=True, epoch=epoch)
    except KeyboardInterrupt:
        return interrupt_in_chat(connection)


def interactive(connection,state,args):
    if terminal.frontend() is None:
        print(brand(state['model'])+'\n'+label('Workspace')+' '+state['workspace'])
        print(label('Device')+' '+('ready' if state['device']['ready'] else str(state['device']['error'])))
    print('/help for commands. Ctrl-C stops work and resets outputs; /exit leaves chat.' if terminal.frontend() is None else
          '/help for commands · /exit leaves')
    if state['active']:state=chat_turn(connection,0,epoch=state['epoch'])
    resume=state['session_id'] is not None
    voice=None;pending_draft=None;handlers={};auto_record=False
    try:
        if args.voice:
            from .voice import VoiceSession,VoiceBusy,review
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                raise ValueError('--voice requires an interactive terminal; use ssh -t remotely')
            if terminal.frontend() is None:
                for number in (signal.SIGTERM,signal.SIGHUP):
                    handlers[number]=signal.signal(number,lambda value,_frame:sys.exit(128+value))
            voice=VoiceSession(connection,state)
            try:voice.start();auto_record=True
            except KeyboardInterrupt:
                voice.discard();auto_record=False
                if not terminal.voice_state('paused','input discarded'):
                    print('Recording paused; Enter resumes or type a message.',flush=True)
            if terminal.frontend() is None:
                print('Voice starts automatically · Enter finishes recording · Ctrl-C pauses for typed input.',flush=True)
        while True:
            from_voice=False
            try:
                if voice:
                    if pending_draft is None:voice.ready()
                    else:voice.claim();voice.phase('done')
                if pending_draft is not None:
                    draft,pending_draft=pending_draft,None
                    prompt=review(draft);from_voice=True
                elif voice and auto_record:
                    auto_record=False
                    draft=voice.collect()
                    if not draft:
                        if not terminal.voice_state('empty'):
                            print('Recording paused. Press Enter to try again, type a message, or /exit.',flush=True)
                        continue
                    prompt=review(draft);from_voice=True
                else:
                    prompt=terminal.read_input('\n'+PROMPT).strip()
                    if not prompt and voice:
                        draft=voice.collect()
                        if not draft:continue
                        prompt=review(draft);from_voice=True
            except EOFError:break
            except KeyboardInterrupt:
                if voice:voice.discard()
                pending_draft=None;auto_record=False
                if not voice or not terminal.voice_state('paused','input discarded'):
                    print('\nInput discarded. Recording paused; Enter resumes or type a message.',flush=True)
                continue
            except (RuntimeError,OSError,ValueError) as error:
                if voice and isinstance(error,VoiceBusy):
                    if not terminal.voice_state('paused','draft retained; finish current work before recording'):
                        print('torque: '+str(error),file=sys.stderr)
                    continue
                print('torque: '+str(error),file=sys.stderr)
                if voice:
                    voice.close()
                    try:current=connection.request('status')
                    except (RuntimeError,OSError,ValueError):
                        print('Connection lost. Reopen Torque; no draft was resent.',file=sys.stderr)
                        return 1
                    if current['epoch']!=state['epoch']:
                        print('Torque restarted. Reopen Torque; no draft was resent.',file=sys.stderr)
                        return 1
                    if not terminal.voice_state('voice-error'):
                        print('Voice input paused; Enter retries or type a message.',flush=True)
                continue
            if not prompt:
                if from_voice:terminal.voice_state('paused','empty transcript discarded')
                continue
            if not from_voice:
                if prompt in ('/quit','/exit'):break
                if prompt=='/help':
                    print('/new starts a conversation; /status shows readiness; /model chooses a model; /reset restores outputs.\n'
                          'Ctrl-C stops active work and resets outputs; /exit or Ctrl-D leaves chat.\n'
                          'Auto permits routine board/project tools; broader shell commands require approval.\n'
                          'Use --permissions ask or full to choose an explicit policy.')
                    if voice:print('Recording starts automatically on entry/after a reply. Enter finishes; review then Enter sends. Ctrl-C pauses; empty Enter resumes.')
                    continue
                if prompt=='/new':resume=False;continue
                if prompt=='/status':print(json.dumps(connection.request('status'),indent=2));continue
            try:
                if not from_voice and prompt.startswith('/'):
                    if control_cli.slash(connection,prompt) is None:print('Unknown command. Run /help.')
                    continue
                extra={}
                if voice:
                    voice.before_send();extra['expected_epoch']=voice.epoch
                reply=connection.request('prompt',prompt=prompt,resume=resume,permissions=args.permissions,**extra)
                resume=True
                result=chat_turn(connection,reply['cursor'],epoch=state['epoch'])
                auto_record=bool(voice and result.get('outcome')=='end_turn')
                if voice and not auto_record:terminal.voice_state('paused','agent work ended; Enter resumes')
            except KeyboardInterrupt:
                interrupt_in_chat(connection)
                if voice:terminal.voice_state('paused','agent work stopped; Enter resumes')
            except (RuntimeError,OSError,ValueError) as error:
                print('torque: '+str(error),file=sys.stderr)
                if from_voice:
                    if isinstance(error,VoiceBusy) or str(error) in (
                            'A turn is running; attach or cancel it first','Work is active; wait or cancel first'):
                        pending_draft=prompt
                        print('Draft retained. Review it and press Enter when ready to try sending again.',flush=True)
                    else:
                        print('The draft was not automatically resent. Check torque status before sending it again.\nDraft: '+prompt,flush=True)
                        return 1
        return 0
    finally:
        if voice:voice.close()
        for number,handler in handlers.items():signal.signal(number,handler)


def main(argv=None):
    from .runtime import process_lease
    try:
        with process_lease():
            return _main(argv)
    except (RuntimeError,OSError,ValueError) as error:
        print('torque: '+str(error),file=sys.stderr)
        return 1


def _main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command')
    from . import update
    update.add_commands(sub)
    control_cli.add_commands(sub)
    parser.add_argument('--permissions', choices=['auto', 'ask', 'full'], default=None,
                        help='Turn/session policy; auto runs routine board/workspace actions')
    parser.add_argument('--voice',action='store_true',help='Interactive local speech input with editable transcript review')
    parser.add_argument('--desktop',action='store_true',help='Open the native voice desktop agent on this machine')
    parser.add_argument('--plain',action='store_true',help='Use the original line-oriented interactive interface')
    for name in ('status', 'doctor'):
        sub.add_parser(name).add_argument('--json', action='store_true')
    ask = sub.add_parser('ask')
    ask.add_argument('prompt')
    ask.add_argument('--resume', action='store_true')
    ask.add_argument('--permissions', choices=['auto', 'ask', 'full'], default=argparse.SUPPRESS)
    sub.add_parser('attach')
    sub.add_parser('cancel')
    device = sub.add_parser('device')
    device.add_argument('action', choices=['snapshot', 'health'])
    run = sub.add_parser('run')
    run.add_argument('script', type=Path)
    run.add_argument('arguments', nargs=argparse.REMAINDER)
    example = sub.add_parser('example', help='List or run bundled examples')
    example.add_argument('--mode', default='run', help='Launch mode from the manifest; place before SLUG')
    example.add_argument('slug', nargs='?')
    example.add_argument('arguments', nargs=argparse.REMAINDER, help='Arguments forwarded to the example')
    args = parser.parse_args(argv)
    if args.desktop and (args.command or args.voice or args.plain):parser.error('--desktop is a separate frontend, without another subcommand')
    if args.voice and args.command:parser.error('--voice is for interactive chat, without a subcommand')
    try:
        if args.desktop:
            with Connection() as connection:state=connection.request('status')
            if state.get('desktop',{}).get('schema_version')!=1:raise RuntimeError('Desktop runtime is unavailable; install the reviewed Torque desktop update')
            workspace=Path(state['workspace']);script=workspace/'projects/desktop-control/native-voice/main.py'
            interpreter=workspace/'projects/live-voice-orb-2026-11-06/venv/bin/python'
            if not script.is_file() or not interpreter.is_file():raise RuntimeError('The native desktop project or existing voice interpreter is unavailable')
            extra=['--permissions',args.permissions] if args.permissions else []
            return subprocess.call(['/usr/local/bin/torque','run',str(script),'--live','--python',str(interpreter),*extra])
        if args.command == 'update':
            return update.dispatch(args)
        if args.command == 'example':
            from . import examples
            if args.slug is None:
                if args.mode != 'run':
                    raise ValueError('Select an example slug when using --mode')
                catalog = examples.discover()
                for entry in catalog.values():
                    print(f'{entry.slug:24} {entry.title} [{", ".join(entry.modes)}]\n  {entry.description}')
                return 0
            forwarded = args.arguments[1:] if args.arguments[:1] == ['--'] else args.arguments
            return examples.run(args.slug, forwarded, mode=args.mode)
        with Connection() as connection:
            state = connection.request('status')
            if args.command in ('model', 'reset'):
                return control_cli.run(connection, args)
            if args.command in ('status', 'doctor'):
                if args.json:
                    print(json.dumps(state, indent=2))
                else:
                    print(brand(state['model']))
                    if state.get('release_id'):
                        print('Release: ' + state['release_id'])
                    print(label('Workspace')+' '+state['workspace'])
                    print(label('Device')+' '+('ready' if state['device']['ready'] else state['device']['error']))
                    if state['device'].get('reset_fault'):
                        print('Outputs: reset verification failed; automatic repaint is suspended.')
                    print('Session: ' + state['outcome'])
                    if state.get('maintenance'):
                        print('Control operation: ' + state['maintenance'])
                    if not state['credential_ready']:
                        print('Credential: ' + state['credential_error'])
                    print('Permissions: ' + state['permission_mode'] + '; model requests start only when prompted.')
                return 0 if state['device']['ready'] else 1
            if args.command == 'run':
                path = (Path.cwd() / args.script).resolve()
                if not path.is_relative_to(Path(state['workspace']) / 'projects'):
                    raise ValueError('Run user programs from the Torque projects directory')
                env = os.environ.copy()
                for name in list(env):
                    if name.endswith(('_API_KEY', '_TOKEN', '_SECRET', '_PASSWORD')):
                        env.pop(name)
                from .runtime import pinned_python, process_lease
                with process_lease(live=True) as descriptors:
                    options = {'pass_fds': descriptors} if descriptors else {}
                    return subprocess.call([pinned_python(), str(path), *args.arguments], env=env, cwd=path.parent, **options)
            if args.command == 'device':
                print(json.dumps(connection.request('device', operation=args.action, arguments={}), indent=2))
                return 0
            if args.command == 'cancel':
                connection.request('cancel')
                print('Cancellation requested.')
                return 0
            if args.command == 'attach':
                show(connection, 0, interactive=sys.stdin.isatty(), epoch=state['epoch'],active=state['active'])
                return 0
            if args.command == 'ask':
                reply = connection.request('prompt', prompt=args.prompt, resume=args.resume, permissions=args.permissions)
                result = show(connection, reply['cursor'], interactive=sys.stdin.isatty(), epoch=state['epoch'])
                return 0 if result['outcome'] == 'end_turn' else 1
            if not args.plain and terminal.capable(sys.stdin) and terminal.capable(sys.stdout):
                try:from . import tui
                except ModuleNotFoundError as error:
                    if error.name not in ('prompt_toolkit','wcwidth'):raise
                else:
                    if tui.supported():return tui.run(connection,state,args,interactive)
            return interactive(connection,state,args)
        return 0
    except KeyboardInterrupt:
        if args.command in ('run','example'):
            print('\nProgram stopped; cleanup is handled by the program.')
            return 130
        if args.command == 'model' and getattr(args, 'model_action', None) != 'test':
            print('\nModel command interrupted.')
            return 130
        try:
            with Connection() as control, control_cli.timeout(control, 65):
                if args.command == 'model':
                    control.request('cancel')
                    print('\nModel probe cancelled.')
                else:
                    result = control.request('reset', blank=False)
                    print('\nWork stopped; outputs reset to standby.' if result['passed'] else
                          '\nWork stopped; output reset incomplete: ' + result.get('error', 'readback failed'))
        except (RuntimeError, OSError):
            print('\nCould not confirm cancellation. Inspect torque status.')
        return 130
    except (RuntimeError, OSError, ValueError) as error:
        print('torque: ' + str(error), file=sys.stderr)
        if args.command == 'doctor':
            print('Check systemctl status torque.service and ~/.config/torque/settings.json.\n'
                  'Run setup privately for a missing credential; never print its value.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
