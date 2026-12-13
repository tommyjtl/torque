"""Terminal layout primitives promoted from the reviewed local prototype."""
from dataclasses import dataclass
from functools import lru_cache
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth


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

@lru_cache(maxsize=128)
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
