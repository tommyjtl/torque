import importlib.util
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'projects/waveshare-2-8-dsi/enable_lan_vnc.py'
spec = importlib.util.spec_from_file_location('vnc_verification', SOURCE)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


class ListenerTests(unittest.TestCase):
    def test_exact_wifi_listener_passes(self):
        result = verify.listener_addresses('LISTEN 0 32 192.168.1.141:5900 0.0.0.0:*\n', '192.168.1.141')
        self.assertEqual(result, {'192.168.1.141:5900'})

    def test_observed_extra_ipv6_listener_still_fails_closed(self):
        output = 'LISTEN 0 32 192.168.1.141:5900 0.0.0.0:*\nLISTEN 0 32 [::]:5900 [::]:*\n'
        with self.assertRaisesRegex(RuntimeError, 'Unexpected'):
            verify.listener_addresses(output, '192.168.1.141')

    def test_missing_wildcard_or_wrong_interface_is_rejected(self):
        for address in ('', '0.0.0.0:5900', '127.0.0.1:5900', '192.168.1.142:5900'):
            output = 'LISTEN 0 32 ' + address + ' 0.0.0.0:*\n' if address else ''
            with self.subTest(address=address), self.assertRaises(RuntimeError):
                verify.listener_addresses(output, '192.168.1.141')
