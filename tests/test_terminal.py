"""Spinner redraws and cleanup must not disturb streamed text or approval input."""
import argparse
import contextlib
import io
import os
from pathlib import Path
import re
import sys
import threading
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'packages/session/src'),str(ROOT/'packages/device/src')]
from torque import cli,terminal,voice

ANSI=re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')


class Tty(io.StringIO):
    encoding='utf-8'
    def isatty(self):return True


class TerminalTests(unittest.TestCase):
    def test_purple_header_and_plain_ascii_prompt(self):
        state={'model':'fixture/model','workspace':'/workspace','device':{'ready':True},'active':False,'session_id':None}
        args=argparse.Namespace(voice=False,permissions=None)
        out=Tty()
        with patch.dict(os.environ,{'TERM':'xterm-256color'},clear=True),contextlib.redirect_stdout(out), \
             patch('builtins.input',return_value='/exit') as prompt:
            self.assertEqual(cli.interactive(Mock(),state,args),0)
        self.assertIn(terminal.PURPLE+'Torque · fixture/model'+terminal.RESET,out.getvalue())
        self.assertIn(terminal.PURPLE+'Workspace:'+terminal.RESET+' /workspace',out.getvalue())
        self.assertIn(terminal.PURPLE+'Device:'+terminal.RESET+' ready',out.getvalue())
        prompt.assert_called_once_with('\n> ')
        with contextlib.redirect_stdout(io.StringIO()),patch('builtins.input',return_value='draft') as prompt:
            self.assertEqual(voice.review('draft'),'draft')
        prompt.assert_called_once_with('> ')

    def test_non_tty_dumb_and_no_color_respect_plain_output(self):
        for stream,env in ((io.StringIO(),{'TERM':'xterm'}),(Tty(),{'TERM':'dumb'})):
            with patch.dict(os.environ,env,clear=True),contextlib.redirect_stdout(stream):
                self.assertEqual(terminal.brand('model'),'Torque · model')
                with terminal.Spinner(stream=stream) as spinner:spinner.tick()
            self.assertEqual(stream.getvalue(),'')
        with patch.dict(os.environ,{'TERM':'xterm','NO_COLOR':'1'},clear=True):
            self.assertEqual(terminal.purple('test',Tty()),'test')

    def test_redraws_share_one_row_and_preserve_elapsed_time_when_narrow(self):
        out=Tty();now=[10.];width=[40]
        spinner=terminal.Spinner('Recognizing speech',stream=out,enabled=True,clock=lambda:now[0],width=lambda:width[0])
        spinner.started=10.
        with patch.dict(os.environ,{'TERM':'xterm-256color'},clear=True):
            spinner.tick();now[0]=17.;width[0]=12;spinner.tick();spinner.pause();spinner.close()
        text=out.getvalue()
        self.assertIn(terminal.PURPLE,text);self.assertNotIn('\n',text)
        draws=[ANSI.sub('',line) for line in text.split('\r') if '7s' in line]
        self.assertTrue(draws);self.assertLessEqual(terminal.display_width(draws[-1]),11)
        self.assertTrue(text.endswith('\r\x1b[2K'))

    def test_spinner_keeps_animating_during_blocking_work_and_stops_on_exception(self):
        class Observed(Tty):
            def __init__(self):super().__init__();self.draws=0;self.animated=threading.Event()
            def write(self,value):
                if 'Working' in value:
                    self.draws+=1
                    if self.draws>=2:self.animated.set()
                return super().write(value)
        out=Observed();spinner=terminal.Spinner(stream=out,enabled=True,width=lambda:80)
        with self.assertRaisesRegex(RuntimeError,'fixture'):
            with spinner:
                self.assertTrue(out.animated.wait(1))
                raise RuntimeError('fixture')
        self.assertFalse(spinner.thread.is_alive());self.assertFalse(spinner.visible)

    def test_spinner_has_ascii_fallback_and_sanitizes_multiline_labels(self):
        class Ascii(Tty):encoding='ascii'
        out=Ascii();spinner=terminal.Spinner('Work\n\x1b[31m',stream=out,enabled=True,width=lambda:80,clock=lambda:0.)
        spinner.tick();spinner.close()
        text=ANSI.sub('',out.getvalue())
        self.assertIn('| Work [31m - 0s',text)
        self.assertNotIn('\n',text)


class TracedSpinner:
    def __init__(self,*args,**kwargs):self.active=kwargs.get('active',True);self.calls=[];self.closed=False
    def __enter__(self):return self
    def __exit__(self,*_):self.closed=True
    def pause(self):self.active=False;self.calls.append(('pause',False))
    def resume(self,*,new_line=False):self.active=True;self.calls.append(('resume',new_line))


def batch(events=(),*,active=True,pending=(),epoch='one'):
    return {'epoch':epoch,'gap':False,'cursor':1,'events':list(events),'session':{'active':active,'pending':list(pending)}}


def output(kind,**values):return {'type':'engine.output','event':{'type':kind,**values}}


class StreamTests(unittest.TestCase):
    def test_streamed_text_is_printed_once_with_spinner_paused_until_tool_boundary(self):
        steps=[batch([output('text_delta',delta='Hello ')]),batch([output('text_delta',delta='world')]),
               batch([output('tool_start',id='one')]),batch([output('tool_end',id='one')]),
               batch([output('text_delta',delta='\nDone.')],active=False)]
        connection=Mock();connection.request.side_effect=steps
        spinner=TracedSpinner()
        with patch.object(cli,'Spinner',return_value=spinner),patch.object(cli.time,'sleep'),contextlib.redirect_stdout(io.StringIO()) as out:
            cli.show(connection,0,interactive=True,epoch='one')
        self.assertEqual(out.getvalue(),'Hello world\nDone.\n')
        self.assertIn(('resume',True),spinner.calls)
        self.assertTrue(spinner.closed)
        self.assertFalse(any(c.args[0] in ('prompt','cancel','reset') for c in connection.request.call_args_list))

    def test_approval_input_has_no_spinner_and_is_still_exactly_once(self):
        pending={'request_id':'request','session_id':'session','tool':'shell','arguments':{'command':'fixture'}}
        first=batch(pending=[pending]);last=batch(active=False)
        spinner=TracedSpinner();connection=Mock();connection.request.side_effect=[first,True,last]
        def approve(_):self.assertFalse(spinner.active);return 'y'
        with patch.object(cli,'Spinner',return_value=spinner),patch.object(cli.time,'sleep'), \
             patch('builtins.input',side_effect=approve),contextlib.redirect_stdout(io.StringIO()):
            cli.show(connection,0,interactive=True,epoch='one')
        approved=[c for c in connection.request.call_args_list if c.args[0]=='approve']
        self.assertEqual(len(approved),1);self.assertTrue(approved[0].kwargs['allow'])
        self.assertTrue(spinner.closed)

    def test_restart_or_interrupt_closes_spinner_without_resending(self):
        for response,error in ((batch(epoch='two'),RuntimeError),(KeyboardInterrupt(),KeyboardInterrupt)):
            spinner=TracedSpinner();connection=Mock()
            connection.request.side_effect=response if isinstance(response,BaseException) else [response]
            with patch.object(cli,'Spinner',return_value=spinner):
                with self.assertRaises(error):cli.show(connection,0,interactive=True,epoch='one')
            self.assertTrue(spinner.closed)
            self.assertEqual(connection.request.call_count,1)


if __name__=='__main__':unittest.main()
