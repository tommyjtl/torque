"""Disposable GTK3 fixture for explicitly authorized desktop experiments."""
import argparse
import json
import os
from pathlib import Path
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, Gdk, GLib


def main(state_path):
    window = Gtk.Window(title='Torque backend experiment')
    window.set_default_size(440, 330)
    window.set_position(Gtk.WindowPosition.CENTER)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.set_border_width(12)
    window.add(box)
    label = Gtk.Label(label='Counter: 0')
    button = Gtk.Button(label='Increment probe')
    entry = Gtk.Entry()
    entry.get_accessible().set_name('Probe text')
    canvas = Gtk.DrawingArea()
    canvas.get_accessible().set_name('Probe canvas')
    canvas.set_size_request(380, 160)
    canvas.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                      Gdk.EventMask.POINTER_MOTION_MASK)
    for widget in [label, button, entry, canvas]:
        box.pack_start(widget, widget is canvas, widget is canvas, 0)
    state = {'pid': os.getpid(), 'counter': 0, 'text': '', 'strokes': [], 'button_down': False}

    def save(*_):
        if window.get_window():
            ox, oy = window.get_window().get_origin()[-2:]
            cx, cy = canvas.translate_coordinates(window, 0, 0)
            allocation = canvas.get_allocation()
            state['canvas_screen'] = [ox + cx, oy + cy, allocation.width, allocation.height]
        temporary = state_path.with_suffix('.new')
        temporary.write_text(json.dumps(state))
        temporary.chmod(0o600)
        temporary.replace(state_path)
        return False

    def increment(*_):
        state['counter'] += 1
        label.set_text('Counter: ' + str(state['counter']))
        save()

    def text_changed(*_):
        state['text'] = entry.get_text()
        save()

    def press(_widget, event):
        if event.button == 1:
            state['button_down'] = True
            state['strokes'].append([[event.x, event.y]])
            save()

    def motion(_widget, event):
        if state['button_down']:
            state['strokes'][-1].append([event.x, event.y])
            canvas.queue_draw()
            save()

    def release(_widget, event):
        if event.button == 1:
            state['button_down'] = False
            save()

    def draw(_widget, context):
        context.set_source_rgb(1, 1, 1)
        context.paint()
        context.set_source_rgb(0, .1, .8)
        context.set_line_width(4)
        for points in state['strokes']:
            if len(points) < 2:
                continue
            context.move_to(*points[0])
            for point in points[1:]:
                context.line_to(*point)
            context.stroke()
        return False

    button.connect('clicked', increment)
    entry.connect('changed', text_changed)
    canvas.connect('button-press-event', press)
    canvas.connect('motion-notify-event', motion)
    canvas.connect('button-release-event', release)
    canvas.connect('draw', draw)
    window.connect('configure-event', save)
    window.connect('destroy', Gtk.main_quit)
    window.show_all()
    GLib.timeout_add(200, save)
    Gtk.main()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, required=True)
    args = parser.parse_args()
    args.state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    main(args.state)
