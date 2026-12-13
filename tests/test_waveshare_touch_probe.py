import importlib.util
import io
from contextlib import redirect_stdout
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1]/'projects/waveshare-touch-2026-11-06/probe.py'
SPEC = importlib.util.spec_from_file_location('touch_probe', PATH)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


class TouchProbeTests(unittest.TestCase):
    def test_discovers_adapter_by_tree_identity_instead_of_bus_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp);devices = root/'devices';devices.mkdir()
            tree = root/'tree';target = tree/probe.BUS_NODE;target.mkdir(parents=True)
            wrong = tree/'other';wrong.mkdir()
            for name, node in (('i2c-0', wrong), ('i2c-7', target)):
                p = devices/name;p.mkdir();(p/'of_node').symlink_to(node)
            self.assertEqual(probe.discover_bus(devices, tree), 7)
            p = devices/'i2c-9';p.mkdir();(p/'of_node').symlink_to(target)
            with self.assertRaises(RuntimeError):probe.discover_bus(devices, tree)

    def test_only_short_identity_and_config_reads_can_be_constructed(self):
        for address in probe.ADDRESSES:
            cmd = probe.command(7,address,0x8140,4)
            self.assertEqual(cmd, ['/usr/sbin/i2ctransfer','-y','7',f'w2@0x{address:02x}','0x81','0x40','r4'])
            self.assertNotIn('-f',cmd)
            self.assertEqual(probe.command(7,address,0x8047,8)[-1],'r8')
        for address, register, length in ((0x45,0x8140,4),(0x14,0x8040,1),(0x14,0x8047,186)):
            with self.assertRaises(ValueError):probe.command(0,address,register,length)

    def reader(self, alternate=False):
        calls = []
        def read(bus,address,register,length):
            calls.append((bus,address,register,length))
            if alternate and address==0x14:
                return {'ok':False,'error':'Error: Sending messages failed: No such device or address'}
            return {'ok':True,'bytes':[57,49,49,0] if register==0x8140 else [53,224,1,128,2,5,0,0]}
        return calls,read

    def test_success_reads_only_one_id_and_one_small_header(self):
        calls,read = self.reader()
        result = probe.identify(7,read=read)
        self.assertEqual(len(calls),2)
        self.assertEqual(result[0]['product_id'],'911')
        self.assertEqual(result[0]['config_summary'],{'version':53,'size_x':480,'size_y':640,'max_contacts':5})

    def test_alternative_is_tried_once_after_nack(self):
        calls,read = self.reader(alternate=True)
        result = probe.identify(7,read=read)
        self.assertEqual([c[1] for c in calls],[0x14,0x5d,0x5d])
        self.assertEqual(result[1]['product_id'],'911')

    def test_two_nacks_do_not_create_a_retry_loop(self):
        calls = []
        def read(*args):
            calls.append(args);return {'ok':False,'error':'Remote I/O error'}
        self.assertEqual(len(probe.identify(0,read=read)),2)
        self.assertEqual(len(calls),2)

    def test_busy_or_permission_failure_never_tries_another_address(self):
        for error in ('Permission denied','Device or resource busy','Operation not supported'):
            calls = []
            def read(*args):
                calls.append(args);return {'ok':False,'error':error}
            self.assertEqual(len(probe.identify(0,read=read)),1)
            self.assertEqual(len(calls),1)

    def test_invalid_identity_stops_without_header_or_alternative(self):
        calls = []
        def read(*args):
            calls.append(args);return {'ok':True,'bytes':[255]*4}
        self.assertFalse(probe.identify(0,read=read)[0]['product_id_valid'])
        self.assertEqual(len(calls),1)

    def test_timeout_is_not_retried(self):
        calls = []
        def read(*args):
            calls.append(args);raise subprocess.TimeoutExpired('fixture',3)
        with self.assertRaises(subprocess.TimeoutExpired):probe.identify(0,read=read)
        self.assertEqual(len(calls),1)

    def test_other_printable_identity_is_reported_without_more_reads(self):
        calls = []
        def read(*args):
            calls.append(args);return {'ok':True,'bytes':list(b'ABCD')}
        result=probe.identify(0,read=read)
        self.assertEqual(result[0]['product_id'],'ABCD')
        self.assertFalse(result[0]['expected_gt911_family'])
        self.assertEqual(len(calls),1)

    def state(self):
        return {'kernel':probe.KERNEL,'goodix_module_sha256':probe.MODULE_SHA,
                'touch_status':'disabled','touch_compatible':'goodix,gt911',
                'touch_clients_present':[],'panel_driver':'ws_touchscreen','i2c_accessible':True,
                'torque':{'ready':True,'active':False,'pending':0,'maintenance':None,'owner':None}}

    def test_guard_refuses_busy_and_changed_system_state(self):
        probe.guard(self.state())
        for key,value in (('active',True),('pending',1),('maintenance','update'),('owner','other'),('ready',False)):
            state = self.state();state['torque'][key]=value
            with self.subTest(key=key),self.assertRaises(RuntimeError):probe.guard(state)
        for key,value in (('kernel','other'),('goodix_module_sha256','changed'),('touch_status','okay'),
                          ('touch_clients_present',['0-0014']),('panel_driver','other')):
            state=self.state();state[key]=value
            with self.subTest(key=key),self.assertRaises(RuntimeError):probe.guard(state)
        state=self.state();state['i2c_accessible']=False
        with self.assertRaises(PermissionError):probe.guard(state)

    def test_default_main_performs_preflight_without_a_transfer(self):
        with patch.object(probe,'preflight',return_value=self.state()), \
             patch.object(probe,'identify') as read, \
             patch('sys.argv',['probe.py']), redirect_stdout(io.StringIO()):
            probe.main()
        read.assert_not_called()
