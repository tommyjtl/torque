"""Local voice presentation experiment. Audio, recognition and replies are simulated."""
import argparse
import asyncio
from dataclasses import dataclass
import math
import os
import struct
import sys
import time

from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import ConditionalContainer, HSplit, Layout, VSplit, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension

from conversation import ConversationPreview, Message, wrapped
from main import FRAMES, TRANSCRIPT


CAPTURE_STATES = {'loading', 'preparing', 'opening', 'listening', 'closing', 'recognizing'}
VOICE_STATES = CAPTURE_STATES | {'paused', 'empty', 'voice-error', 'review'}
HELP = ('Local simulation · no microphone, cloud or board connection.\n'
        'Empty Enter resumes voice; Enter while listening finishes recording.\n'
        'Edit the transcript, then Enter sends it to a simulated reply.\n'
        '/voice normal input · /silence empty input · /clip loud input\n'
        '/error recognition failure · /help this guide · /exit close\n'
        'Ctrl-C pauses/discards voice; typed drafts during a reply stay unsent.')


@dataclass(frozen=True)
class Level:
    fraction: float = 0.
    clipped: bool = False


def pcm_level(pcm):
    """RMS dBFS display from mono S16_LE; no audio or transcript is retained."""
    if len(pcm) % 2:
        raise ValueError('Expected complete 16-bit samples')
    count = len(pcm) // 2
    if not count:
        return Level()
    energy, peak = 0, 0
    for (sample,) in struct.iter_unpack('<h', pcm):
        energy += sample * sample
        peak = max(peak, abs(sample))
    rms = math.sqrt(energy / count) / 32768
    dbfs = 20 * math.log10(rms) if rms else -120
    return Level(min(1., max(0., (dbfs + 54) / 48)), peak >= 32760)


def synthetic_pcm(elapsed, scenario):
    """A small deterministic PCM fixture drives the clearly labelled mock meter."""
    if scenario == 'silence' or elapsed < .35:
        return bytes(1920)
    envelope = max(0., math.sin(elapsed * 3.7)) ** .5
    amplitude = 42000 if scenario == 'clip' else 9000 * envelope
    return b''.join(struct.pack('<h', max(-32768, min(32767,
        round(amplitude * math.sin(2 * math.pi * 440 * index / 48000))))) for index in range(960))


class VoicePreview(ConversationPreview):
    def __init__(self, *, speed=1., speaking_limit=20., **kwargs):
        self.speed = speed
        self.speaking_limit = speaking_limit
        self.level = Level()
        self.speaking_elapsed = 0.
        self.stop_reason = ''
        self.pause_reason = 'Enter starts the preview'
        self.scenario = 'voice'
        self.model_warm = False
        self.recordings = 0
        super().__init__(models=['demo/local-voice-preview'], **kwargs)
        self.session_label = 'Local voice preview · simulated audio, recognition and replies'
        self.work_indicator = True
        self.draft.read_only = Condition(lambda: self.state in CAPTURE_STATES)
        self.body.ignore_content_width = Condition(lambda: True)
        self.body.ignore_content_height = Condition(lambda: True)
        self.state = 'paused'

        editor = Window(self.draft_control, height=Dimension(min=1, max=5), wrap_lines=True,
            dont_extend_height=True, style='class:composer', get_line_prefix=lambda line, wrap:
                [('class:composer-marker', '> ' if line == 0 and wrap == 0 else '  ')])
        panel = Window(FormattedTextControl(self.voice_panel), height=self.panel_height,
            wrap_lines=False, style='class:composer', always_hide_cursor=True)
        composer = HSplit([
            Window(height=1, style='class:composer'),
            panel,
            ConditionalContainer(editor, filter=Condition(lambda: self.state not in CAPTURE_STATES)),
            Window(height=1, style='class:composer'),
        ])
        self.app.layout = Layout(HSplit([
            VSplit([Window(width=1), self.body, Window(width=1)]),
            composer, Window(FormattedTextControl(self.footer), height=1),
        ]), focused_element=self.draft_control)

    def panel_height(self):
        return 2 if self.state in {'listening', 'opening', 'closing'} else 1 if self.state in VOICE_STATES else 0

    def voice_panel(self):
        elapsed = max(0., time.monotonic() - self.started)
        glyph = FRAMES[int(elapsed * 8) % len(FRAMES)]
        titles = {
            'loading': f'{glyph} Loading speech model · simulated',
            'preparing': 'Microphone preparing · keep quiet',
            'opening': 'Opening sweep → · get ready',
            'listening': f'Speak now · {min(self.speaking_elapsed, self.speaking_limit):.0f}s / {self.speaking_limit:g}s',
            'closing': 'Recording ended ←',
            'recognizing': f'{glyph} Recognizing local speech · {int(elapsed)}s',
            'review': 'Review transcript · edit before sending',
            'paused': 'Voice paused · ' + self.pause_reason,
            'empty': 'No speech detected · try again',
            'voice-error': 'Recognition failed · input discarded',
        }
        if self.state not in titles:
            return FormattedText([])
        width = max(1, self.app.output.get_size().columns - 2)
        title = titles[self.state]
        if self.state == 'recognizing' and self.stop_reason == 'time-limit':
            title += ' · speaking limit reached'
        parts = [('class:warning' if self.state == 'voice-error' else 'class:accent',
                  ' ' + wrapped(title, width)[0])]
        if self.state == 'listening':
            size = max(4, min(16, width - 22))
            filled = max(0, min(size, round(self.level.fraction * size)))
            suffix = ' CLIPPING' if self.level.clipped else ''
            parts += [('', '\n '), ('class:muted', 'Mic '),
                      ('class:warning' if self.level.clipped else 'class:accent', '█' * filled),
                      ('class:muted', '░' * (size - filled)),
                      ('class:warning' if self.level.clipped else 'class:muted', suffix or ' simulated')]
        elif self.state in {'opening', 'closing'}:
            progress = min(1., elapsed / max(.001, .64 * self.speed))
            position = round(progress * 16) - 2
            if self.state == 'closing':
                position = 12 - position
            sweep = ''.join('█' if index == position else '▓' if abs(index-position) == 1
                            else '░' if abs(index-position) == 2 else '·' for index in range(13))
            parts += [('', '\n '), ('class:accent', sweep), ('class:muted', ' matrix cue · simulated')]
        return FormattedText(parts)

    def placeholder(self):
        return [('class:placeholder', 'Draft your next message' if self.state in {'working', 'streaming'}
                 else 'Type a message, or Enter resumes voice')]

    def footer(self):
        if self.state == 'review':
            text = 'Edit · Enter sends · Ctrl-C discards'
        elif self.state == 'listening':
            text = 'Enter finishes · Ctrl-C pauses'
        elif self.state in CAPTURE_STATES:
            text = 'Ctrl-C pauses · simulated audio'
        elif self.state in {'working', 'streaming'}:
            text = 'Draft stays unsent · Ctrl-C stops'
        else:
            text = 'Enter resumes · type to chat · /help'
        if self.scroll_cursor is not None:
            text = 'History · PgDn returns to latest'
        if self.notice:
            text = self.notice
        return [('class:muted', wrapped(text, max(1, self.app.output.get_size().columns - 1))[0])]

    def conversation_text(self):
        # Transient speech states belong only to the fixed panel.
        visible = self.work_indicator
        self.work_indicator = self.state not in VOICE_STATES
        try:
            return super().conversation_text()
        finally:
            self.work_indicator = visible

    def open_models(self):
        self.notice = 'Voice layout preview · model selection is simulated elsewhere'

    def make_bindings(self):
        keys = KeyBindings()

        @keys.add('enter')
        def enter(event):
            self.enter()

        @keys.add('escape', 'enter')
        def newline(event):
            if not self.draft.read_only():
                self.draft.insert_text('\n')

        @keys.add('c-c')
        def pause(event):
            was_voice = self.state in VOICE_STATES
            if self.task is not None and not self.task.done():
                self.task.cancel()
            if was_voice:
                self.draft.reset()
            self.pause_reason = 'input discarded' if was_voice else 'draft retained'
            self.level = Level()
            self.transition('paused')

        @keys.add('c-d')
        def close(event):
            if self.draft.text:
                if not self.draft.read_only():
                    self.draft.delete()
            else:
                self.close()

        return keys

    def launch(self, coroutine):
        self.task = self.app.create_background_task(coroutine)
        self.task.add_done_callback(self.action_done)

    def enter(self):
        if self.state == 'listening':
            self.recording_done.set()
            return
        if self.task is not None and not self.task.done():
            self.notice = 'Draft retained · wait for reply' if self.state in {'working', 'streaming'} else ''
            return
        text = self.draft.text.strip()
        review = self.state == 'review'
        if review and not text:
            self.pause_reason = 'empty transcript discarded'
            self.transition('paused')
            return
        self.draft.reset(append_to_history=bool(text))
        if not review and text.startswith('/'):
            if text == '/exit':
                self.close()
            elif text == '/help':
                self.remember(Message('note', HELP))
            elif text in {'/voice', '/silence', '/clip', '/error'}:
                self.scenario = text[1:]
                self.launch(self.capture_cycle())
            else:
                self.notice = 'Unknown preview command · /help'
        elif text:
            self.launch(self.submit(text))
        else:
            self.scenario = 'voice'
            self.launch(self.capture_cycle())

    async def capture_cycle(self):
        self.recordings += 1
        self.stop_reason = ''
        self.level = Level()
        try:
            if not self.model_warm:
                self.transition('loading')
                await asyncio.sleep(.8 * self.speed)
                self.model_warm = True
            self.transition('preparing')
            await asyncio.sleep(3. * self.speed)
            self.transition('opening')
            await asyncio.sleep(.64 * self.speed)
            self.recording_done = asyncio.Event()
            self.speaking_elapsed = 0.
            self.transition('listening')
            while not self.recording_done.is_set():
                self.speaking_elapsed = time.monotonic() - self.started
                if self.speaking_elapsed >= self.speaking_limit:
                    self.stop_reason = 'time-limit'
                    break
                self.level = pcm_level(synthetic_pcm(self.speaking_elapsed, self.scenario))
                self.app.invalidate()
                try:
                    await asyncio.wait_for(self.recording_done.wait(), timeout=min(.125,
                        self.speaking_limit - self.speaking_elapsed))
                except TimeoutError:
                    pass
            if not self.stop_reason:
                self.stop_reason = 'enter'
            self.level = Level()
            self.transition('closing')
            await asyncio.sleep(.64 * self.speed)
            self.transition('recognizing')
            await asyncio.sleep(1.8 * self.speed)
            if self.scenario == 'silence':
                self.transition('empty')
            elif self.scenario == 'error':
                self.transition('voice-error')
            else:
                self.transition('review')
                self.draft.set_document(Document(TRANSCRIPT, len(TRANSCRIPT)), bypass_readonly=True)
        except asyncio.CancelledError:
            if not self.closing:
                self.transition('paused')
        finally:
            self.level = Level()
            self.recording_done = None

    async def submit(self, text):
        try:
            self.submitted.append(text)
            del self.submitted[:-100]
            await self.emit('> ' + text + '\n', accent=True)
            self.transition('working')
            await asyncio.sleep(1.2 * self.speed)
            self.transition('streaming')
            reply = 'Preview reply: your message was received. This response is simulated.'
            for word in reply.split():
                self.stream_text += (' ' if self.stream_text else '') + word
                self.app.invalidate()
                await asyncio.sleep(.07 * self.speed)
            await self.commit_stream()
            if self.draft.text:
                self.pause_reason = 'typed draft retained'
                self.transition('paused')
            else:
                self.scenario = 'voice'
                await self.capture_cycle()
        except asyncio.CancelledError:
            if not self.closing:
                await self.commit_stream()
                self.transition('paused')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--color', choices=('auto', 'always', 'never'), default='auto')
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get('TERM') == 'dumb':
        parser.error('Voice layout preview needs an interactive Unicode terminal; use start-voice')
    color = None if args.color == 'auto' else args.color == 'always'
    preview = VoicePreview(color=color)
    try:
        asyncio.run(preview.run())
    except (EOFError, KeyboardInterrupt):
        pass
    print('Local voice preview closed.')


if __name__ == '__main__':
    main()
