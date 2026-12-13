"""SDL readiness/event accounting, copied from the accepted v4 diagnostic."""
import math
import time

def ensure_sdl_touch_ready(api, touch_id, pump=lambda:None, clear_error=lambda:None):
    """Refresh an unknown XI2 ID with a public query, never a synthetic contact.

    SDL 2.32 X11 discovers hotplugged touch IDs lazily. SDL_GetTouch resets its
    registry for an unknown ID but returns NULL to that first caller. A finger-
    count query triggers the same refresh without sacrificing a real touch.
    """
    touch_id = int(touch_id)
    if touch_id <= 0:
        raise RuntimeError('Expected a real XInput touchscreen ID')
    pump()
    clear_error()
    def checked_call(label, operation):
        try:
            return operation()
        except Exception as error:
            reason = str(error) or '<empty error message>'
            raise RuntimeError('SDL readiness ' + label + ': ' + type(error).__name__ + ': ' + reason) from error
    def registered_ids():
        count = checked_call('get_num_devices', api.get_num_devices)
        if not isinstance(count,int) or not 0 <= count <= 64:
            raise RuntimeError('Unexpected SDL touch registry size')
        return [checked_call('get_device(' + str(i) + ')',lambda i=i:api.get_device(i)) for i in range(count)]
    before = registered_ids()
    queried = touch_id not in before
    query_exception = None
    if queried:
        try:
            api.get_num_fingers(touch_id)
        except Exception as error:
            # pygame exposes SDL's unknown-ID refresh as pygame.error. It is
            # only acceptable if enumeration below proves registration happened.
            query_exception = type(error).__name__ + ': ' + str(error)[:400]
        finally:
            clear_error()
    pump()
    after = registered_ids()
    if touch_id not in after:
        raise RuntimeError('SDL did not register the matched XInput touch device')
    clear_error()
    # pygame-ce 2.5.8 raises pygame.error for a zero finger COUNT. Its finger
    # lookup correctly returns None for an empty, registered device. Do not
    # reinterpret an arbitrary blank exception as zero.
    try:
        first = checked_call('get_finger(' + str(touch_id) + ',0)',lambda:api.get_finger(touch_id,0))
    finally:
        clear_error()
    if first is not None:
        raise RuntimeError('Lift fingers before READY; SDL already sees an active contact')
    return {'touch_id':touch_id, 'registered_ids_before':before, 'registered_ids_after':after,
            'refreshed_by_finger_count_query':queried, 'active_fingers':0,
            'idle_probe':'registered ID + get_finger(id,0) is None',
            'synthetic_touch_sent':False, 'unknown_id_query_exception':query_exception}

class DesktopEvents:
    """Only SDL FINGER events score the test. Mouse/VNC clicks cannot pass it."""
    def __init__(self, model):
        self.model = model
        self.points = {}
        self.downs = self.ups = self.motions = 0
        self.contact_events = []
        self.expected_touch_id = None

    def finger(self, kind, touch_id, finger_id, x, y):
        if self.expected_touch_id is not None and touch_id != self.expected_touch_id:
            raise RuntimeError('SDL finger event belongs to another touch device')
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in (x, y)):
            raise RuntimeError('SDL touch coordinates outside the window')
        key = (touch_id, finger_id)
        if kind == 'down':
            if key in self.points:
                raise RuntimeError('Duplicate SDL finger down')
            self.downs += 1
            self.points[key] = {'id': str(key), 'x': x*639, 'y': y*479}
        elif kind == 'motion':
            if key not in self.points:
                raise RuntimeError('SDL motion without finger down')
            self.motions += 1
            self.points[key].update(x=x*639, y=y*479)
        elif kind == 'up':
            if key not in self.points:
                raise RuntimeError('SDL release without finger down')
            self.ups += 1
            self.points[key].update(x=x*639, y=y*479)
            self.model.feed_display(list(self.points.values()), len(self.points))
            self.points.pop(key)
        else:
            raise ValueError('Unknown finger event')
        if kind in ('down','up') and len(self.contact_events) < 48:
            self.contact_events.append({'event':kind,'touch_id':touch_id,'finger_id':finger_id,
                                        'received_monotonic':time.monotonic(),'display_xy':[x*639,y*479]})
        # Coordinates are ALREADY transformed by X11. Never invert them again.
        self.model.feed_display(list(self.points.values()), len(self.points))

    def report(self):
        return {'input_path': 'X11/libinput -> SDL FINGER events',
                'finger_downs': self.downs, 'finger_ups': self.ups,
                'finger_motions': self.motions, 'active_fingers': len(self.points),
                'ordinary_mouse_events_score': False, 'expected_touch_id':self.expected_touch_id,
                'contact_events':self.contact_events,
                'contact_events_truncated':self.downs+self.ups > len(self.contact_events)}
