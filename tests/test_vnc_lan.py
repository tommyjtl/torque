import importlib.util
import ipaddress
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / 'projects/waveshare-2-8-dsi/vnc_lan.py'
SPEC = importlib.util.spec_from_file_location('vnc_lan', PATH)
lan = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lan)
UPDATE_SPEC = importlib.util.spec_from_file_location('vnc_follow_update', PATH.with_name('update_vnc_follow.py'))
update = importlib.util.module_from_spec(UPDATE_SPEC)
UPDATE_SPEC.loader.exec_module(update)


class LanTests(unittest.TestCase):
    def device(self, name='wlan0', address='192.168.1.141', prefix=24):
        return {'ifname': name, 'operstate': 'UP', 'addr_info': [
            {'family': 'inet', 'scope': 'global', 'local': address, 'prefixlen': prefix}]}

    def test_chooses_wifi_instead_of_container_interfaces(self):
        selected = lan.select_lan([self.device('docker0', '172.17.0.1', 16), self.device()])
        self.assertEqual(str(selected), '192.168.1.141/24')

    def test_public_and_ambiguous_addresses_are_refused(self):
        for devices in ([self.device(address='8.8.8.8')], [self.device(), self.device(address='192.168.1.142')], []):
            with self.subTest(devices=devices), self.assertRaises(RuntimeError):
                lan.select_lan(devices)

    def test_allow_prefixes_exactly_cover_non_octet_subnets(self):
        self.assertEqual(lan.allow_prefixes(ipaddress.ip_network('192.168.1.0/24')), ['192.168.1.'])
        self.assertEqual(lan.allow_prefixes(ipaddress.ip_network('192.168.0.0/23')), ['192.168.0.', '192.168.1.'])
        values = lan.allow_prefixes(ipaddress.ip_network('192.168.1.0/25'))
        self.assertEqual(len(values), 128)
        self.assertIn('192.168.1.127', values)
        self.assertNotIn('192.168.1.128', values)

    def session(self, **changes):
        return {'Seat': 'seat0', 'Active': 'yes', 'Remote': 'no', 'Type': 'x11',
                'Class': 'user', 'Display': ':0', **changes}

    def test_follows_local_desktop_and_greeter_without_fallback(self):
        desktop = lan.session_display('5', self.session())
        greeter = lan.session_display('c2', self.session(Class='greeter', Display=':1'))
        self.assertEqual(desktop['display'], ':0')
        self.assertEqual(greeter['display'], ':1')
        self.assertEqual(greeter['auth'], '/var/run/lightdm/root/:1')
        for change in ({'Active': 'no'}, {'Remote': 'yes'}, {'Seat': 'seat1'},
                       {'Type': 'wayland'}, {'Class': 'manager'}, {'Display': 'host:0'},
                       {'Display': ':1;bad'}, {'Display': ''}):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                lan.session_display('5', self.session(**change))
        with self.assertRaises(RuntimeError):
            lan.session_display('../5', self.session())

    def test_each_display_keeps_password_and_network_restrictions(self):
        interface = ipaddress.ip_interface('192.168.1.141/24')
        for display in (':0', ':1'):
            cmd = lan.vnc_command(interface, lan.session_display('5', self.session(Display=display)))
            for flag, value in (('-listen', '192.168.1.141'), ('-allow', '192.168.1.'),
                                ('-rfbport', '5900'), ('-rfbportv6', '-1'),
                                ('-rfbauth', str(lan.PASSWORD)), ('-display', display)):
                self.assertEqual(cmd[cmd.index(flag)+1], value)
            self.assertIn('-noipv6', cmd)
            self.assertNotIn('-nopw', cmd)
            self.assertNotIn('guess', cmd)

    def test_auth_metadata_refuses_symlinks_and_writable_cookies(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'auth'
            path.write_text('test fixture, not a real cookie')
            path.chmod(0o600)
            self.assertEqual(len(lan.validate_auth({'auth': str(path)}, owner=os.getuid())), 2)
            path.chmod(0o666)
            with self.assertRaises(RuntimeError):
                lan.validate_auth({'auth': str(path)}, owner=os.getuid())
            path.chmod(0o600)
            link = Path(tmp)/'link'
            link.symlink_to(path)
            with self.assertRaises(RuntimeError):
                lan.validate_auth({'auth': str(link)}, owner=os.getuid())

    def test_switch_closes_old_listener_before_starting_new_and_fails_closed(self):
        events = []
        class Child:
            code = None
            def poll(self): return self.code
        def start(command):
            events.append(('start', command))
            return Child()
        def stop(child): events.append(('stop', child))
        follower = lan.DisplayFollower(start=start, stop=stop)
        follower.update(('desktop',), ['desktop'])
        first = follower.child
        follower.update(('desktop',), ['desktop'])
        self.assertEqual(len(events), 1)
        follower.update(('greeter',), ['greeter'])
        self.assertEqual(events[1], ('stop', first))
        self.assertEqual(events[2], ('start', ['greeter']))
        follower.update(None)
        self.assertIsNone(follower.child)
        self.assertEqual(events[-1][0], 'stop')
        follower.close()
        self.assertEqual(len(events), 4)

    def test_exited_child_is_reaped_and_replaced(self):
        class Child:
            code = None
            def poll(self): return self.code
        children, reaped = [], []
        def start(command):
            children.append(Child())
            return children[-1]
        follower = lan.DisplayFollower(start=start, stop=reaped.append)
        follower.update(('desktop',), ['command'])
        children[0].code = 1
        follower.update(('desktop',), ['command'])
        self.assertEqual(reaped, [children[0]])
        self.assertEqual(len(children), 2)

    def test_password_metadata_check_never_reads_password_contents(self):
        class Password:
            def lstat(self):
                return SimpleNamespace(st_mode=0o100600, st_uid=0, st_size=8,
                                       st_ino=12, st_mtime_ns=34)
        self.assertEqual(update.private_metadata(Password()), (12, 34, 0, 0o600, 8))

    def test_follow_update_requires_password_only_rfb_authentication(self):
        class Connection:
            def __init__(self, methods):
                self.data = bytearray(b'RFB 003.008\n'+bytes([len(methods), *methods]))
                self.sent = []
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def recv(self, size):
                # Fragment every byte to exercise bounded exact reads.
                result = bytes(self.data[:1])
                del self.data[:1]
                return result
            def sendall(self, data): self.sent.append(data)
        for methods in ([2], [1], [1, 2], []):
            connection = Connection(methods)
            with self.subTest(methods=methods), patch.object(update.socket, 'create_connection', return_value=connection):
                if methods == [2]:
                    self.assertEqual(update.security_types('192.168.1.141'), [2])
                else:
                    with self.assertRaises(RuntimeError):
                        update.security_types('192.168.1.141')
                self.assertEqual(connection.sent, [b'RFB 003.008\n'])
