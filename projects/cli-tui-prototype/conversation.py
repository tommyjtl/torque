"""Local layout experiment: conversation above a fixed bottom composer."""
import argparse
import asyncio
from dataclasses import dataclass
from pathlib import Path
import os
import sys
import textwrap
import time

from prompt_toolkit import Application
from prompt_toolkit.data_structures import Point
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.layout import ConditionalContainer, HSplit, Layout, VSplit, Window
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.processors import AfterInput, ConditionalProcessor
from prompt_toolkit.output import ColorDepth
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth

from main import ACTION, FRAMES, Preview, plain, session_header, torque_banner


STYLE = Style.from_dict({
    'accent': '#af87ff',
    'muted': '#888888',
    'rule': '#444444',
    'warning': '#e5b567',
    'user': 'bg:#303036',
    'user-marker': 'bg:#303036 #af87ff',
    'composer': 'bg:#29292f',
    'composer-marker': 'bg:#29292f #af87ff',
    'placeholder': 'bg:#29292f #888888',
    'selection': 'bg:#af87ff #15151a',
})
MODELS = [
    'demo/local-preview',
    'MiniMaxAI/MiniMax-M3.1-Flash',
    'deepseek/deepseek-v4.1-flash-1017',
    'google/gemma-4-31b-it',
]


def wrapped(text, width):
    """Keep all text, wrapping at terminal cells instead of Python string length."""
    lines = ['']
    used = 0
    for char in text:
        if char == '\n':
            lines.append('')
            used = 0
            continue
        size = get_cwidth(char)
        if used + size > width:
            lines.append('')
            used = 0
        lines[-1] += char
        used += size
    return lines


@dataclass
class Message:
    role: str
    text: str
    elapsed: int | None = None


class ConversationPreview(Preview):
    def __init__(self, *, models=None, model=None, **kwargs):
        super().__init__(**kwargs)
        self.messages = []
        self.turn_started = time.monotonic()
        self.line_count = 1
        self.scroll_cursor = None
        self.models = list(MODELS if models is None else models)
        self.model_id = model or self.models[0]
        self.session_label = 'Local layout preview'
        self.work_indicator = True
        self.picker_label = 'Choose model · simulated options'
        self.model_open = False
        self.model_index = 0
        self.workspace = str(Path.cwd())
        home = str(Path.home())
        if self.workspace == home or self.workspace.startswith(home + '/'):
            self.workspace = '~' + self.workspace[len(home):]
        self.draft_control = BufferControl(
            buffer=self.draft,
            input_processors=[ConditionalProcessor(
                AfterInput(self.placeholder), filter=Condition(lambda: not self.draft.text),
            )],
        )
        self.draft.on_text_changed += lambda _: setattr(self, 'notice', '')
        self.approval_input.on_text_changed += lambda _: setattr(self, 'notice', '')
        self.approval_control = BufferControl(
            buffer=self.approval_input,
            input_processors=[ConditionalProcessor(
                AfterInput([('class:placeholder', 'yes / no')]),
                filter=Condition(lambda: not self.approval_input.text),
            )],
        )
        body_control = FormattedTextControl(
            self.conversation_text, show_cursor=False,
            get_cursor_position=lambda: Point(0, max(0, min(
                self.line_count - 1,
                self.line_count - 1 if self.scroll_cursor is None else self.scroll_cursor,
            ))),
        )
        self.body = Window(
            body_control, wrap_lines=False, always_hide_cursor=True,
            get_vertical_scroll=self.scroll_position,
        )
        editor = Window(
            self.draft_control, height=Dimension(min=1, max=5),
            wrap_lines=True, dont_extend_height=True, style='class:composer',
            get_line_prefix=lambda line, wrap: [
                ('class:composer-marker', '> ' if line == 0 and wrap == 0 else '  '),
            ],
        )
        decision = Window(
            self.approval_control, height=1, style='class:composer',
            get_line_prefix=lambda *_: [('class:composer-marker', '> ')],
        )
        approval = Condition(lambda: self.state == 'approval')
        self.model_control = FormattedTextControl(
            self.model_choices, focusable=True,
            get_cursor_position=lambda: Point(0, self.model_index),
        )
        picker = HSplit([
            Window(FormattedTextControl(lambda: [('class:muted', ' ' + self.picker_label)]),
                   height=1, style='class:composer'),
            Window(self.model_control, height=min(6, len(self.models)), style='class:composer'),
        ])
        composer = HSplit([
            Window(height=1, style='class:composer'),
            ConditionalContainer(editor, filter=~approval),
            ConditionalContainer(decision, filter=approval),
            Window(height=1, style='class:composer'),
        ])
        root = HSplit([
            VSplit([Window(width=1), self.body, Window(width=1)]),
            ConditionalContainer(composer, filter=Condition(lambda: not self.model_open)),
            ConditionalContainer(picker, filter=Condition(lambda: self.model_open)),
            Window(FormattedTextControl(self.footer), height=1),
        ])
        self.keys = self.make_bindings()
        model_picker = Condition(lambda: self.model_open)

        @self.keys.add('f2')
        def models(event):
            self.open_models()

        @self.keys.add('up', filter=model_picker)
        def previous_model(event):
            self.model_index = max(0, self.model_index - 1)

        @self.keys.add('down', filter=model_picker)
        def next_model(event):
            self.model_index = min(len(self.models) - 1, self.model_index + 1)

        @self.keys.add('escape', filter=model_picker)
        @self.keys.add('escape', 'enter', filter=model_picker)
        @self.keys.add('c-c', filter=model_picker)
        def cancel_model(event):
            self.close_models(False)

        for index in range(min(9, len(self.models))):
            def choose(event, index=index):
                self.model_index = index
            self.keys.add(str(index + 1), filter=model_picker)(choose)

        @self.keys.add('pageup')
        def page_up(event):
            height = self.body.render_info.window_height if self.body.render_info else 10
            anchor = self.line_count - 1 if self.scroll_cursor is None else self.scroll_cursor
            self.scroll_cursor = max(0, anchor - max(1, height - 1))

        @self.keys.add('pagedown')
        def page_down(event):
            if self.scroll_cursor is not None:
                height = self.body.render_info.window_height if self.body.render_info else 10
                self.scroll_cursor += max(1, height - 1)
                if self.scroll_cursor >= self.line_count - 1:
                    self.scroll_cursor = None

        self.style = STYLE if self.color else Style.from_dict({})
        self.app = Application(
            layout=Layout(root, focused_element=self.draft_control),
            key_bindings=self.keys, style=self.style, full_screen=True,
            mouse_support=False, erase_when_done=True, refresh_interval=.125,
            color_depth=ColorDepth.DEPTH_8_BIT if self.color else ColorDepth.DEPTH_1_BIT,
            input=kwargs.get('input'), output=kwargs.get('output'),
        )

    def scroll_position(self, window):
        height = window.render_info.window_height if window.render_info else 1
        anchor = self.line_count - 1 if self.scroll_cursor is None else self.scroll_cursor
        return max(0, min(self.line_count - 1, anchor) - height + 1)

    def placeholder(self):
        if self.state in ('preparing', 'listening', 'recognizing', 'stopping'):
            text = 'Enter finishes recording' if self.state == 'listening' else 'Please wait…'
        elif self.state in ('working', 'streaming'):
            text = 'Draft your next message'
        else:
            text = 'Ask Torque to do something'
        return [('class:placeholder', text)]

    def footer(self):
        if self.model_open:
            text = '↑↓ choose · Enter select · Esc back · * current'
        elif self.scroll_cursor is not None:
            text = 'History · PgDn returns to the latest message'
        elif self.state == 'approval':
            text = 'Decision · Enter confirms · Ctrl-C cancels'
        elif self.state == 'listening':
            text = 'Voice preview · Enter finishes · Ctrl-C pauses'
        elif self.state == 'review':
            text = 'Review · Enter sends · Ctrl-C discards'
        elif self.state in ('working', 'streaming', 'stopping'):
            text = 'Draft stays unsent · Ctrl-C stops'
        else:
            text = 'Enter send · Alt-Enter newline · PgUp history'
        if self.notice and self.scroll_cursor is None and not self.model_open:
            text = self.notice
        budget = max(1, self.app.output.get_size().columns - 1)
        return [('class:muted', wrapped(text, budget)[0])]

    def conversation_text(self):
        width = max(4, self.app.output.get_size().columns - 2)
        parts = list(torque_banner(width, self.app.output.get_size().rows))
        parts.extend(session_header(self.model_id, self.workspace, 'simulated', width))
        parts.extend([('class:muted', self.session_label + ' · /help\n\n')])

        def row(role, text, elapsed=None):
            if role == 'user':
                parts.append(('class:user', ' ' * width + '\n'))
                for index, line in enumerate(wrapped(text, max(1, width - 4))):
                    prefix = '> ' if index == 0 else '  '
                    parts.extend([
                        ('class:user', ' '), ('class:user-marker', prefix),
                        ('class:user', line + ' ' * max(0, width - 3 - get_cwidth(line)) + '\n'),
                    ])
                parts.append(('class:user', ' ' * width + '\n'))
                parts.append(('', '\n'))
            else:
                # The synthetic English reply can wrap at word boundaries.
                # Keep the cell-aware path for Unicode and verbatim user text.
                size = max(1, width - 2)
                lines = (textwrap.wrap(text, width=size, break_on_hyphens=False)
                         if role == 'assistant' and text.isascii() and '\n' not in text else wrapped(text, size))
                for index, line in enumerate(lines):
                    parts.extend([
                        ('class:muted', '• ' if role == 'assistant' and index == 0 else '  '),
                        ('class:accent' if role == 'activity' and line[:1] in FRAMES else
                         'class:warning' if role == 'activity' and line.startswith('✗') else
                         'class:muted' if role in ('note','activity') else '', line + '\n'),
                    ])
                if elapsed is not None:
                    parts.append(('class:muted', f'\n  Worked for {elapsed}s\n'))
                parts.append(('', '\n'))

        for message in self.messages:
            row(message.role, message.text, message.elapsed)
        if self.stream_text:
            row('assistant', self.stream_text)
        elif self.work_indicator and self.state in ('working', 'preparing', 'listening', 'recognizing', 'stopping'):
            elapsed = max(0, int(time.monotonic() - self.started))
            frame = FRAMES[int((time.monotonic() - self.started) * 8) % len(FRAMES)]
            label = {
                'working': 'Working', 'preparing': 'Preparing voice preview',
                'listening': 'Listening · simulated', 'recognizing': 'Recognizing speech',
                'stopping': 'Stopping',
            }[self.state]
            parts.append(('class:accent', f'  {frame} {label} · {elapsed}s\n'))
        elif self.state == 'approval':
            row('note', 'Approval preview\n' + ACTION)
        self.line_count = max(1, sum(text.count('\n') for _, text in parts) + 1)
        return FormattedText(parts)

    def model_choices(self):
        width = max(1, self.app.output.get_size().columns)
        parts = []
        for index, model in enumerate(self.models):
            prefix = f'{">" if index == self.model_index else " "} {index + 1}{"*" if model == self.model_id else " "} '
            label = model if get_cwidth(prefix + model) < width else model.rsplit('/', 1)[-1]
            label = wrapped(label, max(1, width - get_cwidth(prefix) - 1))[0]
            line = prefix + label
            style = 'class:selection' if index == self.model_index else 'class:composer'
            parts.append((style, line + ' ' * max(0, width - get_cwidth(line))))
            if index != len(self.models) - 1:
                parts.append(('', '\n'))
        return FormattedText(parts)

    def open_models(self):
        if self.task is not None and not self.task.done():
            self.notice = 'Wait for the current reply before choosing a model'
            return
        self.model_index = self.models.index(self.model_id)
        self.model_open = True
        self.notice = ''
        self.app.layout.focus(self.model_control)
        self.app.invalidate()

    def close_models(self, apply):
        if apply:
            self.model_id = self.models[self.model_index]
        self.model_open = False
        self.app.layout.focus(self.draft_control)
        self.notice = 'Preview model selected' if apply else 'Model selection cancelled'
        self.app.invalidate()

    def enter(self):
        if self.model_open:
            self.close_models(True)
        elif self.draft.text.strip() == '/model' and (self.task is None or self.task.done()):
            self.draft.reset(append_to_history=True)
            self.open_models()
        else:
            super().enter()

    def remember(self, message):
        self.messages.append(message)
        # The experiment owns a viewport, so bound its in-memory conversation.
        # Keep only a small session history; nothing is written to disk.
        del self.messages[:-80]
        while sum(len(item.text) for item in self.messages) > 32000:
            self.messages.pop(0)
        self.app.invalidate()

    async def emit(self, text, *, accent=False):
        if accent:
            self.turn_started = time.monotonic()
            self.scroll_cursor = None
            self.remember(Message('user', text.removeprefix('> ').rstrip('\n')))
        else:
            self.remember(Message('note', text.rstrip('\n')))

    async def commit_stream(self):
        if self.stream_text:
            text, self.stream_text = self.stream_text, ''
            elapsed = max(0, int(time.monotonic() - self.turn_started))
            self.remember(Message('assistant', text, elapsed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--color', choices=('auto', 'always', 'never'), default='auto')
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get('TERM') == 'dumb':
        return plain()
    color = None if args.color == 'auto' else args.color == 'always'
    preview = ConversationPreview(color=color)
    try:
        asyncio.run(preview.run())
    except (EOFError, KeyboardInterrupt):
        pass
    print('Local layout preview closed.')


if __name__ == '__main__':
    main()
