"""Conservative accessibility binding beside the retained X11 control path."""
from dataclasses import dataclass
import json
import math
import re
from agent_desktop_backend import AgentDesktop, BackendError, REF, SNAPSHOT
from desktop_runtime import process_identity, StaleObservation
from paint_documents import DesktopPreconditionError

MODES = ('legacy', 'hybrid')
SEMANTIC_TOOLS = {'element_click', 'element_type'}


class BackendPrecondition(DesktopPreconditionError):
    code = 'desktop_backend_not_delivered'
    reason = 'The accessibility backend refused this operation before delivery.'


def rectangle(value):
    if not isinstance(value, dict):
        return None
    values = tuple(value.get(key) for key in ('x', 'y', 'width', 'height'))
    if any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 100000 for v in values):
        return None
    return values if values[2] > 0 and values[3] > 0 else None


def same_rectangle(a, b):
    return a is not None and b is not None and all(abs(x-y) <= 1 for x, y in zip(a, b))


@dataclass(frozen=True)
class WindowBinding:
    xid: int
    pid: int
    start_tick: str
    boot_id: str
    backend_id: str
    title: str
    client_bounds: tuple
    backend_bounds: tuple


def bind_window(window, identity, legacy_rows, backend_rows, driver):
    """Match both directions. Never infer an XID from an opaque upstream id."""
    if len(legacy_rows)>=80:return None  # Torque's inventory may have been truncated.
    if window.get('window_id') != identity.window_id or window.get('pid') != identity.pid:
        return None
    title = window.get('title')
    if not isinstance(title, str) or not title or driver.pid(identity.window_id) != identity.pid:
        return None
    expected_instance = identity.boot_id[:8] + ':' + identity.start_tick
    candidates = []
    client = tuple(driver.geometry(identity.window_id))
    frame = driver.frame_geometry(identity.window_id)
    for row in backend_rows:
        bounds = rectangle(row.get('bounds')) if isinstance(row, dict) else None
        if (not isinstance(row, dict) or type(row.get('pid')) is not int or row['pid'] != identity.pid or
                row.get('process_instance') != expected_instance or row.get('title') != title or
                not isinstance(row.get('id'), str) or not re.fullmatch(r'w-[A-Za-z0-9_.:-]{1,200}', row['id']) or
                row.get('visible') is False or row.get('minimized') is True or
                not (same_rectangle(bounds, client) or same_rectangle(bounds, frame))):
            continue
        matches = []
        for other in legacy_rows:
            if other.get('pid') != identity.pid or other.get('title') != title:
                continue
            xid = other.get('window_id')
            if type(xid) is not int or driver.pid(xid) != identity.pid:
                continue
            if same_rectangle(bounds, driver.geometry(xid)) or same_rectangle(bounds, driver.frame_geometry(xid)):
                matches.append(xid)
        if matches == [identity.window_id]:
            candidates.append(WindowBinding(identity.window_id, identity.pid, identity.start_tick,
                                            identity.boot_id, row['id'], title, client, bounds))
    return candidates[0] if len(candidates) == 1 else None


def bounded_snapshot(data, *, max_nodes=256, max_bytes=24576):
    """Bound current context and withhold all action refs on incomplete reads."""
    snapshot_id = data.get('snapshot_id')
    if not isinstance(snapshot_id, str) or not SNAPSHOT.fullmatch(snapshot_id) or not isinstance(data.get('tree'), dict):
        raise BackendError('INVALID_SNAPSHOT', delivery='not_delivered')
    count = 0
    clipped = False
    seen_refs = set()
    refs = {}

    def text(value, limit):
        return ''.join(c if ord(c) >= 32 else ' ' for c in value)[:limit]

    def visit(node, depth):
        nonlocal count, clipped
        if not isinstance(node, dict) or count >= max_nodes or depth > 30:
            clipped = True
            return None
        count += 1
        result = {}
        states = node.get('states', [])
        if not isinstance(states,list):
            raise BackendError('INVALID_SNAPSHOT',delivery='not_delivered')
        secure = node.get('role') == 'password' or 'secure' in states
        for key in ('role', 'name', 'value'):
            if isinstance(node.get(key), str) and not (secure and key in ('name', 'value')):
                result[key] = text(node[key], 256 if key != 'value' else 512)
        states = node.get('states', [])
        result['states'] = [s for s in states[:32] if isinstance(s, str) and re.fullmatch('[a-z_]{1,32}', s)] if isinstance(states, list) else []
        bounds = rectangle(node.get('bounds'))
        if bounds is not None:
            result['bounds'] = dict(zip(('x', 'y', 'width', 'height'), bounds))
        actions = node.get('available_actions', [])
        if not isinstance(actions, list):
            actions = []
        available = [action for action in actions if action in ('Click', 'TypeText')]
        ref = node.get('ref_id')
        if (not secure and isinstance(ref, str) and REF.fullmatch(ref) and ref.split(':', 1)[0] == '@'+snapshot_id and
                not set(result['states']) & {'disabled', 'hidden', 'offscreen', 'readonly', 'secure'}):
            if ref in seen_refs:
                raise BackendError('INVALID_SNAPSHOT', delivery='not_delivered')
            seen_refs.add(ref)
            if available:
                result.update(ref_id=ref, available_actions=available)
                refs[ref] = available
        children = node.get('children', [])
        if isinstance(children, list):
            output = []
            for child in children:
                value = visit(child, depth+1)
                if value is not None:
                    output.append(value)
                if count >= max_nodes:
                    if len(output) < len(children):
                        clipped = True
                    break
            if output:
                result['children'] = output
        if node.get('subtree_truncated'):
            clipped = True
        return result

    tree = visit(data['tree'], 0)
    if len(json.dumps(tree, separators=(',', ':')).encode()) > max_bytes:
        tree = {'role': 'window', 'children_omitted': True}
        clipped = True
    complete = data.get('complete') is True and not clipped and not data.get('identity_unproven')
    if not complete:
        refs = {}
        def remove_refs(node):
            node.pop('ref_id', None)
            node.pop('available_actions', None)
            for child in node.get('children', []):
                remove_refs(child)
        remove_refs(tree)
    return {'snapshot_id': snapshot_id, 'complete': complete, 'truncated': not complete,
            'tree': tree, 'node_count': count}, refs


class DesktopBackend:
    def __init__(self, task_id, *, mode='legacy', factory=AgentDesktop):
        if mode not in MODES:
            raise ValueError('Unknown desktop backend')
        self.task_id = task_id
        self.mode = mode
        self.factory = factory
        self.adapter = None
        self.reason = None
        self.selection = None

    def __enter__(self):
        if self.mode == 'hybrid':
            candidate = self.factory(self.task_id)
            try:
                self.adapter = candidate.__enter__()
            except BackendError as error:
                candidate.close()
                self.reason = error.code
        return self

    def observe(self, window, identity, legacy_rows, driver, observation_id):
        self.selection = None
        empty = {'backend': self.mode, 'available': False, 'reason': self.reason or 'not_selected'}
        if not self.adapter:
            return empty
        try:
            binding = bind_window(window, identity, legacy_rows, self.adapter.windows(), driver)
            if binding is None:
                return {**empty, 'reason': 'window_binding_unproven'}
            data, refs = bounded_snapshot(self.adapter.snapshot(binding.backend_id))
            if process_identity(identity.pid) != (identity.start_tick, identity.boot_id) or tuple(driver.geometry(identity.window_id)) != binding.client_bounds:
                raise StaleObservation('Window changed during accessibility observation')
            self.selection = (observation_id, binding, refs)
            return {'backend': 'agent-desktop', 'available': True, **data,
                    'operations': sorted({'element_click' for actions in refs.values() if 'Click' in actions} |
                                         {'element_type' for actions in refs.values() if 'TypeText' in actions})}
        except BackendError as error:
            return {**empty, 'reason': error.code}

    def execute(self, name, args, window, identity, legacy_rows, driver):
        selection = self.selection
        if not self.adapter or not selection or args['observation_id'] != selection[0]:
            raise StaleObservation('Accessibility observation is unavailable or stale')
        binding, refs = selection[1:]
        action = 'Click' if name == 'element_click' else 'TypeText'
        if action not in refs.get(args['ref_id'], []):
            raise StaleObservation('Element is not actionable in this observation')
        try:
            current = bind_window(window, identity, legacy_rows, self.adapter.windows(), driver)
            if current != binding:
                raise StaleObservation('Accessibility window identity changed before dispatch')
            self.selection = None
            return self.adapter.act(name, args['ref_id'], args.get('text'))
        except BackendError as error:
            if error.not_delivered:
                if error.retry=='safe' and error.code in ('STALE_REF','SNAPSHOT_NOT_FOUND','AMBIGUOUS_TARGET','ELEMENT_NOT_FOUND'):
                    raise StaleObservation('Accessibility target changed before dispatch') from None
                raise BackendPrecondition() from None
            raise

    def cancel(self):
        if self.adapter:
            self.adapter.cancel()

    def close(self):
        self.selection = None
        if self.adapter:
            self.adapter.close()
            self.adapter = None

    def __exit__(self, *_):
        self.close()
