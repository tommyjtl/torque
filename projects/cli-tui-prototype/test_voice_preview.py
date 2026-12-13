"""Local voice transitions use one terminal owner and explicit transcript submission."""
import asyncio
import struct
import unittest

from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from voice_preview import CAPTURE_STATES, VoicePreview, pcm_level, synthetic_pcm


class LevelTests(unittest.TestCase):
    def test_silence_and_loud_pcm_have_distinct_levels_and_clipping(self):
        silent = pcm_level(bytes(1920))
        self.assertEqual(silent.fraction, 0)
        self.assertFalse(silent.clipped)
        quiet = pcm_level(struct.pack('<h', 200) * 960)
        loud = pcm_level(struct.pack('<h', 16000) * 960)
        self.assertGreater(quiet.fraction, 0)
        self.assertGreater(loud.fraction, quiet.fraction)
        self.assertFalse(loud.clipped)
        self.assertTrue(pcm_level(synthetic_pcm(1., 'clip')).clipped)


class VoiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context = create_pipe_input()
        self.pipe = self.context.__enter__()
        self.view = VoicePreview(input=self.pipe, output=DummyOutput(), speed=.08, speaking_limit=2)
        self.run_task = asyncio.create_task(self.view.run())
        await self.wait(lambda: self.view.app.is_running)

    async def asyncTearDown(self):
        if self.view.app.is_running:
            self.view.close()
        await asyncio.wait_for(self.run_task, 2)
        self.context.__exit__(None, None, None)

    async def wait(self, predicate):
        async with asyncio.timeout(4):
            while not predicate():
                await asyncio.sleep(.005)

    async def send(self, text):
        self.pipe.send_text(text)
        await asyncio.sleep(.02)

    async def listen(self, command=''):
        await self.send(command + '\r')
        await self.wait(lambda: self.view.state == 'listening')

    async def finish(self):
        await self.send('\r')
        await self.wait(lambda: self.view.task is None)

    async def test_panel_owns_capture_status_and_finished_audio_only_prefills_review(self):
        await self.listen()
        body = ''.join(text for _, text in self.view.conversation_text())
        panel = ''.join(text for _, text in self.view.voice_panel())
        self.assertIn('Speak now', panel)
        self.assertIn('simulated', panel)
        self.assertNotIn('Speak now', body)
        self.assertTrue(self.view.draft.read_only())
        await self.send('accidental typing\r\r')
        await self.wait(lambda: self.view.state == 'review' and self.view.task is None)
        self.assertTrue(self.view.draft.text)
        self.assertEqual(self.view.submitted, [])
        self.assertEqual(self.view.messages, [])
        self.assertFalse(self.view.draft.read_only())

    async def test_only_edited_review_sends_and_typed_ahead_draft_prevents_auto_recording(self):
        await self.listen();await self.finish()
        await self.send('\x01\x0bedited transcript\r')
        await self.wait(lambda: self.view.state == 'working')
        await self.send('retained draft\r')
        await self.wait(lambda: self.view.task is None)
        self.assertEqual(self.view.submitted, ['edited transcript'])
        self.assertEqual(self.view.draft.text, 'retained draft')
        self.assertEqual(self.view.state, 'paused')
        self.assertEqual(self.view.recordings, 1)
        self.assertEqual([m.role for m in self.view.messages], ['user', 'assistant'])

    async def test_success_resumes_automatically_but_review_slashes_are_message_text(self):
        await self.listen();await self.finish()
        await self.send('\x01\x0b/exit\r')
        await self.wait(lambda: self.view.recordings == 2)
        self.assertEqual(self.view.submitted, ['/exit'])
        self.assertTrue(self.view.app.is_running)
        self.assertIn(self.view.state, CAPTURE_STATES)

    async def test_discarded_review_stays_paused_and_empty_enter_resumes(self):
        await self.listen();await self.finish()
        await self.send('\x03')
        self.assertEqual(self.view.state, 'paused')
        self.assertEqual(self.view.draft.text, '')
        self.assertEqual(self.view.submitted, [])
        await asyncio.sleep(.15)
        self.assertEqual(self.view.recordings, 1)
        await self.listen()
        self.assertEqual(self.view.recordings, 2)

    async def test_cancel_during_capture_cleans_up_without_creating_a_transcript(self):
        await self.listen()
        await self.send('\x03')
        await self.wait(lambda: self.view.task is None)
        self.assertEqual(self.view.state, 'paused')
        self.assertIsNone(self.view.recording_done)
        self.assertEqual(self.view.level.fraction, 0)
        self.assertEqual(self.view.draft.text, '')
        self.assertEqual(self.view.submitted, [])

    async def test_silence_and_recognition_failure_leave_typed_input_available(self):
        for command, state in (('/silence', 'empty'), ('/error', 'voice-error')):
            await self.listen(command)
            self.assertEqual(self.view.level.fraction, 0)
            await self.finish()
            self.assertEqual(self.view.state, state)
            self.assertFalse(self.view.draft.read_only())
            self.assertEqual(self.view.submitted, [])
            await self.send('typed draft')
            self.assertEqual(self.view.draft.text, 'typed draft')
            await self.send('\x01\x0b')

    async def test_speaking_limit_enters_review_without_automatic_submission(self):
        self.view.speaking_limit = .06
        await self.listen()
        await self.wait(lambda: self.view.task is None)
        self.assertEqual(self.view.stop_reason, 'time-limit')
        self.assertEqual(self.view.state, 'review')
        self.assertEqual(self.view.submitted, [])


if __name__ == '__main__':
    unittest.main()
