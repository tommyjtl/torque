"""Real terminal checks of the production voice flow using the synthetic fixture."""
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time
from test_tmux import stable_modes


def check():
    with tempfile.TemporaryDirectory(prefix='torque-production-voice-') as directory:
        root=Path(directory);base=['tmux','-S',str(root/'tmux.sock')];target='voice:0.0'
        def tmux(*args):return subprocess.check_output([*base,*args],text=True)
        def screen(color=False):return tmux('capture-pane','-p',*(['-e'] if color else []),'-t',target)
        def key(value):tmux('send-keys','-t',target,value)
        def literal(value):tmux('send-keys','-t',target,'-l',value)
        def wait(predicate):
            deadline=time.monotonic()+12
            while time.monotonic()<deadline:
                value=screen()
                if predicate(value):return value
                time.sleep(.035)
            raise AssertionError('Production voice condition timed out:\n'+screen())
        fixture=Path(__file__).with_name('production_voice_fixture.py')
        tmux('-f','/dev/null','new-session','-d','-s','voice','-x','80','-y','24',
             'env HISTFILE=/dev/null /bin/bash --noprofile --norc')
        try:
            tmux('set-option','-g','status','off')
            before,after=root/'before',root/'after'
            def launch(scenario):
                command=('stty -g > '+shlex.quote(str(before))+'; '+
                    shlex.join(['env','-u','NO_COLOR',sys.executable,'-B',str(fixture),'--scenario',scenario])+
                    '; fixture_result=$?; stty -g > '+shlex.quote(str(after))+
                    '; printf "\\nFIXTURE_RESULT=%s\\n" "$fixture_result"')
                literal(command);key('Enter')
                return wait(lambda s:'Speak now' in s)
            def close():
                key('C-c');wait(lambda s:'Voice paused' in s)
                literal('/exit');key('Enter')
                wait(lambda s:re.search(r'^FIXTURE_RESULT=0$',s,re.M))
                assert stable_modes(before.read_text())==stable_modes(after.read_text())
            capture=launch('voice')
            assert not any(line.startswith('> ') for line in capture.splitlines()),capture
            wait(lambda s:'CLIPPING' in s)
            assert '\x1b[38;5;141m' in screen(True)
            key('Enter');wait(lambda s:'Recognizing local speech' in s)
            review=wait(lambda s:'Review transcript' in s)
            assert '> Hello this is a local voice check' in review,review
            assert 'Opening sweep' not in review and 'Recording ended' not in review,review
            key('C-a');key('C-k');literal('reviewed production message');key('Enter')
            wait(lambda s:'Working' in s);literal('typed ahead');key('Enter')
            retained=wait(lambda s:'Voice paused' in s and 'Fixture reply received.' in s)
            assert '> typed ahead' in retained,retained
            close()

            tmux('resize-window','-t','voice:0','-x','40','-y','16')
            quiet=launch('silence')
            assert '█' not in next(line for line in quiet.splitlines() if 'Mic ' in line),quiet
            key('Enter');wait(lambda s:'No clear speech detected' in s)
            key('Enter');wait(lambda s:'Speak now' in s);key('Enter')
            wait(lambda s:'Review transcript' in s)
            # Restore dimensions before checking terminal mode equality.
            tmux('resize-window','-t','voice:0','-x','80','-y','24')
            close()

            launch('error');key('Enter')
            failure=wait(lambda s:'Voice input failed' in s)
            assert 'Enter retries' in failure,failure
            key('Enter');wait(lambda s:'Speak now' in s);key('Enter')
            wait(lambda s:'Review transcript' in s);close()
            print('Production voice tmux passed: real capture/progress/controller path with synthetic input,\n'
                  'raw clipping meter, hidden editor, review/edit, retained typeahead, silence and error\n'
                  'retry, 80×24 and 40×16 layout and restored terminal modes. No live audio or board.')
        finally:subprocess.run([*base,'kill-server'],check=True,capture_output=True)


if __name__=='__main__':check()
