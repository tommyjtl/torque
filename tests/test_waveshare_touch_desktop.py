import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]/'projects/waveshare-touch-2026-11-06'


def load(name):
    spec = importlib.util.spec_from_file_location('test_desktop_' + name, ROOT/(name+'.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


desktop, visual, bridge, trial = [load(n) for n in ('desktop_input','visual','desktop_bridge','trial')]


class FakeXInput:
    def __init__(self):
        self.ids = '18\n'
        self.props = {'Device Node':'"/dev/input/event7"', 'Device Enabled':'1',
                      desktop.CTM:'0, -1, 1, 1, 0, 0, 0, 0, 1',
                      desktop.CAL:'1, 0, 0, 0, 1, 0, 0, 0, 1'}
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == 'list':
            return self.ids
        if args[0] == 'list-props':
            return '\n'.join(f'\t{name} ({i+100}):\t{value}' for i,(name,value) in enumerate(self.props.items()))
        if args[0] in ('enable','disable'):
            self.props['Device Enabled'] = '1' if args[0]=='enable' else '0'
        elif args[0] == 'set-prop':
            if args[3] == desktop.CAL and self.props['Device Enabled'] == '0':
                raise RuntimeError('BadMatch: libinput cannot change properties on a disabled device')
            self.props[args[3]] = ', '.join(args[4:])
        else:
            raise AssertionError(args)
        return ''


class XInputSafetyTests(unittest.TestCase):
    def test_replaces_one_transform_without_stacking_and_restores_disabled(self):
        fake = FakeXInput()
        x = desktop.XInput('/dev/input/event7', fake)
        result = x.configure()
        self.assertEqual(result['configured']['ctm'], desktop.INVERT)
        self.assertEqual(result['configured']['libinput_calibration'], desktop.IDENTITY)
        self.assertEqual(result['configured']['enabled'], 0)
        x.arm()
        self.assertEqual(fake.props['Device Enabled'], '1')
        restored = x.restore_disabled()
        self.assertTrue(restored['restored'])
        self.assertEqual(restored['properties']['ctm'], result['before']['ctm'])
        self.assertEqual(restored['properties']['libinput_calibration'], result['before']['libinput_calibration'])
        self.assertEqual(restored['properties']['enabled'], 0)
        self.assertFalse(any(c[0]=='set-prop' and c[3]==desktop.CAL for c in fake.calls))

    def test_disabled_driver_property_failure_is_not_repeated_during_setup_or_restore(self):
        fake=FakeXInput();fake.props['Device Enabled']='0'
        with self.assertRaisesRegex(RuntimeError,'BadMatch'):
            fake('set-prop','--type=float','18',desktop.CAL,*map(str,desktop.IDENTITY))
        fake.props['Device Enabled']='1';fake.calls.clear()
        x=desktop.XInput('/dev/input/event7',fake)
        x.configure();x.arm();x.restore_disabled()
        self.assertTrue(all(c[3]==desktop.CTM for c in fake.calls if c[0]=='set-prop'))

    def test_non_identity_driver_calibration_stops_before_any_mutation(self):
        fake=FakeXInput();fake.props[desktop.CAL]='1, 0, .1, 0, 1, .1, 0, 0, 1'
        x=desktop.XInput('/dev/input/event7',fake)
        with self.assertRaisesRegex(RuntimeError,'identity libinput'):
            x.configure()
        self.assertEqual(x.before['libinput_calibration'][2],.1)
        self.assertFalse(any(c[0] in ('enable','disable','set-prop') for c in fake.calls))

    def test_wrong_node_ambiguous_name_or_disabled_device_cannot_be_overridden(self):
        for mode in ('wrong-node','ambiguous','disabled'):
            fake = FakeXInput()
            if mode=='wrong-node': fake.props['Device Node']='"/dev/input/event8"'
            if mode=='ambiguous': fake.ids='18\n19\n'
            if mode=='disabled': fake.props['Device Enabled']='0'
            x = desktop.XInput('/dev/input/event7', fake)
            with patch.object(desktop.time,'monotonic',side_effect=[0,5]), self.assertRaises(RuntimeError):
                x.configure()
            self.assertFalse(any(c[0] in ('enable','disable','set-prop') for c in fake.calls))

    def test_reused_device_identity_is_left_alone(self):
        fake = FakeXInput()
        x = desktop.XInput('/dev/input/event7',fake)
        x.configure()
        fake.calls.clear()
        fake.props['Device Node']='"/dev/input/event8"'
        with self.assertRaises(RuntimeError): x.disable()
        self.assertFalse(any(c[0] in ('enable','disable','set-prop') for c in fake.calls))

    def test_missing_or_nonfinite_calibration_is_rejected(self):
        for text in ('nan,0,0,0,1,0,0,0,1','1,0,0'):
            with self.assertRaises(RuntimeError): desktop.matrix(text)
        fake = FakeXInput();del fake.props[desktop.CAL]
        with self.assertRaises(RuntimeError): desktop.XInput('/dev/input/event7',fake).configure()
        self.assertFalse(any(c[0]=='disable' for c in fake.calls))


class DesktopEventTests(unittest.TestCase):
    def test_only_the_matched_touch_device_can_score(self):
        m=visual.Alignment();e=desktop.DesktopEvents(m);e.expected_touch_id=18
        with self.assertRaisesRegex(RuntimeError,'another touch device'):
            e.finger('down',19,1,.5,.5)
        self.assertEqual(e.downs,0)

    def test_contact_event_ledgers_are_bounded_and_release_is_recorded(self):
        m=visual.Alignment();e=desktop.DesktopEvents(m)
        for i in range(30):
            e.finger('down',18,i,.5,.5);e.finger('up',18,i,.5,.5)
        report=e.report()
        self.assertEqual(len(report['contact_events']),48)
        self.assertTrue(report['contact_events_truncated'])
        self.assertEqual(report['contact_events'][0]['event'],'down')
        self.assertEqual(report['contact_events'][1]['event'],'up')

    def test_already_transformed_sdl_pixels_are_not_inverted_again(self):
        m = visual.Alignment();e = desktop.DesktopEvents(m)
        x,y = visual.TARGETS[0]
        e.finger('down',1,5,x/639,y/479)
        self.assertFalse(m.taps)
        e.finger('up',1,5,x/639,y/479)
        self.assertEqual(len(m.taps),1)
        self.assertAlmostEqual(m.taps[0]['error_pixels'],0)
        self.assertEqual((e.downs,e.ups),(1,1))

    def test_mouse_synthetic_events_and_unknown_release_do_not_score(self):
        m = visual.Alignment();e = desktop.DesktopEvents(m)
        for kind in ('mouse','up','motion'):
            with self.assertRaises((RuntimeError,ValueError)):
                e.finger(kind,1,1,.5,.5)
        self.assertFalse(m.taps)

    def test_sdl_up_coordinate_is_included_before_releasing(self):
        m = visual.Alignment();e = desktop.DesktopEvents(m)
        for i,(x,y) in enumerate(visual.TARGETS):
            e.finger('down',1,i,x/639,y/479)
            e.finger('up',1,i,x/639,y/479)
        for i in range(16):
            e.finger('down' if i==0 else 'motion',1,99,(128+i*24)/639,240/479)
        e.finger('up',1,99,512/639,240/479)
        self.assertTrue(m.done)
        self.assertEqual(m.drag['end_error_pixels'],0)
        self.assertEqual(e.report()['active_fingers'],0)


class DesktopBridgeTests(unittest.TestCase):
    def test_arm_and_registry_confirmation_precede_exclusive_grab_release(self):
        v=bridge.DesktopBridge();log=[]
        class Initial:
            slots={};dropped=0;buffer=b''
            def report(self):return {'active_at_end':0}
        owned=types.SimpleNamespace(fd=19,set_grab=lambda value:log.append(('grab',value)))
        idle={'ready':True,'active':False,'pending':0,'owner':None,'maintenance':None}
        def wait(kind,timeout):
            log.append(('wait',kind))
            if kind=='configured':return {'configuration':{'before':{'device_id':'18'}}}
            return {'sdl_touch_ready':{'touch_id':18,'registered_ids_after':[18],
                                      'active_fingers':0,'synthetic_touch_sent':False}}
        with patch.object(v,'send',side_effect=lambda obj:log.append(('send',obj['desktop_action']))), \
             patch.object(v,'wait',side_effect=wait),patch.object(bridge.os,'read',side_effect=BlockingIOError):
            v.activate(owned,types.SimpleNamespace(torque_status=lambda:idle),Initial,'event7')
        self.assertLess(log.index(('wait','armed')),log.index(('grab',False)))

    def test_specific_setup_error_and_snapshot_are_retained(self):
        v=bridge.DesktopBridge()
        packet={'kind':'error','operation':'configure','error':'Expected identity libinput calibration',
                'xinput_before':{'enabled':1,'node':'/dev/input/event7'}}
        with patch.object(v,'receive',return_value=[json.dumps(packet)]):
            with self.assertRaisesRegex(RuntimeError,'configure failed: Expected identity'):
                v.messages()
        self.assertEqual(v.setup_error,packet)
    def test_driver_errors_or_halt_prevent_desktop_acceptance(self):
        self.assertTrue(bridge.healthy_stats('polls=100 reports=20 errors=0 ack_errors=0 halted=0'))
        for stats in ('polls=100 reports=20 errors=1 ack_errors=0 halted=0',
                      'polls=100 reports=20 errors=0 ack_errors=1 halted=0',
                      'polls=100 reports=20 errors=0 ack_errors=0 halted=1',
                      'polls=100 reports=0 errors=0 ack_errors=0 halted=0'):
            self.assertFalse(bridge.healthy_stats(stats))
    def test_grab_state_is_idempotent_and_regrab_happens_on_same_fd(self):
        o = trial.OwnedTrial(0,Path('/unused'))
        o.fd=19
        with patch.object(trial.fcntl,'ioctl') as ioctl:
            o.set_grab(True);o.set_grab(True);o.set_grab(False);o.set_grab(True)
        self.assertEqual([c.args for c in ioctl.call_args_list],[(19,trial.EVIOCGRAB,1),(19,trial.EVIOCGRAB,0),(19,trial.EVIOCGRAB,1)])

    def test_busy_work_before_activation_keeps_exclusive_grab(self):
        v=bridge.DesktopBridge()
        owned=types.SimpleNamespace(set_grab=lambda value: self.fail('must remain grabbed'))
        busy={'ready':True,'active':True,'pending':0,'owner':None,'maintenance':None}
        with patch.object(v,'send'),patch.object(v,'wait',return_value={'configuration':{}}):
            with self.assertRaisesRegex(RuntimeError,'Other Torque work'):
                v.activate(owned,types.SimpleNamespace(torque_status=lambda:busy),None,'event7')

    def test_raw_data_cannot_make_ui_pass_and_ui_needs_matching_physical_counts(self):
        for count in (0,6):
            with self.subTest(raw_count=count),tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp);(p/'trial_stats').write_text('polls=100 reports=20 errors=0 ack_errors=0 halted=0')
                v=bridge.DesktopBridge()
                v.process=types.SimpleNamespace(poll=lambda:None)
                v.ready={'uid':1000};sent=[];calls=[]
                packet={'kind':'result','reason':'desktop-targets-and-drag-passed',
                        'visual':{'mapping_passed':True},
                        'desktop_events':{'finger_downs':6,'finger_ups':6,'active_fingers':0}}
                packets=[[packet]]
                def messages(): return packets.pop(0) if packets else []
                class Frames:
                    downs=releases=count;slots={};dropped=0
                    def feed(self,*args,**kwargs): calls.append((args,kwargs))
                    def report(self): return {'downs_seen':self.downs,'releases_seen':self.releases}
                ticks=iter(i*.1 for i in range(1000))
                idle={'ready':True,'active':False,'pending':0,'owner':None,'maintenance':None}
                with patch.object(v,'messages',side_effect=messages),patch.object(v,'send',side_effect=sent.append), \
                     patch.object(bridge.time,'monotonic',side_effect=lambda:next(ticks)), \
                     patch.object(bridge.select,'select',return_value=([19],[],[])),patch.object(bridge.os,'read',return_value=b'raw-observer-data'):
                    r=v.capture(types.SimpleNamespace(fd=19,client=p),types.SimpleNamespace(torque_status=lambda:idle),1.5,Frames)
                self.assertEqual(r['desktop_input_passed'],count==6)
                self.assertFalse(r['raw_coordinates_fed_to_ui'])
                self.assertTrue(calls)
                self.assertTrue(all(not kwargs for _,kwargs in calls))
                self.assertTrue(all(set(packet)=={'desktop_action','remaining'} for packet in sent))


class SDLReadinessTests(unittest.TestCase):
    def test_refresh_exception_only_succeeds_after_exact_id_appears_and_error_is_cleared(self):
        class RaisingAPI(self.API):
            dirty=False
            def get_num_fingers(self,ident):
                if ident not in self.ids:
                    self.ids.append(ident);self.dirty=True
                    raise RuntimeError('Unknown touch ID, refreshing')
                raise RuntimeError('')
            def get_finger(self,ident,index):
                if self.dirty:raise RuntimeError('Stale SDL error was not cleared')
                return None
        api=RaisingAPI();clears=[]
        def clear():api.dirty=False;clears.append(1)
        r=desktop.ensure_sdl_touch_ready(api,18,clear_error=clear)
        self.assertEqual(r['registered_ids_after'],[18])
        self.assertEqual(r['active_fingers'],0)
        self.assertIn('refreshing',r['unknown_id_query_exception'])
        self.assertFalse(api.dirty)
        self.assertGreaterEqual(len(clears),3)

    def test_query_exception_without_registration_is_never_accepted(self):
        api=self.API(register=False)
        with patch.object(api,'get_num_fingers',side_effect=RuntimeError('Query failed')):
            with self.assertRaisesRegex(RuntimeError,'did not register'):
                desktop.ensure_sdl_touch_ready(api,18)

    class API:
        def __init__(self,ids=(),register=True,fingers=0):
            self.ids=list(ids);self.register=register;self.fingers=fingers;self.queries=[]
        def get_num_devices(self):return len(self.ids)
        def get_device(self,i):return self.ids[i]
        def get_num_fingers(self,ident):
            self.queries.append(ident)
            if ident not in self.ids and self.register:self.ids.append(ident)
            return self.fingers
        def get_finger(self,ident,index):
            return {'id':1} if self.fingers else None

    def test_unknown_id_is_registered_by_query_before_first_physical_touch(self):
        api=self.API();pumps=[]
        r=desktop.ensure_sdl_touch_ready(api,'18',lambda:pumps.append(1))
        self.assertEqual(api.queries,[18])
        self.assertEqual(r['registered_ids_before'],[])
        self.assertEqual(r['registered_ids_after'],[18])
        self.assertTrue(r['refreshed_by_finger_count_query'])
        self.assertFalse(r['synthetic_touch_sent'])
        self.assertEqual(len(pumps),2)

    def test_known_id_needs_no_unknown_id_refresh(self):
        api=self.API(ids=[18])
        r=desktop.ensure_sdl_touch_ready(api,18)
        self.assertEqual(api.queries,[])
        self.assertFalse(r['refreshed_by_finger_count_query'])

    def test_missing_registration_or_held_contact_prevents_ready(self):
        for api in (self.API(register=False),self.API(ids=[18],fingers=1)):
            with self.assertRaises(RuntimeError):desktop.ensure_sdl_touch_ready(api,18)

    def test_known_zero_count_exception_is_avoided_without_swallowing_errors(self):
        class ZeroCountBugAPI(self.API):
            def get_num_fingers(self,ident):raise RuntimeError('')
        api=ZeroCountBugAPI(ids=[18])
        with self.assertRaises(RuntimeError):api.get_num_fingers(18)
        r=desktop.ensure_sdl_touch_ready(api,18)
        self.assertEqual(r['active_fingers'],0)
        self.assertEqual(r['idle_probe'],'registered ID + get_finger(id,0) is None')

    def test_empty_exception_from_idle_probe_is_never_treated_as_zero(self):
        api=self.API(ids=[18])
        with patch.object(api,'get_finger',side_effect=RuntimeError('')):
            with self.assertRaisesRegex(RuntimeError,'get_finger.*empty error message'):
                desktop.ensure_sdl_touch_ready(api,18)
