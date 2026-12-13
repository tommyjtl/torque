"""Exercise input ownership, unsent drafts and cancellation through real key input."""
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import unittest

from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from main import Preview, REPLY, TRANSCRIPT


class PreviewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pipe_context = create_pipe_input()
        self.pipe = self.pipe_context.__enter__()
        self.preview = Preview(input=self.pipe, output=DummyOutput(), delay=0.15)
        self.run_task = asyncio.create_task(self.preview.run())
        await self.wait_for(lambda: self.preview.app.is_running)

    async def asyncTearDown(self):
        if self.preview.app.is_running:
            self.preview.close()
        await asyncio.wait_for(self.run_task, 2)
        self.pipe_context.__exit__(None, None, None)

    async def wait_for(self, predicate):
        async with asyncio.timeout(3):
            while not predicate():
                await asyncio.sleep(0.005)

    async def send(self, text):
        self.pipe.send_text(text)
        await asyncio.sleep(0.02)

    async def test_paste_and_typed_ahead_draft_require_explicit_submission(self):
        await self.send('\x1b[200~first line\nsecond line\x1b[201~')
        self.assertEqual(self.preview.draft.text, 'first line\nsecond line')
        self.assertEqual(self.preview.submitted, [])
        await self.send('\r')
        await self.wait_for(lambda: self.preview.state == 'working')
        await self.send('next draft\r')
        self.assertEqual(self.preview.draft.text, 'next draft')
        await self.wait_for(lambda: self.preview.task is None)
        self.assertEqual(self.preview.submitted, ['first line\nsecond line'])
        self.assertEqual(self.preview.draft.text, 'next draft')

    async def test_approval_has_separate_focus_and_cannot_send_the_draft(self):
        await self.send('/approve\r')
        await self.send('keep this draft')
        await self.wait_for(lambda: self.preview.state == 'approval')
        self.assertIs(self.preview.app.current_buffer, self.preview.approval_input)
        await self.send('maybe\r')
        self.assertEqual(self.preview.state, 'approval')
        await self.send('\x15yes\r')
        await self.wait_for(lambda: self.preview.task is None)
        self.assertEqual(self.preview.decisions, [True])
        self.assertEqual(self.preview.submitted, ['/approve'])
        self.assertEqual(self.preview.draft.text, 'keep this draft')

    async def test_voice_requires_review_and_can_be_discarded(self):
        await self.send('/voice\r')
        await self.wait_for(lambda: self.preview.state == 'listening')
        await self.send('\r')
        await self.wait_for(lambda: self.preview.state == 'review')
        self.assertEqual(self.preview.draft.text, TRANSCRIPT)
        self.assertEqual(self.preview.submitted, [])
        await self.send('\x03')
        self.assertEqual(self.preview.draft.text, '')
        self.assertEqual(self.preview.state, 'ready')
        self.assertEqual(self.preview.submitted, [])

    async def test_only_the_edited_voice_transcript_is_submitted(self):
        await self.send('/voice\r')
        await self.wait_for(lambda: self.preview.state == 'listening')
        await self.send('\r')
        await self.wait_for(lambda: self.preview.state == 'review')
        await self.send('\x01\x0bedited transcript\r')
        await self.wait_for(lambda: self.preview.task is None)
        self.assertEqual(self.preview.submitted, ['edited transcript'])

    async def test_error_retains_the_unsent_draft(self):
        await self.send('/error\r')
        await self.send('keep me')
        await self.wait_for(lambda: self.preview.task is None)
        self.assertEqual(self.preview.state, 'error')
        self.assertEqual(self.preview.draft.text, 'keep me')

    async def test_interrupt_during_work_preserves_draft_and_stops_turn(self):
        await self.send('hello\r')
        await self.wait_for(lambda: self.preview.state == 'working')
        await self.send('unsent\x03')
        await self.wait_for(lambda: self.preview.task is None)
        self.assertEqual(self.preview.draft.text, 'unsent')
        self.assertEqual(self.preview.state, 'ready')
        self.assertEqual(self.preview.stream_text, '')
        self.assertEqual(self.preview.submitted, ['hello'])

    async def test_immediate_interrupt_cannot_leave_the_ui_stopping(self):
        await self.send('hello\r\x03')
        await self.wait_for(lambda: self.preview.task is None)
        self.assertEqual(self.preview.state, 'ready')

    async def test_streamed_answer_is_committed_exactly_once(self):
        committed = []

        async def capture(text, **kwargs):
            committed.append(text)

        self.preview.emit = capture
        await self.send('hello\r')
        await self.wait_for(lambda: self.preview.task is None)
        self.assertEqual(committed, ['> hello\n', REPLY + '\n\n'])
        self.assertEqual(self.preview.stream_text, '')


class PlainTests(unittest.TestCase):
    def test_pipe_and_dumb_terminal_do_not_emit_cursor_controls(self):
        script = Path(__file__).with_name('main.py')
        for env in ({**os.environ, 'TERM': 'dumb'}, dict(os.environ)):
            result = subprocess.run(
                [sys.executable, str(script)], input='hello\n/exit\n',
                capture_output=True, text=True, env=env, check=True,
            )
            self.assertIn(REPLY, result.stdout)
            self.assertNotIn('\x1b', result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
