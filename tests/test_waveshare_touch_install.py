import hashlib
import io
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr

ROOT=Path(__file__).resolve().parents[1]/'projects/waveshare-touch-install-2026-11-07'


def load(name):
    spec=importlib.util.spec_from_file_location('install_test_'+name,ROOT/(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


service,manage=load('service'),load('manage')


class PackageTests(unittest.TestCase):
    def fixture(self,root):
        for n in service.PAYLOAD:(root/n).write_bytes(b'fixture-'+n.encode())
        m={'schema':1,'kernel':service.KERNEL,'calibration':{'invert_x':True,'invert_y':True},
           'module':{'version':'2026.11.07','srcversion':'D01040C18BECD3148390440','vermagic':service.KERNEL+' SMP preempt mod_unload aarch64',
                     'alias':'i2c:torque_gt911','depends':''},
           'files':{n:service.digest(root/n) for n in service.PAYLOAD}}
        self.save(root,m);return m

    def save(self,root,m):
        base={k:v for k,v in m.items() if k!='id'}
        m['id']=hashlib.sha256(json.dumps(base,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:20]
        (root/'manifest.json').write_text(json.dumps(m))

    def test_frozen_payload_and_variable_width_kernel_srcversion_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);m=self.fixture(p)
            self.assertEqual(service.load_manifest(p,False),m)
            (p/'service.py').write_text('changed')
            with self.assertRaisesRegex(RuntimeError,'file changed'):service.load_manifest(p,False)

    def test_unknown_files_and_unsupported_kernel_or_calibration_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            for case in ('extra','kernel','calibration'):
                m=self.fixture(p)
                if case=='extra':m['files']['../outside']='x'
                if case=='kernel':m['kernel']='unreviewed'
                if case=='calibration':m['calibration']['invert_x']=False
                self.save(p,m)
                with self.assertRaises(RuntimeError):service.load_manifest(p,False)

    def test_symlink_payload_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);m=self.fixture(p)
            (p/'service.py').rename(p/'elsewhere');(p/'service.py').symlink_to(p/'elsewhere')
            with self.assertRaisesRegex(RuntimeError,'file changed'):service.load_manifest(p,False)


class SoakTests(unittest.TestCase):
    def check(self,freeze=None,error_at=None,active=False):
        t=[0]
        def read():
            ticks=min(t[0],freeze) if freeze is not None else t[0]
            return {'polls':int(ticks*40),'uptime_ms':int(t[0]*1000),'errors':int(error_at is not None and t[0]>=error_at),
                    'ack_errors':0,'degraded':0,'wait_release':0,'suspended':0,'active':int(active)}
        return manage.continuous_check(read,clock=lambda:t[0],pause=lambda n:t.__setitem__(0,t[0]+n))

    def test_success_proves_progress_beyond_90_seconds(self):
        result=self.check()
        self.assertTrue(result['passed']);self.assertGreaterEqual(result['last']['uptime_ms'],120000)

    def test_old_lifetime_cap_cannot_pass_by_accumulating_early_polls(self):
        with self.assertRaisesRegex(RuntimeError,'polling stopped'):self.check(freeze=90)

    def test_driver_error_or_held_contact_blocks_acceptance(self):
        with self.assertRaisesRegex(RuntimeError,'driver reported'):self.check(error_at=40)
        with self.assertRaisesRegex(RuntimeError,'Lift fingers'):self.check(active=True)


class ServiceOwnershipTests(unittest.TestCase):
    def paths(self,root):
        real=Path
        def mapped(value='.'):
            text=str(value)
            if text.startswith('/sys/') or text.startswith('/proc/'):
                return root/text.lstrip('/')
            return real(value)
        return mapped

    def client(self,root,name=None):
        p=root/'sys/bus/i2c/devices/0-0014';p.mkdir(parents=True)
        (p/'name').write_text(name or service.CLIENT)
        adapter=p.parent/'i2c-0';adapter.mkdir();return p

    def test_stop_refuses_foreign_or_replaced_client_without_unloading(self):
        for foreign in (True,False):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);p=self.client(root,'foreign' if foreign else None)
                state={'bus':0,'client_claim':True,'module_claim':True,'client_inode':p.stat().st_ino+int(not foreign)}
                with patch.object(service,'Path',side_effect=self.paths(root)),patch.object(service,'read_state',return_value=state), \
                     patch.object(service,'bus_number',return_value=0),patch.object(service,'command') as command:
                    with self.assertRaises(RuntimeError):service.stop({})
                    command.assert_not_called()
                self.assertTrue(p.exists());self.assertFalse((p.parent/'i2c-0/delete_device').exists())

    def test_owned_client_is_removed_before_owned_module_and_stop_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=self.client(root);runtime=root/'run';runtime.mkdir();(runtime/'state.json').write_text('{}')
            module=root/'sys/module/torque_gt911';module.mkdir(parents=True)
            state={'bus':0,'client_claim':True,'module_claim':True,'client_inode':p.stat().st_ino}
            log=[];original=Path.write_text
            def write(path,text,*a,**kw):
                if path.name=='delete_device':log.append('delete');shutil.rmtree(p);return len(text)
                return original(path,text,*a,**kw)
            def command(*args):log.append(args);module.rmdir()
            with patch.object(service,'Path',side_effect=self.paths(root)),patch.object(service,'RUNTIME',runtime), \
                 patch.object(service,'read_state',side_effect=[state,None]),patch.object(service,'bus_number',return_value=0), \
                 patch.object(service,'loaded_matches',return_value=True),patch.object(service,'command',side_effect=command), \
                 patch.object(Path,'write_text',write):
                service.stop({});service.stop({})
            self.assertEqual(log,['delete',('/usr/sbin/rmmod',service.MODULE)])
            self.assertFalse((runtime/'state.json').exists())

    def test_changed_loaded_module_is_detected_before_client_deletion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=self.client(root);(root/'sys/module/torque_gt911').mkdir(parents=True)
            state={'bus':0,'client_claim':True,'module_claim':True,'client_inode':p.stat().st_ino}
            with patch.object(service,'Path',side_effect=self.paths(root)),patch.object(service,'read_state',return_value=state), \
                 patch.object(service,'loaded_matches',side_effect=RuntimeError('module changed')),patch.object(service,'command') as command:
                with self.assertRaisesRegex(RuntimeError,'module changed'):service.stop({})
                command.assert_not_called()
            self.assertTrue(p.exists())

    def test_start_does_not_take_over_existing_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);devices=root/'sys/bus/i2c/devices';devices.mkdir(parents=True)
            panel=devices/'0-0045';panel.mkdir();driver=root/'ws_touchscreen';driver.mkdir();(panel/'driver').symlink_to(driver)
            dt=root/('sys/firmware/devicetree/base/'+service.BUS_NODE+'/goodix@14');dt.mkdir(parents=True);(dt/'status').write_bytes(b'disabled\0')
            (root/'sys/module/torque_goodix_trial').mkdir(parents=True)
            with patch.object(service,'Path',side_effect=self.paths(root)),patch.object(service,'read_state',return_value=None), \
                 patch.object(service,'bus_number',return_value=0),patch.object(service,'digest',return_value=service.CCI_SHA), \
                 patch.object(service.os,'uname',return_value=types.SimpleNamespace(release=service.KERNEL,machine='aarch64')), \
                 patch.object(service,'command') as command,patch.object(service,'write_state') as write:
                with self.assertRaisesRegex(RuntimeError,'already loaded'):service.start({})
                command.assert_not_called();write.assert_not_called()


class InstallLifecycleTests(unittest.TestCase):
    def flow(self,root,fail=False):
        bundle=root/'bundle';bundle.mkdir();m=PackageTests().fixture(bundle)
        prefix=root/'usr/local/lib/torque-touch';unit=root/'etc/systemd/system/torque-touch.service';unit.parent.mkdir(parents=True)
        recfile=root/'var/lib/torque-touch/install.json';protected=root/'display-existing';protected.write_text('preserve')
        state={'active':False,'enabled':False,'t':0};calls=[]
        before={'kernel':service.KERNEL,'linux_boot_id':'boot','bus':0,'touch_status':'disabled','panel_driver':'ws_touchscreen',
                'goodix_module_sha256':'pinned','protected_hashes':{'display':'same'},
                'torque':{'release':'unchanged','daemon_epoch':'unchanged','mcu_boot_id':1,'ready':True}}
        def snapshot():
            return {'owned':state['active'],'module_loaded':state['active'],'client_present':state['active']}
        def stats():
            return {'polls':int(state['t']*40),'uptime_ms':int(state['t']*1000),'errors':int(fail and state['t']>=40),
                    'ack_errors':0,'degraded':0,'wait_release':0,'suspended':0,'active':0}
        fake=types.SimpleNamespace(trusted=lambda p:None,load_manifest=lambda path,**kw:service.load_manifest(path,False),
             status=lambda m:snapshot(),stats=lambda p:stats(),read_state=lambda m:{'bus':0},
             owned_client=lambda s:True,loaded_matches=lambda m:True,client_for=lambda s:root/'fake-client')
        def command(*args):
            calls.append(args)
            action=args[1]
            if action=='show':return 'not-found'
            if action=='is-active':return 'active'
            if action=='is-enabled':return 'enabled' if state['enabled'] else 'disabled'
            if action=='start':state['active']=True
            if action=='enable':
                self.assertGreaterEqual(state['t'],120)
                state['enabled']=True
            if action=='disable':state.update(active=False,enabled=False)
            return ''
        original=manage.continuous_check
        def soak(read,**kw):
            return original(read,clock=lambda:state['t'],pause=lambda n:state.__setitem__('t',state['t']+n))
        realpath=Path
        def paths(value='.'):
            return root/'sys/module' if str(value)=='/sys/module' else realpath(value)
        with patch.object(manage,'ROOT',bundle),patch.object(manage,'PREFIX',prefix),patch.object(manage,'UNIT',unit), \
             patch.object(manage,'RECORD',recfile),patch.object(manage,'load',return_value=fake), \
             patch.object(manage,'Path',side_effect=paths),patch.object(manage,'run',side_effect=command), \
             patch.object(manage,'continuous_check',side_effect=soak),patch.object(manage,'check_display',return_value={'rotation':'left'}), \
             patch('signal.signal'),redirect_stderr(io.StringIO()):
            baseline=types.SimpleNamespace(preflight=lambda:before,guard=lambda s:None)
            if fail:
                with self.assertRaisesRegex(RuntimeError,'driver reported'):
                    manage.install(m,fake,baseline)
                self.assertFalse(state['enabled']);self.assertFalse(state['active'])
                self.assertFalse(unit.exists());self.assertFalse((prefix/'current').exists())
                self.assertEqual(json.loads(recfile.read_text())['phase'],'rolled-back')
                self.assertFalse(any(c[1]=='enable' for c in calls))
            else:
                result=manage.install(m,fake,baseline)
                self.assertTrue(result['installed']);self.assertTrue(state['enabled'])
                self.assertEqual(json.loads(recfile.read_text())['phase'],'complete')
                restart_count=len([c for c in calls if c[1]=='start'])
                self.assertTrue(manage.install(m,fake,baseline)['already_installed'])
                self.assertEqual(restart_count,len([c for c in calls if c[1]=='start']))
                result=manage.rollback(m,fake)
                self.assertTrue(result['rolled_back']);self.assertFalse(unit.exists())
                self.assertTrue((prefix/m['id']).is_dir())
            self.assertEqual(protected.read_text(),'preserve')
            for c in calls:
                if c[1] in ('start','enable','disable'):
                    self.assertIn('torque-touch.service',c)
        return state

    def test_install_enables_only_after_soak_and_same_package_does_not_restart(self):
        with tempfile.TemporaryDirectory() as tmp:self.flow(Path(tmp))

    def test_failed_soak_rolls_back_only_new_touch_and_never_enables_startup(self):
        with tempfile.TemporaryDirectory() as tmp:self.flow(Path(tmp),fail=True)

    def test_unit_orders_before_desktop_without_starting_existing_services(self):
        unit=manage.unit_text(Path('/usr/local/lib/torque-touch')/('a'*20))
        self.assertIn('After=systemd-udev-trigger.service torque-display.service',unit)
        self.assertIn('Before=display-manager.service',unit)
        self.assertIn('ExecStopPost=',unit)
        self.assertNotIn('\nRequires=',unit);self.assertNotIn('\nWants=',unit)
        self.assertNotIn('torque.service',unit)

    def test_changed_unit_blocks_rollback_before_any_systemctl(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);prefix=root/'prefix';prefix.mkdir();unit=root/'touch.service';unit.write_text('external modification')
            fake=types.SimpleNamespace(load_manifest=lambda *a,**k:{},trusted=lambda *a:None)
            with patch.object(manage,'PREFIX',prefix),patch.object(manage,'UNIT',unit),patch.object(manage,'record',return_value={'package':'a','phase':'complete'}),patch.object(manage,'run') as run:
                with self.assertRaisesRegex(RuntimeError,'unit was changed'):manage.rollback({'id':'a'},fake)
                run.assert_not_called()

    def test_completed_install_is_read_only_and_does_not_restart(self):
        installed=types.SimpleNamespace(status=lambda m:{'owned':True,'module_loaded':True},loaded_matches=lambda m:True,
                                        owned_client=lambda s:True,read_state=lambda m:{})
        baseline=types.SimpleNamespace(preflight=lambda:{})
        rec={'package':'a','phase':'complete'}
        with patch.object(manage,'record',return_value=rec),patch.object(manage,'verify_owned_install',return_value=Path('/owned')), \
             patch.object(manage,'load',return_value=installed),patch.object(manage,'check_display',return_value={}), \
             patch.object(manage,'run',side_effect=['active','enabled']) as run:
            result=manage.install({'id':'a'},None,baseline)
        self.assertTrue(result['already_installed']);self.assertFalse(result['restarted'])
        self.assertEqual([c.args[1] for c in run.call_args_list],['is-active','is-enabled'])

    def test_disabled_startup_is_reported_without_implicit_enable(self):
        installed=types.SimpleNamespace(status=lambda m:{'owned':True,'module_loaded':True})
        with patch.object(manage,'record',return_value={'package':'a','phase':'complete'}), \
             patch.object(manage,'verify_owned_install',return_value=Path('/owned')),patch.object(manage,'load',return_value=installed), \
             patch.object(manage,'run',side_effect=['active','disabled']) as run,patch.object(manage,'check_display',return_value={}):
            with self.assertRaisesRegex(RuntimeError,'no implicit re-enable'):
                manage.install({'id':'a'},None,types.SimpleNamespace(preflight=lambda:{}))
        self.assertEqual(len(run.call_args_list),2)

    def test_mapping_guard_refuses_rotation_and_extra_displays_without_changing_them(self):
        text='Screen 0: minimum 320 x 200, current 640 x 480, maximum 16383 x 16383\nDSI-1 connected 640x480+0+0 left (normal left right)\n'
        self.assertEqual(manage.parse_display(text)['rotation'],'left')
        for bad in (text.replace('+0+0 left','+0+0 right'),text.replace('current 640 x 480','current 480 x 640'),text+'HDMI-1 connected 800x600+640+0 normal\n'):
            with self.assertRaises(RuntimeError):manage.parse_display(bad)


class KernelPolicyTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'),'Native C compiler missing')
    def test_actual_recovery_bounds_wire_chunks_and_normalized_calibration(self):
        source=r'''
#include <assert.h>
#include <errno.h>
#include <math.h>
#include "gt911_protocol.h"
#include "gt911_policy.h"
static int offset,calls;
static int read_fake(void *ctx,unsigned short reg,unsigned char *out,int n) {
 (void)ctx;
 assert(n>0 && n<=12);
 assert(reg==0x8047+offset);
 for(int i=0;i<n;i++) {
  out[i]=(reg+i)&255;
 }
 offset+=n;
 calls++;
 return 0;
}
int main(void) {
 unsigned char config[186];assert(trial_read_chunks(0,0x8047,config,186,read_fake)==0);assert(calls==16 && offset==186);
 struct trial_contact points[5];unsigned char empty[2]={0x80,0};assert(trial_decode(empty,2,points)==0);
 unsigned int delays[]={1000,2000,4000,8000,16000,30000};
 for(unsigned int i=0;i<100;i++)assert(gt911_backoff_ms(i)==delays[i<5?i:5]);
 for(unsigned int max=479;max<=639;max+=160)for(unsigned int x=0;x<=max;x++) {
  assert(gt911_axis(x,max,0)==x);assert(gt911_axis(x,max,1)<=max);
  assert(fabs((double)gt911_axis(x,max,1)/max-(1.0-(double)x/max))<1e-12);
 }
 return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'test.c').write_text(source)
            r=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'driver'),str(p/'test.c'),'-o',str(p/'test')],text=True,capture_output=True,timeout=30)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(subprocess.run([str(p/'test')],capture_output=True,timeout=5).returncode,0)
