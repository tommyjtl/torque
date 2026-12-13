"""Check the visual hierarchy and input focus in a real, isolated tmux terminal."""
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time

from test_tmux import stable_modes


with tempfile.TemporaryDirectory(prefix='torque-layout-check-') as temporary:
    directory = Path(temporary)
    base = ['tmux', '-S', str(directory / 'tmux.sock')]
    target = 'layout:0.0'

    def tmux(*args):
        return subprocess.check_output([*base, *args], text=True)

    def screen():
        return tmux('capture-pane', '-p', '-t', target)

    def literal(text):
        tmux('send-keys', '-t', target, '-l', text)

    def key(name):
        tmux('send-keys', '-t', target, name)

    def wait(predicate, seconds=8):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            captured = screen()
            if predicate(captured):
                return captured
            time.sleep(.04)
        raise AssertionError('Layout condition timed out:\n' + screen())

    tmux('-f', '/dev/null', 'new-session', '-d', '-s', 'layout', '-x', '80', '-y', '24',
         'env HISTFILE=/dev/null /bin/bash --noprofile --norc')
    try:
        tmux('set-option', '-g', 'status', 'off')
        before, after = directory / 'before', directory / 'after'
        command = (
            'stty -g > ' + shlex.quote(str(before)) + '; ' +
            shlex.join([sys.executable, '-B', str(Path(__file__).with_name('conversation.py')), '--color', 'always']) +
            '; torque_preview_exit=$?; stty -g > ' + shlex.quote(str(after)) +
            '; printf "\\nLAYOUT_RESULT=%s\\n" "$torque_preview_exit"'
        )
        literal(command)
        key('Enter')
        idle = wait(lambda s: 'Ask Torque to do something' in s)
        assert idle.splitlines()[21].startswith('> '), idle
        literal('Build me a fractal tree')
        key('Enter')
        working = wait(lambda s: 'Working' in s)
        lines = working.splitlines()
        submitted = next(i for i, line in enumerate(lines) if 'Build me a fractal tree' in line)
        activity = next(i for i, line in enumerate(lines) if 'Working' in line)
        assert submitted < activity < 20, working
        assert lines[21].startswith('> Draft your next message'), working
        assert not any(re.fullmatch(r'\s*─+\s*', line) for line in lines), working
        literal('next draft')
        key('Enter')
        finished = wait(lambda s: 'Worked for' in s and 'Enter send' in s)
        assert '• This is a simulated reply' in finished, finished
        assert finished.splitlines()[21].startswith('> next draft'), finished
        assert finished.count('Build me a fractal tree') == 1, finished
        colored = tmux('capture-pane', '-p', '-e', '-t', target)
        assert '\x1b[48;5;' in colored, colored

        tmux('resize-window', '-t', 'layout:0', '-x', '40', '-y', '16')
        narrow = wait(lambda s: len(s.splitlines()) == 16 and '> next draft' in s)
        assert narrow.splitlines()[13].startswith('> next draft'), narrow
        key('C-c')
        literal('\x1b[200~first line\n界 and café\x1b[201~')
        pasted = wait(lambda s: '界 and café' in s)
        assert pasted.splitlines()[12].startswith('> first line'), pasted
        for _ in range(4):
            key('PPage')
        old = wait(lambda s: 'History' in s and 'Model' in s)
        assert 'first line' in old and '界 and café' in old, old
        for _ in range(5):
            key('NPage')
        wait(lambda s: 'History ·' not in s)

        key('F2')
        wait(lambda s: 'Choose model' in s)
        key('Down')
        key('Enter')
        chosen = wait(lambda s: 'Preview model selected' in s)
        assert 'first line' in chosen and '界 and café' in chosen, chosen
        key('F2')
        key('Down')
        key('Escape')
        wait(lambda s: 'Model selection cancelled' in s)

        key('C-c')
        literal('/approve')
        key('Enter')
        literal('preserve me')
        decision = wait(lambda s: 'Decision ·' in s)
        assert 'preserve me' not in decision, decision
        assert any(line.startswith('> yes / no') for line in decision.splitlines()), decision
        literal('no')
        key('Enter')
        restored = wait(lambda s: '> preserve me' in s and 'Enter send' in s)
        assert restored.splitlines()[13].startswith('> preserve me'), restored

        key('C-c')
        literal('/voice')
        key('Enter')
        wait(lambda s: 'Listening' in s)
        key('Enter')
        wait(lambda s: 'Review ·' in s and 'Show the heart animation' in s)
        key('C-c')
        literal('/exit')
        key('Enter')
        wait(lambda s: re.search(r'^LAYOUT_RESULT=0$', s, re.M))
        assert stable_modes(before.read_text()) == stable_modes(after.read_text())
        print('Conversation layout passed: message/reply order, fixed composer, safe drafts,\n'
              '40-column wrapping, history scrolling, approval/voice focus and terminal restoration.')
    finally:
        subprocess.run([*base, 'kill-server'], check=True, capture_output=True)
