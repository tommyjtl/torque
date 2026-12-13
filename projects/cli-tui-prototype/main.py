"""Inline Torque UI preview. All replies, approvals and voice events are synthetic."""
import argparse
import asyncio
import os
from pathlib import Path
import sys
import time

from prompt_toolkit import Application
from prompt_toolkit.application import run_in_terminal
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import ConditionalContainer, HSplit, Layout, Window
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.output import ColorDepth
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth


STYLE = Style.from_dict({
    'accent': '#af87ff',
    'muted': '#888888',
    'rule': '#444444',
    'warning': '#e5b567',
})
FRAMES = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
REPLY = (
    'This is a simulated reply, streamed a few words at a time. '
    'You can edit your next message while it arrives. '
    'Your draft will wait for Enter before sending.'
)
TRANSCRIPT = 'Show the heart animation, then turn all the lights off.'
ACTION = 'Draw a heart on a virtual matrix (simulation only).'
HELP = (
    'Send any message for a simulated reply.\n'
    '/approve  Preview a separate approval prompt\n'
    '/voice    Simulate listening, recognition and editable review\n'
    '/error    Simulate a failed turn\n'
    '/exit     Leave the preview\n'
    'Enter sends; Alt-Enter inserts a newline; Ctrl-C stops/discards.\n'
    'Pasted newlines stay in one unsent draft. History stays in memory.\n'
)


# FIGlet Ogre, pre-rendered for Torque; no runtime font dependency.
OGRE_BANNER = (' _____',
 '/__   \\___  _ __ __ _ _   _  ___',
 "  / /\\/ _ \\| '__/ _` | | | |/ _ \\",
 ' / / | (_) | | | (_| | |_| |  __/',
 ' \\/   \\___/|_|  \\__, |\\__,_|\\___|',
 '                   |_|')


def torque_banner(columns, rows=24):
    """Ogre wordmark, compacted for short/narrow terminals."""
    lines = list(OGRE_BANNER)
    if columns < max(map(len, lines)) or rows < 20:
        lines = ['[ TORQUE ]' if columns >= 10 else 'Torque']
    return FormattedText([('class:accent', '\n'.join(lines) + '\n\n')])


def session_header(model, workspace, device, columns):
    """Render a quiet two-column table, wrapping values by terminal cell width."""
    rows = [('Model', model), ('Workspace', workspace), ('Device', device)]

    def wrap(text, width):
        lines, used = [''], 0
        for char in text:
            size = get_cwidth(char)
            if used + size > width:
                lines.append('')
                used = 0
            lines[-1] += char
            used += size
        return lines

    budget = max(1, columns - 1)
    if budget < 20:
        # A two-column table is unreadable at extremely small widths.
        return FormattedText([
            (style, line + '\n')
            for label, value in rows
            for text, style in ((label, 'class:accent'), (value, ''))
            for line in wrap(text, budget)
        ])
    label_width = max(get_cwidth(label) for label, _ in rows)
    value_width = min(max(get_cwidth(value) for _, value in rows),
                      budget - label_width - 7)
    parts = [('class:rule', '╭' + '─' * (label_width + 2) + '┬' +
              '─' * (value_width + 2) + '╮\n')]
    for label, value in rows:
        for index, line in enumerate(wrap(value, value_width)):
            name = label if index == 0 else ''
            parts.extend([
                ('class:rule', '│ '),
                ('class:accent', name.ljust(label_width)),
                ('class:rule', ' │ '),
                ('class:accent' if label == 'Model' else '',
                 line + ' ' * (value_width - get_cwidth(line))),
                ('class:rule', ' │\n'),
            ])
    parts.append(('class:rule', '╰' + '─' * (label_width + 2) + '┴' +
                  '─' * (value_width + 2) + '╯\n'))
    return FormattedText(parts)


class Preview:
    def __init__(self, *, input=None, output=None, delay=2.0, color=None):
        self.delay = delay
        self.state = 'ready'
        self.started = time.monotonic()
        self.notice = ''
        self.stream_text = ''
        self.task = None
        self.approval = None
        self.recording_done = None
        self.closing = False
        self.output_lock = asyncio.Lock()
        self.submitted = []  # Bounded diagnostic data for this synthetic preview.
        self.decisions = []
        self.draft = Buffer(
            multiline=True, history=InMemoryHistory(),
            read_only=Condition(lambda: self.state in {
                'preparing', 'listening', 'recognizing', 'stopping',
            }),
        )
        self.approval_input = Buffer(multiline=False)
        self.draft_control = BufferControl(buffer=self.draft)
        self.approval_control = BufferControl(buffer=self.approval_input)
        self.keys = self.make_bindings()
        self.color = 'NO_COLOR' not in os.environ if color is None else color
        self.style = STYLE if self.color else Style.from_dict({})
        stream = ConditionalContainer(
            Window(
                FormattedTextControl(lambda: self.stream_text),
                height=Dimension(min=1, max=6), wrap_lines=True,
                dont_extend_height=True,
            ),
            filter=Condition(lambda: bool(self.stream_text)),
        )
        approval = ConditionalContainer(
            HSplit([
                Window(FormattedTextControl([
                    ('class:warning', 'Approval preview\n'), ('', ACTION),
                ]), wrap_lines=True, dont_extend_height=True),
                Window(self.approval_control, height=1, get_line_prefix=lambda *_: [
                    ('class:accent', 'Allow? '),
                ]),
            ]),
            filter=Condition(lambda: self.state == 'approval'),
        )
        root = HSplit([
            stream,
            Window(height=1, char='─', style='class:rule'),
            Window(
                self.draft_control, height=Dimension(min=1, max=5),
                wrap_lines=True, dont_extend_height=True,
                get_line_prefix=lambda line, wrap: [
                    ('class:accent', '> ' if line == 0 and wrap == 0 else '  '),
                ],
            ),
            approval,
            Window(FormattedTextControl(self.status), height=1),
        ])
        self.app = Application(
            layout=Layout(root, focused_element=self.draft_control),
            key_bindings=self.keys, style=self.style,
            full_screen=False, mouse_support=False, erase_when_done=True,
            refresh_interval=0.125,
            color_depth=ColorDepth.DEPTH_8_BIT if self.color else ColorDepth.DEPTH_1_BIT,
            input=input, output=output,
        )

    def status(self):
        width = max(1, self.app.output.get_size().columns - 1)
        elapsed = max(0, int(time.monotonic() - self.started))
        spinner = FRAMES[int((time.monotonic() - self.started) * 8) % len(FRAMES)]
        labels = {
            'ready': ('Ready', 'Enter send · Alt-Enter newline · Ctrl-D exit'),
            'working': (f'{spinner} Working · {elapsed}s', 'Draft editable · Ctrl-C stop'),
            'streaming': ('Receiving reply', 'Draft editable · Ctrl-C stop'),
            'approval': ('Decision required', 'yes / no · Enter decides'),
            'preparing': ('Preparing voice preview', 'Ctrl-C pause'),
            'listening': ('Listening · simulated', 'Enter finish · Ctrl-C pause'),
            'recognizing': (f'{spinner} Recognizing speech · {elapsed}s', 'Ctrl-C pause'),
            'review': ('Review transcript', 'Edit · Enter send · Ctrl-C discard'),
            'stopping': ('Stopping', 'Waiting for cleanup'),
            'error': ('Turn failed · draft kept', 'Edit and Enter to try again'),
        }
        left, right = labels[self.state]
        right = self.notice or right
        fragments = [('class:accent', left)]
        remaining = width - get_cwidth(left) - 3
        if remaining > 8:
            if get_cwidth(right) > remaining:
                right = right[:max(0, remaining - 1)] + '…'
            gap = max(2, width - get_cwidth(left) - get_cwidth(right))
            fragments += [('', ' ' * gap), ('class:muted', right)]
        return fragments

    def make_bindings(self):
        keys = KeyBindings()

        @keys.add('enter')
        def enter(event):
            self.enter()

        @keys.add('escape', 'enter')
        def newline(event):
            if self.app.layout.current_buffer is self.draft and not self.draft.read_only():
                self.draft.insert_text('\n')

        @keys.add('c-c')
        def interrupt(event):
            if self.task is not None and not self.task.done():
                if self.state != 'stopping':
                    self.state = 'stopping'
                    self.task.cancel()
            else:
                self.draft.reset()
                self.state = 'ready'
                self.notice = 'Draft discarded'

        @keys.add('c-d')
        def eof(event):
            current = event.app.current_buffer
            if current.text:
                if not current.read_only():
                    current.delete()
            else:
                self.close()

        return keys

    def enter(self):
        if self.state == 'approval':
            answer = self.approval_input.text.strip().lower()
            if answer not in ('', 'y', 'yes', 'n', 'no'):
                self.notice = 'Type yes or no'
                return
            self.approval_input.reset()
            self.approval.set_result(answer in ('y', 'yes'))
            self.state = 'working'
            self.app.layout.focus(self.draft_control)
            self.notice = ''
            return
        if self.state == 'listening':
            self.recording_done.set()
            return
        if self.task is not None and not self.task.done():
            self.notice = 'Draft kept · wait for completion'
            return
        text = self.draft.text.strip()
        if not text:
            return
        self.draft.reset(append_to_history=True)
        self.notice = ''
        if text == '/exit':
            self.close()
        else:
            self.task = self.app.create_background_task(self.run_action(text))
            self.task.add_done_callback(self.action_done)

    def action_done(self, task):
        # A task cancelled before its first step never enters its finally block.
        if self.task is task:
            self.task = None
            self.approval = None
            self.recording_done = None
            if self.state == 'stopping':
                self.transition('ready')
            self.app.layout.focus(self.draft_control)
            self.app.invalidate()

    def transition(self, state):
        self.state = state
        self.notice = ''
        self.started = time.monotonic()
        self.app.invalidate()

    async def emit(self, text, *, accent=False):
        async with self.output_lock:
            parts = [('class:accent' if accent else '', text)]
            await run_in_terminal(lambda: self.app.print_text(FormattedText(parts)))

    async def commit_stream(self):
        if self.stream_text:
            text, self.stream_text = self.stream_text, ''
            await self.emit(text + '\n\n')

    async def run_action(self, text):
        try:
            await self.emit('> ' + text + '\n', accent=True)
            if text == '/help':
                await self.emit(HELP + '\n')
                self.transition('ready')
            elif text == '/voice':
                await self.voice()
            else:
                self.submitted.append(text)
                del self.submitted[:-100]
                await self.reply(text)
        except asyncio.CancelledError:
            if not self.closing:
                await self.commit_stream()
                await self.emit('Stopped · draft preserved.\n\n')
                self.transition('ready')
        except Exception as error:
            await self.commit_stream()
            await self.emit(f'Preview error: {error}\n\n')
            self.transition('error')
    async def reply(self, text):
        self.transition('working')
        await asyncio.sleep(self.delay)
        if text == '/error':
            raise RuntimeError('simulated connection loss; your draft is preserved.')
        if text == '/approve':
            self.approval = asyncio.get_running_loop().create_future()
            self.transition('approval')
            self.app.layout.focus(self.approval_control)
            allowed = await self.approval
            self.decisions.append(allowed)
            del self.decisions[:-100]
            if not allowed:
                await self.emit('Declined in the preview.\n\n')
                self.transition('ready')
                return
        self.transition('streaming')
        # Only the active synthetic answer is kept here. It is committed to
        # terminal scrollback once, then released rather than stored forever.
        for word in REPLY.split(' '):
            self.stream_text += ('' if not self.stream_text else ' ') + word
            self.app.invalidate()
            await asyncio.sleep(self.delay / 20)
        await self.commit_stream()
        self.transition('ready')

    async def voice(self):
        self.transition('preparing')
        await self.emit('Voice preview · no microphone is opened.\n')
        await asyncio.sleep(self.delay / 2)
        self.recording_done = asyncio.Event()
        self.transition('listening')
        try:
            await asyncio.wait_for(self.recording_done.wait(), timeout=20)
        except TimeoutError:
            pass
        self.transition('recognizing')
        await asyncio.sleep(self.delay)
        await self.emit('Simulated transcript · edit before sending.\n\n')
        self.transition('review')
        self.draft.document = Document(TRANSCRIPT, len(TRANSCRIPT))

    def close(self):
        self.closing = True
        if self.task is not None:
            self.task.cancel()
        self.app.exit()

    async def run(self):
        try:
            await self.app.run_async()
        finally:
            self.closing = True
            if self.task is not None:
                self.task.cancel()
                await asyncio.gather(self.task, return_exceptions=True)


def plain():
    print('Torque · local UI preview\nDevice: simulated\n')
    for line in sys.stdin:
        text = line.strip()
        if text == '/exit':
            break
        if text:
            print('> ' + text)
            print(HELP if text == '/help' else REPLY)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plain', action='store_true', help='Plain, noninteractive preview')
    parser.add_argument('--color', choices=('auto', 'always', 'never'), default='auto',
                        help='Auto respects NO_COLOR; always explicitly enables purple')
    args = parser.parse_args()
    if args.plain or not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get('TERM') == 'dumb':
        return plain()
    color = None if args.color == 'auto' else args.color == 'always'
    preview = Preview(color=color)
    path = str(Path.cwd())
    home = str(Path.home())
    if path == home or path.startswith(home + os.sep):
        path = '~' + path[len(home):]
    preview.app.print_text(torque_banner(preview.app.output.get_size().columns,
                                         preview.app.output.get_size().rows))
    preview.app.print_text(session_header(
        'demo/local-preview', path, 'simulated', preview.app.output.get_size().columns,
    ))
    preview.app.print_text(FormattedText([
        ('class:muted', 'Local UI preview · simulated replies and voice\n'),
        ('class:muted', 'Try a message, /approve, /voice, /error or /help.\n\n'),
    ]))
    try:
        asyncio.run(preview.run())
    except (EOFError, KeyboardInterrupt):
        pass
    print('Preview closed.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
