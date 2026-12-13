"""Exercise the voice panel in a real local terminal, with synthetic PCM only."""
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time

from main import FRAMES
from test_tmux import stable_modes


def check():
    project = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix='torque-voice-terminal-') as directory:
        root = Path(directory)
        base = ['tmux', '-S', str(root / 'tmux.sock')]
        target = 'voice:0.0'

        def tmux(*args):
            return subprocess.check_output([*base, *args], text=True)

        def screen(color=False):
            return tmux('capture-pane', '-p', *(['-e'] if color else []), '-t', target)

        def key(name):
            tmux('send-keys', '-t', target, name)

        def literal(text):
            tmux('send-keys', '-t', target, '-l', text)

        def wait(predicate, seconds=8):
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                captured = screen()
                if predicate(captured):
                    return captured
                time.sleep(.035)
            raise AssertionError('Voice terminal condition timed out:\n' + screen())

        tmux('-f', '/dev/null', 'new-session', '-d', '-s', 'voice', '-x', '80', '-y', '24',
             '-c', str(project), 'env HISTFILE=/dev/null /bin/bash --noprofile --norc')
        try:
            tmux('set-option', '-g', 'status', 'off')
            before, after = root / 'before', root / 'after'
            run = shlex.join([sys.executable, '-B', '-c',
                'import asyncio; from voice_preview import VoicePreview; '
                'asyncio.run(VoicePreview(speed=.35, color=True).run())'])
            command = ('stty -g > ' + shlex.quote(str(before)) + '; ' + run +
                       '; voice_result=$?; stty -g > ' + shlex.quote(str(after)) +
                       '; printf "\\nVOICE_RESULT=%s\\n" "$voice_result"')
            literal(command);key('Enter')
            wait(lambda s: 'Voice paused' in s)
            key('Enter')
            listening = wait(lambda s: 'Speak now' in s)
            assert not any(line.startswith('> ') for line in listening.splitlines()), listening
            assert 'Mic ' in listening and 'simulated' in listening, listening
            wait(lambda s: '█' in next((line for line in s.splitlines() if 'Mic ' in line), ''))
            colored = screen(True)
            assert '\x1b[38;5;141m' in colored, colored
            key('Enter')
            first = wait(lambda s: 'Recognizing local speech' in s)
            first_frame = next(c for c in FRAMES if c in first)
            wait(lambda s: 'Recognizing local speech' in s and
                 any(c in s for c in FRAMES if c != first_frame))
            review = wait(lambda s: 'Review transcript' in s)
            assert 'Show the heart animation' in review, review
            assert not any('> Show the heart animation' in line for line in review.splitlines()[:-5]), review
            key('C-a');key('C-k');literal('edited local transcript');key('Enter')
            wait(lambda s: 'Working' in s)
            literal('unsent draft');key('Enter')
            retained = wait(lambda s: 'typed draft retained' in s)
            assert '> unsent draft' in retained, retained
            assert '• Preview reply:' in retained, retained

            key('C-c');literal('/clip');key('Enter')
            wait(lambda s: 'CLIPPING' in s)
            key('C-c')
            wait(lambda s: 'Voice paused' in s)

            tmux('resize-window', '-t', 'voice:0', '-x', '40', '-y', '16')
            literal('/silence');key('Enter')
            silent = wait(lambda s: 'Speak now' in s)
            assert '█' not in next(line for line in silent.splitlines() if 'Mic ' in line), silent
            key('Enter')
            empty = wait(lambda s: 'No speech detected' in s)
            assert '> Type a message' in empty, empty

            literal('/error');key('Enter')
            wait(lambda s: 'Speak now' in s);key('Enter')
            failure = wait(lambda s: 'Recognition failed' in s)
            assert 'Enter resumes' in failure, failure
            key('Enter')
            wait(lambda s: 'Speak now' in s);key('Enter')
            wait(lambda s: 'Review transcript' in s)
            key('C-c')
            literal('\x1b[200~first line\n界 and café\x1b[201~')
            pasted = wait(lambda s: '界 and café' in s)
            assert '> first line' in pasted, pasted
            key('C-c')

            tmux('resize-window', '-t', 'voice:0', '-x', '80', '-y', '24')
            literal('/exit');key('Enter')
            wait(lambda s: re.search(r'^VOICE_RESULT=0$', s, re.M))
            assert stable_modes(before.read_text()) == stable_modes(after.read_text())
            print('Voice tmux passed: hidden capture editor, measured fixture meter, purple spinner,\n'
                  'editable review, unsent typeahead, clipping, silence/error retry, 40×16 layout,\n'
                  'Unicode paste and clean terminal restoration. No live microphone or model.')
        finally:
            subprocess.run([*base, 'kill-server'], check=True, capture_output=True)


if __name__ == '__main__':
    check()
