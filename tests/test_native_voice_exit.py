"""Replay spoken exit intent and delayed playout, without microphone/API calls."""
import asyncio
import importlib.util
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control/native-voice'
if not (ROOT/'voice_exit.py').is_file():ROOT=Path(__file__).resolve().parents[1]
def load(name):
    spec=importlib.util.spec_from_file_location('native_'+name,ROOT/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
exit_module=load('voice_exit');info=load('desktop_info')


def user(text,**values):return {'type':'session.input_transcript.delta','delta':text,**values}
def assistant(text):return {'type':'session.output_transcript.delta','delta':text}


class ExitIntentTests(unittest.TestCase):
    def test_explicit_requests_cover_courtesy_and_goodbye(self):
        for value in ('Close Torque Desktop.','Could you please close Torque Desktop and say goodbye?',
                      'Okay, say goodbye and quit.','Quit this app, please.','Exit Torque Voice.',
                      'Please close the app. Goodbye!'):
            with self.subTest(value=value):self.assertTrue(exit_module.close_intent(value))
    def test_mentions_quotes_negations_and_speech_interrupts_do_not_close(self):
        for value in ('Goodbye','Close','Stop','Stop talking','Wait','Please do not close Torque Desktop.',
                      'How do I close Torque Desktop?','When I say close Torque Desktop, what happens?',
                      'Say "close Torque Desktop".','Close the terminal.','Restart the computer.',
                      'Close Torque Desktop, no actually keep it open.'):
            with self.subTest(value=value):self.assertFalse(exit_module.close_intent(value))
    def test_fragmented_command_waits_for_correction_time_and_fires_once(self):
        control=exit_module.VoiceExit();control.observe(user('Could you close '),10)
        self.assertFalse(control.take_request(10.5));control.observe(user('Torque Desktop?'),10.6)
        self.assertFalse(control.take_request(11.4));self.assertTrue(control.take_request(11.6))
        self.assertFalse(control.take_request(13));self.assertTrue(control.pending())
    def test_trailing_self_correction_prevents_exit(self):
        control=exit_module.VoiceExit();control.observe(user('Close Torque Desktop'),10)
        control.observe(user(', actually no, keep it open.'),10.8)
        self.assertFalse(control.take_request(12));self.assertFalse(control.pending())
    def test_assistant_or_shortcut_metadata_cannot_authorize_exit(self):
        control=exit_module.VoiceExit();control.observe(assistant('Close Torque Desktop'),10)
        control.observe({'type':'session.commentary.appended','delta':'Close Torque Desktop'},10)
        self.assertFalse(control.take_request(20));self.assertFalse(control.pending())
    def test_new_turn_discards_old_question_without_losing_overlapping_fragments(self):
        control=exit_module.VoiceExit();control.observe(user('How many apps?'),10)
        control.observe(assistant('Seven.'),10.3)
        control.observe(user('Close ',start_ms=4000,end_ms=4200),12)
        control.observe(assistant('Anything else?'),12.1)
        control.observe(user('Torque Desktop.',start_ms=4200,end_ms=4500),12.2)
        self.assertTrue(control.take_request(13.2))
    def armed(self):
        control=exit_module.VoiceExit();control.observe(user('Close Torque Desktop.'),10)
        self.assertTrue(control.take_request(11));return control
    def test_acknowledgement_and_text_alone_do_not_imply_heard_goodbye(self):
        control=self.armed();control.observe({'type':'session.commentary.appended'},11.1)
        control.observe(assistant('Bye for now!'),12)
        self.assertFalse(control.ready({'speaking_until':0},14))
        self.assertFalse(control.ready({'speaking_until':14},14.5))
        self.assertTrue(control.ready({'speaking_until':14},14.9))
    def test_new_speech_delays_close_and_cancel_keeps_app_open(self):
        control=self.armed();control.observe(assistant('Bye!'),12)
        self.assertFalse(control.ready({'speaking_until':12.5,'speech_active':True},14))
        control.observe(user("Wait, don't close it."),14)
        self.assertFalse(control.pending());self.assertTrue(control.take_cancelled())
        self.assertFalse(control.take_cancelled());self.assertFalse(control.ready({'speaking_until':12.5},30))
    def test_failed_goodbye_has_bounded_exit_without_reconnecting(self):
        control=self.armed();self.assertFalse(control.ready({},25.9));self.assertTrue(control.ready({},26))
        control.reset();self.assertFalse(control.pending());self.assertFalse(control.ready({},100))


class Socket:
    def __init__(self):self.sent=[];self.incoming=asyncio.Queue()
    async def send(self,raw):self.sent.append(json.loads(raw))
    async def recv(self):return await self.incoming.get()
class Context:
    def __init__(self,socket):self.socket=socket;self.closed=False
    async def __aenter__(self):return self.socket
    async def __aexit__(self,*_):self.closed=True


class ExitConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_voice_command_requests_goodbye_but_leaves_close_to_gui_after_playout(self):
        socket=Socket();context=Context(socket);control=exit_module.VoiceExit()
        with patch.dict(sys.modules,{'voice_exit':exit_module}):
            async with info.DesktopConnection(context,exit_control=control) as connection:
                # Backdate only the test's input receipt to avoid a one-second wait.
                control.observe(user('Close Torque Desktop.'),time.monotonic()-1)
                await asyncio.sleep(.08)
                self.assertEqual(len(socket.sent),1);self.assertEqual(socket.sent[0]['type'],'session.commentary.append')
                self.assertIsNone(socket.sent[0]['delegation_id']);self.assertIn('goodbye',socket.sent[0]['content'])
                self.assertFalse(any(e['type']=='session.close' for e in socket.sent))
                raw=json.dumps(assistant('Bye for now!'));await socket.incoming.put(raw)
                self.assertEqual(await connection.recv(),raw)
                self.assertFalse(control.ready({'speaking_until':time.monotonic()+2},time.monotonic()))
        self.assertTrue(context.closed);self.assertTrue(connection.watch.done())
    async def test_cancel_is_forwarded_and_clean_close_stops_the_watcher(self):
        socket=Socket();control=exit_module.VoiceExit()
        with patch.dict(sys.modules,{'voice_exit':exit_module}):
            async with info.DesktopConnection(Context(socket),exit_control=control) as connection:
                control.observe(user('Quit this app.'),time.monotonic()-1);await asyncio.sleep(.08)
                raw=json.dumps(user('Actually keep it open.'));await socket.incoming.put(raw);await connection.recv()
                await asyncio.sleep(.08)
                self.assertFalse(control.pending());self.assertEqual(socket.sent[-1]['type'],'session.instructions.append')
                await connection.send(json.dumps({'type':'session.close'}));await asyncio.sleep(.08)
                self.assertTrue(connection.watch.done())


if __name__=='__main__':unittest.main()
