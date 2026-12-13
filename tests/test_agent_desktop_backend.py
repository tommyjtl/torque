"""Native transport limits and exact window/ref handling without desktop access."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'packages/device/src'),str(ROOT/'packages/session/src'),str(ROOT/'projects/desktop-control')]
from agent_desktop_backend import AgentDesktop,BackendError,parse_envelope,action_report
from desktop_backend import bind_window,bounded_snapshot,DesktopBackend,BackendPrecondition
from desktop_runtime import WindowIdentity,StaleObservation
from desktop_plan import available_tools
from desktop_service import compact
from torque.desktop_contract import proposal


class TransportTests(unittest.TestCase):
    def backend(self,folder,**kwargs):
        backend=AgentDesktop('a'*32,root=ROOT/'projects/desktop-control',binary=sys.executable,**kwargs)
        backend.state=Path(folder)/'private';backend.env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}
        return backend

    def test_json_contract_and_delivery_are_independent_of_exit_success(self):
        data=parse_envelope(json.dumps({'version':'2.6','ok':True,'command':'click',
            'data':{'disposition':{'delivery':'delivered_unverified','retry':'unsafe'}}}),'click')
        self.assertFalse(action_report(data)['application_commit_verified'])
        failure={'version':'2.6','ok':False,'command':'click','error':{'code':'STALE_REF',
            'disposition':{'delivery':'not_delivered','retry':'safe'},'message':'PRIVATE_APP_TEXT'}}
        with self.assertRaises(BackendError) as raised:parse_envelope(json.dumps(failure),'click')
        self.assertTrue(raised.exception.not_delivered);self.assertNotIn('PRIVATE_APP_TEXT',str(raised.exception))
        for raw in ('{}','{"version":"2.6","ok":true,"ok":false}',json.dumps({**failure,'version':'99'})):
            with self.assertRaises(BackendError) as invalid:parse_envelope(raw,'click')
            self.assertEqual(invalid.exception.delivery,'unknown')
        with self.assertRaises(BackendError):action_report({'disposition':{'delivery':{},'retry':'safe'}})

    def test_actual_child_transport_is_bounded_and_reaped(self):
        children=[]
        import subprocess
        def spawn(*args,**kwargs):
            p=subprocess.Popen(*args,**kwargs);children.append(p);return p
        with tempfile.TemporaryDirectory() as folder:
            backend=self.backend(folder,popen=spawn,max_output=2000)
            envelope={'version':'2.6','ok':True,'command':'-c','data':{'fixture':True}}
            code='import json;print('+repr(json.dumps(envelope))+')'
            self.assertEqual(backend._run(['-c',code]),{'fixture':True})
            with self.assertRaises(BackendError) as raised:backend._run(['-c','print("x"*100000)'])
            self.assertEqual(raised.exception.code,'OUTPUT_LIMIT')
            with self.assertRaises(BackendError) as raised:backend._run(['-c','import time;time.sleep(10)'],timeout=.1)
            self.assertEqual(raised.exception.code,'TIMEOUT')
            self.assertTrue(all(p.poll() is not None for p in children));self.assertIsNone(backend.process)

    def test_cancellation_stops_only_the_owned_child_without_retry(self):
        errors=[]
        with tempfile.TemporaryDirectory() as folder:
            backend=self.backend(folder)
            def work():
                try:backend._run(['-c','import time;time.sleep(20)'],mutation=True)
                except BackendError as error:errors.append(error)
            thread=threading.Thread(target=work);thread.start();deadline=time.monotonic()+2
            while backend.process is None and time.monotonic()<deadline:time.sleep(.01)
            self.assertIsNotNone(backend.process);child=backend.process
            backend.cancel();thread.join(4)
            self.assertFalse(thread.is_alive());self.assertIsNotNone(child.poll());self.assertEqual(len(errors),1)
            self.assertEqual(errors[0].delivery,'unknown');self.assertNotEqual(errors[0].retry,'safe')


class Driver:
    def __init__(self):self.clients={42:(10,20,200,100)};self.pids={42:123}
    def geometry(self,xid):return self.clients[xid]
    def frame_geometry(self,xid):
        x,y,w,h=self.clients[xid];return x-5,y-25,w+10,h+30
    def pid(self,xid):return self.pids.get(xid)


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.identity=WindowIdentity(42,123,'77','12345678-boot')
        self.window={'window_id':42,'pid':123,'title':'Fixture'};self.driver=Driver()
        self.row={'id':'w-1.2-org-a11y-4','pid':123,'title':'Fixture','process_instance':'12345678:77',
                  'bounds':{'x':5,'y':-5,'width':210,'height':130},'visible':True}
    def bind(self,rows=None,legacy=None):
        return bind_window(self.window,self.identity,legacy or [self.window],rows or [self.row],self.driver)
    def test_frame_geometry_maps_to_exact_numeric_client_without_decoding_id(self):
        binding=self.bind();self.assertEqual(binding.xid,42);self.assertEqual(binding.backend_id,self.row['id'])
        self.assertEqual(binding.client_bounds,(10,20,200,100))
    def test_title_pid_process_generation_and_geometry_must_all_match(self):
        for change in ({'pid':456},{'process_instance':'12345678:88'},{'title':'Other'},
                       {'bounds':{'x':500,'y':10,'width':210,'height':130}},{'visible':False}):
            with self.subTest(change=change):self.assertIsNone(self.bind([{**self.row,**change}]))
    def test_duplicates_in_either_inventory_are_ambiguous(self):
        self.assertIsNone(self.bind([self.row,{**self.row,'id':'w-other'}]))
        self.driver.clients[43]=self.driver.clients[42];self.driver.pids[43]=123
        self.assertIsNone(self.bind(legacy=[self.window,{**self.window,'window_id':43}]))
    def test_xid_process_claim_must_match_the_selected_process(self):
        self.driver.pids[42]=456;self.assertIsNone(self.bind())
    def test_truncated_legacy_inventory_cannot_establish_unique_binding(self):
        self.assertIsNone(self.bind(legacy=[self.window]+[{'window_id':100+i,'pid':999,'title':'Other'} for i in range(79)]))


def snapshot(complete=True):
    return {'snapshot_id':'sfixture','complete':complete,'tree':{'role':'window','children':[
        {'role':'button','name':'Increment','ref_id':'@sfixture:e1','available_actions':['Click']},
        {'role':'textfield','name':'Field','value':'hello','ref_id':'@sfixture:e2','available_actions':['TypeText']}]}}


class SnapshotTests(unittest.TestCase):
    def test_incomplete_or_budget_clipped_snapshot_never_advertises_actions(self):
        for data,limits in [(snapshot(False),{}),(snapshot(),{'max_nodes':1}),(snapshot(),{'max_bytes':10})]:
            result,refs=bounded_snapshot(data,**limits)
            self.assertFalse(result['complete']);self.assertEqual(refs,{})
            self.assertNotIn('ref_id',json.dumps(result))
    def test_secure_field_content_and_wrong_snapshot_refs_are_withheld(self):
        value=snapshot();value['tree']['children'][1].update(states=['secure'],value='PRIVATE_VALUE',name='PRIVATE_VALUE')
        value['tree']['children'][0]['ref_id']='@sold:e1'
        result,refs=bounded_snapshot(value);self.assertEqual(refs,{})
        self.assertNotIn('PRIVATE_VALUE',json.dumps(result))
    def test_tools_only_accept_refs_and_observation_from_current_capabilities(self):
        data,refs=bounded_snapshot(snapshot());self.assertEqual(set(refs),{'@sfixture:e1','@sfixture:e2'})
        state={'image_base64':'fixture','observation_id':'a'*32,'window':{'wm_class':'Editor'},
               'accessibility':{**data,'available':True,'operations':['element_click','element_type']}}
        catalog={t['function']['name']:t['function'] for t in available_tools(state)}
        self.assertEqual(catalog['element_click']['parameters']['properties']['ref_id']['enum'],['@sfixture:e1'])
        self.assertEqual(catalog['element_type']['parameters']['properties']['observation_id']['enum'],['a'*32])
        state['window']['wm_class']='Xfce4-terminal'
        self.assertNotIn('element_click',{t['function']['name'] for t in available_tools(state)})
        self.assertNotIn('accessibility',compact(state))
    def test_semantic_contract_retains_ascii_and_strict_qualified_ids(self):
        args={'observation_id':'a'*32,'ref_id':'@sfixture:e2','text':'torque'}
        self.assertEqual(proposal('element_type',args)['arguments'],args)
        for change in ({'text':'hello\n'},{'text':'你好'},{'ref_id':'@e2'},{'observation_id':'invented'}):
            with self.assertRaises(ValueError):proposal('element_type',{**args,**change})


class RouterTests(unittest.TestCase):
    setUp=BindingTests.setUp
    def test_missing_backend_is_an_explicit_read_fallback(self):
        class Missing:
            def __init__(self,*args):self.closed=False
            def __enter__(self):raise BackendError('BACKEND_UNAVAILABLE',delivery='not_delivered')
            def close(self):self.closed=True
        with DesktopBackend('a'*32,mode='hybrid',factory=Missing) as backend:
            self.assertEqual(backend.reason,'BACKEND_UNAVAILABLE')
            self.assertFalse(backend.observe(self.window,self.identity,[],self.driver,'b'*32)['available'])
    def test_dispatched_failure_never_falls_back_or_replays(self):
        calls=[]
        class Adapter:
            def windows(_):return [self.row]
            def snapshot(_,window_id):return snapshot()
            def act(_,name,ref,text):
                calls.append(name);raise BackendError('TIMEOUT',delivery='delivery_uncertain')
            def close(_):pass
        backend=DesktopBackend('a'*32,mode='hybrid');backend.adapter=Adapter()
        with patch('desktop_backend.process_identity',return_value=('77','12345678-boot')):
            backend.observe(self.window,self.identity,[self.window],self.driver,'b'*32)
        args={'observation_id':'b'*32,'ref_id':'@sfixture:e1'}
        with self.assertRaises(BackendError):backend.execute('element_click',args,self.window,self.identity,[self.window],self.driver)
        with self.assertRaises(StaleObservation):backend.execute('element_click',args,self.window,self.identity,[self.window],self.driver)
        self.assertEqual(calls,['element_click'])
    def test_stale_error_with_unsafe_retry_stops_instead_of_replanning(self):
        class Adapter:
            def windows(_):return [self.row]
            def snapshot(_,window_id):return snapshot()
            def act(_,name,ref,text):raise BackendError('STALE_REF',delivery='not_delivered',retry='unsafe')
        backend=DesktopBackend('a'*32,mode='hybrid');backend.adapter=Adapter()
        with patch('desktop_backend.process_identity',return_value=('77','12345678-boot')):
            backend.observe(self.window,self.identity,[self.window],self.driver,'b'*32)
        with self.assertRaises(BackendPrecondition):backend.execute('element_click',{'observation_id':'b'*32,'ref_id':'@sfixture:e1'},self.window,self.identity,[self.window],self.driver)


class InstallerTests(unittest.TestCase):
    def fixture(self,root,unsafe=False):
        import tarfile,io,hashlib
        members={'agent-desktop':b'native fixture','agent-desktop-linux-clipboard-owner':b'helper fixture'}
        archive=io.BytesIO()
        with tarfile.open(fileobj=archive,mode='w:gz') as tar:
            for name,data in members.items():
                item=tarfile.TarInfo('../escape' if unsafe and name=='agent-desktop' else name);item.size=len(data)
                tar.addfile(item,io.BytesIO(data))
        content=archive.getvalue();license_text=b'fixture license'
        lock={'version':'1.3.1','source':'archive','bytes':len(content),'sha256':hashlib.sha256(content).hexdigest(),
              'license_source':'license','license_bytes':len(license_text),'license_sha256':hashlib.sha256(license_text).hexdigest(),
              'members':{name:{'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()} for name,data in members.items()}}
        (root/'agent-desktop-lock.json').write_text(json.dumps(lock))
        def fetch(url,path,digest,size):path.write_bytes(content if url=='archive' else license_text)
        return fetch
    def test_preparation_is_private_idempotent_and_never_overwrites_changed_release(self):
        import prepare
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch.object(prepare,'fetch',side_effect=self.fixture(root)) as fetch:
                first=prepare.prepare_agent_desktop(root);count=fetch.call_count
                self.assertFalse(first['reused']);self.assertTrue(prepare.prepare_agent_desktop(root)['reused'])
                self.assertEqual(fetch.call_count,count)
                binary=root/'vendor/agent-desktop/1.3.1/agent-desktop';binary.write_bytes(b'changed fixture')
                with self.assertRaisesRegex(RuntimeError,'no files replaced'):prepare.prepare_agent_desktop(root)
                self.assertEqual(binary.read_bytes(),b'changed fixture')
    def test_unsafe_archive_paths_are_never_extracted(self):
        import prepare
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch.object(prepare,'fetch',side_effect=self.fixture(root,unsafe=True)):
                with self.assertRaisesRegex(RuntimeError,'archive members'):prepare.prepare_agent_desktop(root)
            self.assertFalse((root/'vendor/agent-desktop/escape').exists())


class RecipeTests(unittest.TestCase):
    def test_reviewed_python_recipe_cannot_follow_changed_latest_or_modified_code(self):
        import launch_recipes as recipes
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            project=Path(folder)/'desktop-control';project.mkdir()
            base=Path(folder)/'retro-mac-uno';release=base/'releases/0.1.11';release.mkdir(parents=True)
            hashes={}
            for name in ('serve.py','choose.py','infinite_proxy.py'):
                (release/name).write_text('fixture '+name);(release/name).chmod(0o644);hashes[name]=hashlib.sha256((release/name).read_bytes()).hexdigest()
            manifest=release/'manifest.json';manifest.write_text(json.dumps({'files_sha256':hashes}));manifest.chmod(0o644);(base/'latest').symlink_to(release)
            with patch.object(recipes,'MAC_MANIFEST',hashlib.sha256(manifest.read_bytes()).hexdigest()),patch.object(recipes,'MAC_CODE',{key:hashes[key] for key in ('serve.py','choose.py')}):
                recipe=recipes.mac_recipe(project);self.assertEqual(recipe['argv'],['/usr/bin/python3',str(release/'serve.py'),'--launch'])
                self.assertEqual(recipe['cwd'],str(release))
                (release/'choose.py').write_text('modified')
                with self.assertRaisesRegex(RuntimeError,'changed'):recipes.mac_recipe(project)
                (base/'latest').unlink();(base/'latest').symlink_to(Path(folder)/'other')
                with self.assertRaises(RuntimeError):recipes.mac_recipe(project)
    def test_only_the_known_shortcut_command_maps_to_a_recipe(self):
        from launch_recipes import mac_shortcut
        project=Path('/fixture/desktop-control');command='/bin/bash /fixture/retro-mac-uno/latest/launch.sh'
        self.assertTrue(mac_shortcut(project,command))
        for other in (command+'; other','/bin/bash -c '+command,'env '+command):self.assertFalse(mac_shortcut(project,other))
    def test_launch_descendants_require_the_original_process_generation(self):
        from launch_recipes import descendants
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for pid,parent in ((10,1),(11,10),(12,11),(13,1)):
                (root/str(pid)).mkdir();(root/str(pid)/'stat').write_text(f'{pid} (fixture) S {parent}')
            owner={'pid':10,'start_tick':'77','boot_id':'boot'}
            self.assertEqual(descendants(owner,root,lambda _:('77','boot')),{10,11,12})
            self.assertEqual(descendants(owner,root,lambda _:('88','boot')),set())
    def test_semantic_window_transition_is_observation_not_action_replay(self):
        from desktop_tools import DesktopTools,WindowGone
        tools=DesktopTools('a'*32,1,'Fixture transition');tools.window={'window_id':42}
        with patch.object(tools,'observe',side_effect=WindowGone()),patch.object(tools,'windows',return_value=[{'window_id':43}]),patch.object(tools,'release_selection') as release:
            result=tools.semantic_observation({'disposition':{'delivery':'delivered_unverified','retry':'unsafe'}})
            self.assertTrue(result['source_window_absent']);self.assertTrue(result['requires_new_observation'])
            self.assertEqual(result['disposition']['retry'],'unsafe');release.assert_called_once()
    def test_late_read_of_closed_window_returns_new_window_metadata_only(self):
        from desktop_tools import DesktopTools,WindowGone
        tools=DesktopTools('a'*32,1,'Read after chooser handoff');tools.window=None
        with patch.object(tools,'check'),patch.object(tools,'_window',side_effect=WindowGone()),patch.object(tools,'authorize') as authorize,patch.object(tools,'release_selection'),patch.object(tools,'windows',return_value=[{'window_id':43}]):
            result=tools._call('window_observe',{'window_id':42})
            self.assertTrue(result['source_window_absent']);self.assertNotIn('image_base64',result)
            authorize.assert_called_once_with('window_observe',{'window_id':42},'metadata')
    def test_owned_recipe_handoff_never_accepts_foreign_focus_or_human_input(self):
        from desktop_tools import DesktopTools
        tools=DesktopTools('a'*32,1,'Owned recipe transition');tools.window_apps={42:'recipe'};tools.app_processes={'recipe':{'pid':123}}
        driver=SimpleNamespace(active=lambda:43,pid=lambda _:124,pointer=lambda:(0,0,0),expected_pointer=(0,0),buttons=lambda:0,pressed_keys=lambda:set())
        tools.driver=driver
        with patch('desktop_tools.descendants',return_value={123,124}),patch.object(tools,'windows',return_value=[{'window_id':43}]),patch.object(tools,'release_selection') as release:
            self.assertTrue(tools.owned_focus_transition(42)['owned_app_focus_transition']);release.assert_called_once()
            release.reset_mock();driver.pid=lambda _:999
            self.assertIsNone(tools.owned_focus_transition(42));release.assert_not_called()
            driver.pid=lambda _:124;driver.pointer=lambda:(30,0,0)
            self.assertIsNone(tools.owned_focus_transition(42));release.assert_not_called()


if __name__=='__main__':unittest.main()
