"""Real-terminal checks on a temporary tmux socket; never touches other sessions."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import termios
import time

from main import FRAMES, REPLY


def stable_modes(value):
    # Darwin clears PENDIN when queued input is consumed. It describes pending
    # input reprinting, not a persistent echo/canonical/signal mode change.
    return re.sub(
        r'lflag=([0-9a-f]+)',
        lambda match: 'lflag=' + format(
            int(match.group(1), 16) & ~getattr(termios, 'PENDIN', 0), 'x',
        ),
        value,
    )


def check():
    project = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix='torque-tui-test-') as temporary:
        directory = Path(temporary)
        base = ['tmux', '-S', str(directory / 'tmux.sock')]
        target = 'test:0.0'

        def tmux(*args):
            return subprocess.check_output([*base, *args], text=True)

        def capture(*, history=False, color=False):
            args = ['capture-pane', '-p', '-t', target]
            if history:
                args.extend(['-S', '-', '-J'])
            if color:
                args.append('-e')
            return tmux(*args)

        def literal(text):
            tmux('send-keys', '-t', target, '-l', text)

        def key(name):
            tmux('send-keys', '-t', target, name)

        def wait(predicate, timeout=8):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                screen = capture()
                if predicate(screen):
                    return screen
                time.sleep(0.04)
            raise AssertionError('Terminal condition timed out:\n' + capture())

        tmux('-f', '/dev/null', 'new-session', '-d', '-s', 'test',
             '-x', '80', '-y', '24', 'env HISTFILE=/dev/null /bin/bash --noprofile --norc')
        try:
            tmux('set-option', '-g', 'status', 'off')
            before, after = directory / 'before', directory / 'after'
            # The surrounding Bash session records the actual terminal modes.
            command = (
                'stty -g > ' + shlex.quote(str(before)) + '; ' +
                shlex.join([sys.executable, '-B', str(project / 'main.py'), '--color', 'always']) + '; ' +
                'stty -g > ' + shlex.quote(str(after))
            )
            literal(command)
            key('Enter')
            wait(lambda s: 'Ready' in s)
            colored = capture(color=True)
            assert '\x1b[38;5;141mModel' in colored, colored
            assert '\x1b[38;5;141m> ' in colored, colored

            literal('hello preview')
            key('Enter')
            first = wait(lambda s: 'Working' in s)
            first_frame = next(c for c in FRAMES if c in first)
            wait(lambda s: 'Working' in s and any(c in s for c in FRAMES if c != first_frame))
            literal('draft kept')
            key('Enter')
            wait(lambda s: 'Ready' in s)
            assert '> draft kept' in capture(), capture()
            history = ' '.join(capture(history=True).split())
            assert history.count(REPLY) == 1, history
            key('C-c')

            tmux('resize-window', '-t', 'test:0', '-x', '40', '-y', '16')
            wait(lambda s: 'Ready' in s)
            literal('\x1b[200~first line\nsecond line 界é\x1b[201~')
            screen = wait(lambda s: 'second line' in s)
            assert 'first line' in screen and 'second line 界é' in screen, screen
            key('C-c')
            literal('/approve')
            key('Enter')
            literal('preserved draft')
            wait(lambda s: 'Allow?' in s)
            literal('no')
            key('Enter')
            screen = wait(lambda s: 'Ready' in s)
            assert 'preserved draft' in screen, screen
            key('C-c')

            literal('/voice')
            key('Enter')
            wait(lambda s: 'Listening' in s)
            key('Enter')
            wait(lambda s: 'Recognizing speech' in s)
            screen = wait(lambda s: 'Review transcript' in s)
            assert 'Show the heart animation' in screen, screen
            key('C-c')
            literal('/error')
            key('Enter')
            wait(lambda s: 'Working' in s)
            literal('recoverable draft')
            screen = wait(lambda s: 'Turn failed' in s)
            assert 'recoverable draft' in screen, screen
            key('C-c')

            # Restore dimensions before comparing terminal modes (which can
            # include platform-specific size fields).
            tmux('resize-window', '-t', 'test:0', '-x', '80', '-y', '24')
            literal('/exit')
            key('Enter')
            wait(lambda s: 'Preview closed.' in s)
            deadline = time.monotonic() + 2
            while (not after.exists() or not after.stat().st_size) and time.monotonic() < deadline:
                time.sleep(0.02)
            assert after.exists(), 'The app did not return to Bash'
            assert stable_modes(before.read_text()) == stable_modes(after.read_text()), (
                'Terminal modes differ:\nbefore: ' + before.read_text() +
                '\nafter: ' + after.read_text()
            )
            tmux('new-session', '-d', '-s', 'monochrome', '-x', '40', '-y', '16',
                 shlex.join(['env', 'NO_COLOR=1', sys.executable, '-B', str(project / 'main.py')]))
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                monochrome = tmux('capture-pane', '-p', '-e', '-t', 'monochrome:0.0')
                if 'Ready' in monochrome:
                    break
                time.sleep(0.04)
            else:
                raise AssertionError('Monochrome preview did not start')
            assert '\x1b' not in monochrome, monochrome
            print(json.dumps({
                'result': 'passed', 'terminal_sizes': ['80x24', '40x16'],
                'checks': ['purple header/prompt', 'spinner motion', 'unsent typeahead',
                           'one committed reply', 'multiline Unicode paste', 'approval focus',
                           'voice review', 'error draft preservation', 'terminal restoration',
                           'NO_COLOR on a real terminal'],
            }, indent=2))
        finally:
            subprocess.run([*base, 'kill-server'], check=True, capture_output=True)


if __name__ == '__main__':
    check()
