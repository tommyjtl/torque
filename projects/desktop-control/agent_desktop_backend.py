"""Pinned native CLI transport. No model, shell, physical input or automatic retry."""
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import threading
import time
from backend import ROOT, environment

REF = re.compile(r'^@s[A-Za-z0-9]{1,64}:e[1-9][0-9]{0,8}$')
SNAPSHOT = re.compile(r'^s[A-Za-z0-9]{1,64}$')
DELIVERY = {'not_delivered', 'delivered_verified', 'delivered_unverified', 'delivery_uncertain', 'unknown'}
MAX_OUTPUT = 2 * 1024 * 1024


class BackendError(RuntimeError):
    def __init__(self, code, *, delivery='unknown', retry='unsafe'):
        self.code = code if isinstance(code, str) and re.fullmatch('[A-Z_]{1,64}', code) else 'INVALID_ENVELOPE'
        self.delivery = delivery if delivery in DELIVERY else 'unknown'
        self.retry = retry if retry in ('safe', 'unsafe', 'unknown') else 'unknown'
        super().__init__('agent-desktop failed (' + self.code + ')')

    @property
    def not_delivered(self):
        return self.delivery == 'not_delivered'


def private_directory(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise BackendError('UNSAFE_STATE', delivery='not_delivered', retry='safe')
    return path


def parse_envelope(raw, expected, contract='2.6'):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate field')
            result[key] = value
        return result
    try:
        value = json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if (not isinstance(value, dict) or value.get('version') != contract or
                value.get('command') != expected or type(value.get('ok')) is not bool):
            raise ValueError('envelope')
        if not value['ok']:
            error = value.get('error', {})
            disposition = error.get('disposition', {})
            raise BackendError(error.get('code'), delivery=disposition.get('delivery'), retry=disposition.get('retry'))
        if not isinstance(value.get('data'), (dict, list)):
            raise ValueError('data')
        return value['data']
    except (ValueError, TypeError, AttributeError, RecursionError):
        raise BackendError('INVALID_ENVELOPE') from None


def action_report(data):
    """Keep delivery evidence without echoing app content, text or paths."""
    if not isinstance(data, dict) or not isinstance(data.get('disposition'), dict):
        raise BackendError('INVALID_ENVELOPE')
    disposition = data['disposition']
    if (not isinstance(disposition.get('delivery'),str) or not isinstance(disposition.get('retry'),str) or
            disposition['delivery'] not in DELIVERY or disposition['retry'] not in ('safe','unsafe','unknown')):
        raise BackendError('INVALID_ENVELOPE')
    result = {'backend': 'agent-desktop', 'disposition': {key:disposition[key] for key in ('delivery','retry')}}
    details=data.get('details',{})
    scope = details.get('verification_scope') if isinstance(details,dict) else None
    if scope in ('element_value', 'unavailable'):
        result['verification_scope'] = scope
    result['application_commit_verified'] = False
    return result


class AgentDesktop:
    def __init__(self, task_id, *, root=ROOT, binary=None, popen=subprocess.Popen,
                 clock=time.monotonic, max_output=MAX_OUTPUT):
        if not isinstance(task_id, str) or not re.fullmatch('[a-f0-9]{32}', task_id):
            raise ValueError('Invalid desktop task id')
        self.root = Path(root)
        self.lock = json.loads((self.root/'agent-desktop-lock.json').read_text())
        self.binary = Path(binary) if binary is not None else self.root/'vendor/agent-desktop'/self.lock['version']/'agent-desktop'
        self.state = self.root/'runtime/agent-desktop'/task_id
        self.task_id = task_id
        self.popen = popen
        self.clock = clock
        self.max_output = max_output
        self.cancelled = threading.Event()
        self.process_lock = threading.Lock()
        self.process = None
        self.metrics = {}
        self.ready = False

    def __enter__(self):
        try:
            info = self.binary.lstat()
            expected = self.lock['members']['agent-desktop']
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022 or
                    info.st_size != expected['bytes'] or
                    hashlib.sha256(self.binary.read_bytes()).hexdigest() != expected['sha256']):
                raise OSError('unverified executable')
            private_directory(self.root/'runtime/agent-desktop')
            private_directory(self.state)
            self.env = {**environment(), 'AGENT_DESKTOP_HOME': str(self.state),
                        'AGENT_DESKTOP_SESSION': self.task_id}
            # No manifest means no trace. Never inherit credentials, tracing or headed flags.
            version = self._run(['version'], timeout=3)
            if version.get('version') != self.lock['version'] or version.get('os') != 'linux' or version.get('target') != 'aarch64':
                raise BackendError('VERSION_MISMATCH', delivery='not_delivered', retry='safe')
            status = self._run(['status'], timeout=3)
            if status.get('permissions', {}).get('accessibility', {}).get('state') != 'granted' or 'window' not in status.get('supported_surfaces', []):
                raise BackendError('ACCESSIBILITY_UNAVAILABLE', delivery='not_delivered', retry='safe')
            self.ready = True
            return self
        except OSError:
            self.close()
            raise BackendError('BACKEND_UNAVAILABLE', delivery='not_delivered', retry='safe') from None
        except BaseException:
            self.close()
            raise

    def _run(self, args, *, text=None, timeout=5, mutation=False):
        if self.cancelled.is_set():
            raise BackendError('CANCELLED', delivery='not_delivered')
        began = self.clock()
        process = None
        output = bytearray()
        error_bytes = 0
        try:
            with self.process_lock:
                if self.cancelled.is_set():
                    raise BackendError('CANCELLED', delivery='not_delivered')
                process = self.popen([str(self.binary), *args], env=self.env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
                self.process = process
            if text is not None:
                process.stdin.write(text.encode('utf-8'))
            process.stdin.close()
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ, 'stdout')
                selector.register(process.stderr, selectors.EVENT_READ, 'stderr')
                while selector.get_map():
                    if self.cancelled.is_set():
                        raise BackendError('CANCELLED')
                    if self.clock()-began > timeout:
                        raise BackendError('TIMEOUT')
                    for key, _ in selector.select(.03):
                        chunk = os.read(key.fileobj.fileno(), 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                        elif key.data == 'stdout':
                            output.extend(chunk)
                            if len(output) > self.max_output:
                                raise BackendError('OUTPUT_LIMIT')
                        else:
                            error_bytes += len(chunk)
                            if error_bytes > 8192:
                                raise BackendError('OUTPUT_LIMIT')
            process.wait(timeout=max(.01, timeout-(self.clock()-began)))
            data = parse_envelope(output, args[0], self.lock['json_contract'])
            if process.returncode:
                raise BackendError('PROCESS_FAILED')
            if mutation:
                action_report(data)
            return data
        except OSError:
            raise BackendError('PROCESS_FAILED', delivery='unknown' if process is not None else 'not_delivered') from None
        except subprocess.TimeoutExpired:
            raise BackendError('TIMEOUT') from None
        finally:
            if process is not None:
                self._stop(process)
                for stream in (process.stdin, process.stdout, process.stderr):
                    if stream is not None:
                        stream.close()
                with self.process_lock:
                    if self.process is process:
                        self.process = None
            self.metrics['accessibility_ms'] = self.metrics.get('accessibility_ms', 0.) + (self.clock()-began)*1000

    @staticmethod
    def _stop(process):
        if process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=2.5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            except ProcessLookupError:
                process.wait()

    def windows(self):
        rows = self._run(['list-windows'])
        if not isinstance(rows, list) or len(rows) > 256:
            raise BackendError('INVALID_WINDOWS', delivery='not_delivered')
        return rows

    def snapshot(self, window_id):
        data = self._run(['snapshot', '--window-id', window_id, '--compact', '--include-bounds',
                          '--max-depth', '20', '--timeout-ms', '2000'], timeout=3.5)
        if not isinstance(data, dict) or data.get('window', {}).get('id') != window_id:
            raise BackendError('INVALID_SNAPSHOT', delivery='not_delivered')
        return data

    def act(self, name, ref_id, text=None):
        if name not in ('element_click', 'element_type') or not isinstance(ref_id, str) or not REF.fullmatch(ref_id):
            raise ValueError('Unsupported semantic action')
        args = ['click' if name == 'element_click' else 'type', ref_id, '--timeout-ms', '2000']
        if name == 'element_type':
            if not isinstance(text, str) or not 1 <= len(text) <= 160 or any(not 32 <= ord(c) <= 126 for c in text):
                raise ValueError('Semantic typing requires bounded printable ASCII')
            args += ['--stdin']
        return action_report(self._run(args, text=text, timeout=3.5, mutation=True))

    def cancel(self):
        self.cancelled.set()
        with self.process_lock:
            process = self.process
            if process is not None and process.poll() is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass

    def close(self):
        self.cancel()
        # Only task-owned artifacts, after the child is reaped. No global GC.
        if self.process is None and self.state.is_dir() and not self.state.is_symlink():
            import shutil
            shutil.rmtree(self.state)
        self.ready = False

    def __exit__(self, *_):
        self.close()
