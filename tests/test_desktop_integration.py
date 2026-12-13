"""Shared contract, real Torque approvals and standalone orchestration boundaries."""
import asyncio
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
if not (ROOT/'packages/session/src').is_dir():ROOT=Path(__file__).resolve().parents[4]
sys.path[:0]=[str(ROOT/'packages/device/src'),str(ROOT/'packages/session/src'),str(ROOT/'projects/desktop-control'),str(ROOT/'projects/desktop-control/native-voice')]
from torque.desktop_contract import command,proposal,tools,digest,SCHEMAS,validate_value
from torque.desktop_authority import DesktopBroker
from torque import policy
from conversation_context import ConversationContext
from approval_state import ApprovalState
from desktop_service import DesktopService,spoken_failure,PlanningCancelled,PlanningTimeout
from session_journal import SessionJournal
from desktop_plan import parse,InvalidDecision,choose,available_tools
from desktop_tools import launcher_arguments,DesktopTools,reap_drawing
from paint_documents import PaintDocuments,DesktopPreconditionError
from desktop_runtime import InputCancelled,StaleObservation
import overlay_state
from window_capture import png
from scene import decode,Pixels


class Host:
    def __init__(self,permissions='auto'):
        self.default_permissions=permissions;self.maintenance=None;self.cancelling=False;self.turn_active=False;self.probe_task=None
        self.pending={};self.events=[];self.epoch='fixture-epoch'
    def publish(self,event):self.events.append(event)


class ContractTests(unittest.TestCase):
    def test_planner_metrics_keep_only_counts_and_durations(self):
        response={'choices':[{'finish_reason':'tool_calls','message':{'tool_calls':[{'function':{'name':'window_observe','arguments':'{"window_id":2}'}}]}}],
            'usage':{'prompt_tokens':100,'completion_tokens':20,'total_tokens':120,'completion_tokens_details':{'reasoning_tokens':4}}}
        class Reply:
            status=200
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def read(self,_limit):return json.dumps(response).encode()
        class Opener:
            def open(self,_request,timeout):return Reply()
        metrics={};decision=choose({'latest_ask':{'text':'Synthetic fixture'}},{},[],'synthetic-test-token',opener=Opener(),metrics=metrics)
        self.assertEqual(decision['tool'],'window_observe');self.assertEqual(metrics['prompt_tokens'],100);self.assertEqual(metrics['reasoning_tokens'],4)
        self.assertEqual(metrics['http_status'],200)
        for field in ('http_ms','build_ms','validate_ms','context_bytes','request_bytes'):self.assertGreaterEqual(metrics[field],0)
        self.assertNotIn('synthetic-test-token',json.dumps(metrics));self.assertNotIn('Synthetic fixture',json.dumps(metrics))
        response['choices'][0]['message']['tool_calls'][0]['function']={'name':'click','arguments':'{"point":[0.5,0.5]}'}
        with self.assertRaises(InvalidDecision) as raised:choose({'recent_history':[]},{},[],'synthetic-test-token',opener=Opener())
        self.assertEqual(raised.exception.code,'tool_unavailable')
    def test_available_tools_match_observation_and_application_capabilities(self):
        def names(state):return {tool['function']['name'] for tool in available_tools(state)}
        initial=names({'windows':[{'window_id':2}],'active_window_id':2})
        self.assertIn('window_observe',initial);self.assertNotIn('paint_select',initial);self.assertNotIn('click',initial)
        observed={'image_base64':'synthetic-marker','observation_id':'frame','window':{'wm_class':'rgbpaint'}}
        self.assertIn('click',names(observed));self.assertNotIn('paint_save',names(observed));self.assertNotIn('terminal_command',names(observed))
        self.assertIn('paint_save',names({**observed,'paint_tools_available':True}))
        terminal=names({**observed,'window':{'wm_class':'Xfce4-terminal'}})
        self.assertIn('terminal_command',terminal);self.assertNotIn('press_keys',terminal);self.assertNotIn('type_text',terminal)
    def test_unverified_canvas_region_is_not_advertised_and_shared_schema_is_unchanged(self):
        state={'image_base64':'marker','observation_id':'frame','window':{'wm_class':'Editor'}}
        tool=next(t for t in available_tools(state) if t['function']['name']=='draw_path')
        self.assertEqual(tool['function']['parameters']['properties']['region']['enum'],['capture'])
        self.assertEqual(SCHEMAS['draw_path']['properties']['region']['enum'],['capture','page'])
    def test_provider_cannot_set_permissions_identity_or_extra_fields(self):
        for name,args in (('click',{'point':[.5,.5],'permissions':'full'}),('apps_list',{'query':'','scope':'all','task_id':'x'})):
            with self.assertRaises(ValueError):proposal(name,args)
        for point in ([True,.5],[float('nan'),.5],[-1,.5]):
            with self.assertRaises(ValueError):proposal('click',{'point':point})
        with self.assertRaises(ValueError):command('a'*32,True,'windows_list',{},'b'*32)
    def test_typing_and_global_chords_cannot_bypass_shell_policy(self):
        for args in ({'keys':['Alt_L','F2']},{'keys':['Super_L','r']},{'keys':['Control_L','j']}):
            with self.assertRaises(ValueError):proposal('press_keys',args)
        with self.assertRaises(ValueError):proposal('type_text',{'text':'echo hello\n'})
        self.assertEqual(proposal('press_keys',{'keys':['Control_L','s']})['tool'],'press_keys')
    def test_terminal_command_is_bounded_ascii_without_embedded_enter(self):
        self.assertEqual(proposal('terminal_command',{'command':'cd ~'})['arguments']['command'],'cd ~')
        for command_text in ('','pwd\nwhoami','pwd\r','A'*161,'目录'):
            with self.assertRaises(ValueError):proposal('terminal_command',{'command':command_text})
    def test_key_names_and_duplicates_are_rejected_by_the_model_visible_schema(self):
        for keys in (['Ctrl','s'],['CTRL','S'],['ctrl+s'],['Enter'],['Alt_L','F2'],['Control_L','Control_L']):
            with self.subTest(keys=keys):
                with self.assertRaises(ValueError):validate_value({'keys':keys},SCHEMAS['press_keys'])
                with self.assertRaises(ValueError):proposal('press_keys',{'keys':keys})
        for key in SCHEMAS['press_keys']['properties']['keys']['items']['enum']:
            self.assertEqual(proposal('press_keys',{'keys':[key]})['arguments']['keys'],[key])
    def test_published_decision_and_command_schemas_match_runtime_key_contract(self):
        for filename in ('decision.schema.json','command.schema.json'):
            value=json.loads((ROOT/'projects/desktop-control/schemas'/filename).read_text())
            choices={item['properties']['tool']['const']:item['properties']['arguments'] for item in value['oneOf']}
            self.assertEqual(choices,SCHEMAS)
    def test_invalid_proposal_diagnostics_keep_tool_and_code_without_argument_contents(self):
        value={'choices':[{'finish_reason':'tool_calls','message':{'tool_calls':[{'function':{'name':'press_keys','arguments':json.dumps({'keys':['private-fixture-argument']})}}]}}]}
        with self.assertRaises(InvalidDecision) as raised:parse(value)
        error=raised.exception
        self.assertEqual((error.tool,error.code),('press_keys','argument_schema'))
        self.assertFalse(error.feedback()['dispatched'])
        self.assertNotIn('private-fixture-argument',str(error)+json.dumps(error.feedback()))
    def test_bounded_failure_report_preserves_drawing_save_and_uncertain_effect_facts(self):
        trace=[{'tool':name,'result':{'saved_document':None}} for name in SCHEMAS]
        trace.append({'tool':'paint_save','result':{'saved_document':{'file_verified':True}}})
        content=spoken_failure({'trace':trace,'cleanup_completed':True},{'uncertain_operation':{'outcome':'unknown'}},
            {'tool':'press_keys','stage':'planning','error_type':'InvalidDecision','validation_code':'argument_schema'})
        self.assertLessEqual(len(content.encode()),470)
        facts=json.loads(content)['runtime_records']
        self.assertEqual(facts['draw_paths_dispatched'],1);self.assertTrue(facts['saved_file_verified']);self.assertTrue(facts['uncertain_effect'])
    def test_planner_requires_one_typed_call_and_rejects_duplicate_json_keys(self):
        value={'choices':[{'finish_reason':'tool_calls','message':{'tool_calls':[{'function':{'name':'click','arguments':'{"point":[0.2,0.3]}'}}]}}]}
        self.assertEqual(parse(value)['arguments']['point'],[.2,.3])
        value['choices'][0]['message']['tool_calls'][0]['function']['arguments']='{"point":[0,0],"point":[1,1]}'
        with self.assertRaises(RuntimeError):parse(value)
    def test_approval_modes_keep_existing_shell_checks(self):
        self.assertTrue(policy.needs_approval('desktop_control','auto'));self.assertFalse(policy.needs_approval('desktop_project','auto'))
        self.assertTrue(policy.needs_approval('desktop_project','ask'));self.assertTrue(policy.needs_approval('shell','auto'))
        with self.assertRaises(ValueError):policy.validate('desktop_project',{'app_id':'desktop:terminal','purpose':'fixture','seconds':180})
    def test_only_nonexecuting_summary_prose_is_bounded_not_action_arguments(self):
        def response(name,args):return {'choices':[{'finish_reason':'tool_calls','message':{'tool_calls':[{'function':{'name':name,'arguments':json.dumps(args)}}]}}]}
        result=parse(response('finish',{'summary':'Saved.\n'+'A'*300}))
        self.assertLessEqual(len(result['arguments']['summary']),240);self.assertNotIn('\n',result['arguments']['summary'])
        with self.assertRaises(RuntimeError):parse(response('type_text',{'text':'A'*161}))
    def test_registered_launchers_never_use_shell_or_arduino_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'app.desktop'
            path.write_text('[Desktop Entry]\nName=Editor\nExec=editor %F\n')
            self.assertEqual(launcher_arguments(path),['editor'])
            for text in ('sh -c echo','sudo editor','arduino-app-cli app start','xfce4-terminal -e bash'):
                path.write_text('[Desktop Entry]\nName=Fixture\nExec='+text+'\n')
                with self.assertRaises(RuntimeError):launcher_arguments(path)
    def test_backing_image_encoder_preserves_pixels(self):
        try:import gi
        except ImportError:self.skipTest('Native GdkPixbuf decoder is validated on the UNO Q')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'test.png';path.write_bytes(png(2,1,bytes([255,0,0,0,0,255])))
            self.assertEqual(decode(path).rgb,bytes([255,0,0,0,0,255]))
    def test_approval_card_names_task_and_has_nonoverlapping_touch_controls(self):
        pending={'app_name':'Editor','arguments':{'app_id':'desktop:private-id','purpose':'Write a new note'}}
        view=overlay_state.view({'phase':'ready','desktop_approval':pending},True,10)
        self.assertIn('Editor',view['approval_text']);self.assertNotIn('private-id',view['approval_text'])
        for width in (320,640):
            plan=overlay_state.geometry(view,width,480,lambda text,w,size:40)
            allow,deny=plan['allow'],plan['deny'];self.assertEqual(allow[3],44)
            self.assertLessEqual(allow[0]+allow[2],deny[0]);self.assertLessEqual(deny[0]+deny[2],plan['width']-48)
    def test_terminal_approval_card_shows_the_exact_command(self):
        pending={'tool':'shell','app_name':'Terminal','arguments':{'command':'cd ~'}}
        view=overlay_state.view({'phase':'ready','desktop_approval':pending},True,10)
        self.assertIn('cd ~',view['approval_text']);self.assertIn('Run this command',view['approval_text'])


class RecoveryCheckpointTests(unittest.TestCase):
    def runtime(self,folder):
        task='a'*32;runtime=DesktopTools(task,1,'Owned paint fixture')
        runtime.owner={'task_id':task,'pid':123,'input_png':str(folder/'drawing.png'),'start_tick':'1','boot_id':'fixture'}
        runtime.window={'pid':123};runtime.last_observation=SimpleNamespace(page=(1,1,2,2),page_clipped=False,image_path='synthetic-frame')
        runtime.managed_paint=lambda _window=None:bool(runtime.owner and runtime.window and runtime.owner['pid']==runtime.window['pid'])
        return runtime
    def test_checkpoint_contains_only_owned_canvas_and_preserves_unsaved_source_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary);source=folder/'drawing.png';source.write_bytes(b'unchanged starter')
            runtime=self.runtime(folder);raw=bytes(range(48));frame=Pixels(4,4,raw)
            expected=raw[15:21]+raw[27:33]
            with patch('desktop_tools.decode_frame',return_value=frame):result=runtime.checkpoint()
            self.assertTrue(result['current_observation_checkpointed'])
            self.assertEqual((folder/'recovery.png').read_bytes(),png(2,2,expected))
            self.assertEqual(source.read_bytes(),b'unchanged starter')
            record=json.loads((folder/'recovery.json').read_text());self.assertFalse(record['user_save_verified'])
            self.assertEqual((folder/'recovery.png').stat().st_mode & 0o777,0o600)
    def test_foreign_window_and_clipped_canvas_do_not_overwrite_checkpoint(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary);runtime=self.runtime(folder);runtime.window['pid']=456
            self.assertIsNone(runtime.checkpoint());self.assertFalse((folder/'recovery.png').exists())
            runtime.window['pid']=123;runtime.last_observation.page_clipped=True
            self.assertFalse(runtime.checkpoint()['current_observation_checkpointed']);self.assertFalse((folder/'recovery.png').exists())
    def test_checkpoint_write_failure_keeps_previous_recovery_without_claiming_latest_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            runtime=self.runtime(Path(temporary));runtime.recovery={'sha256':'previous'}
            with patch('desktop_tools.decode_frame',return_value=Pixels(4,4,bytes(48))),patch('desktop_tools.private_write',side_effect=OSError('fixture')):
                result=runtime.checkpoint()
            self.assertTrue(result['available']);self.assertFalse(result['current_observation_checkpointed'])
    def test_child_exit_record_contains_status_without_document_contents(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary);process=SimpleNamespace(pid=123,wait=lambda:-15)
            reap_drawing(process,folder);record=json.loads((folder/'exit.json').read_text())
            self.assertEqual(record['signal'],15);self.assertEqual(record['return_code'],-15)
            self.assertEqual(set(record),{'pid','return_code','signal','exited_at'})
    def test_runtime_cleanup_records_running_app_without_closing_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary);runtime=self.runtime(folder)
            with patch('desktop_tools.process_identity',return_value=('1','fixture')),patch('desktop_tools.subprocess.run') as run:
                runtime.close()
            self.assertTrue(json.loads((folder/'detached.json').read_text())['app_running']);run.assert_not_called()

class PaintDocumentTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.root=Path(self.temporary.name).resolve();self.document_id='a'*32
        self.folder=self.root/'runtime/desktop-documents'/self.document_id;self.folder.mkdir(parents=True,mode=0o700)
        self.path=self.folder/'drawing.png';self.path.write_bytes(png(2,2,bytes([255])*12));self.path.chmod(0o600)
        self.record={'task_id':self.document_id,'pid':123,'start_tick':'tick','boot_id':'boot','input_png':str(self.path)}
        self.manifest=self.folder/'owner.json';self.manifest.write_text(json.dumps(self.record));self.manifest.chmod(0o600)
        self.binary=self.root/'vendor/rgbpaint/root/usr/bin/rgbpaint'
        self.catalog=PaintDocuments(self.root,identity_reader=lambda _:('tick','boot'),executable_reader=lambda _:self.binary)
        self.window={'window_id':2,'pid':123,'wm_class':'rgbpaint','title':'rgbPaint 0.8.7 (Modified) '+str(self.path)}
    def tearDown(self):self.temporary.cleanup()
    def test_document_is_recognized_across_tasks_but_new_task_uses_window_scope(self):
        tools=DesktopTools('b'*32,1,'Draw in the existing document',documents=self.catalog)
        tools.attach_document(self.window);tools.window=self.window
        self.assertEqual(tools.owner['task_id'],self.document_id);self.assertTrue(tools.managed_paint())
        self.assertEqual(tools._scope(self.window),'window:2');self.assertIsNone(tools.authority)
        tools.created_document_id=self.document_id;self.assertEqual(tools._scope(self.window),'project:rgbpaint')
    def test_pid_reuse_boot_change_and_wrong_executable_cannot_adopt(self):
        for identity in (('reused','boot'),('tick','other-boot')):
            self.catalog.identity_reader=lambda _pid,value=identity:value
            self.assertIsNone(self.catalog.resolve(self.window))
        self.catalog.identity_reader=lambda _:('tick','boot');self.catalog.executable_reader=lambda _:self.root/'other-app'
        self.assertIsNone(self.catalog.resolve(self.window))
    def test_open_or_save_as_to_another_file_disables_managed_tools(self):
        tools=DesktopTools('b'*32,1,'Continue drawing',documents=self.catalog)
        tools.attach_document(self.window);tools.window=self.window
        changed={**self.window,'title':'rgbPaint 0.8.7 '+str(self.root/'another.png')}
        tools._window=lambda _:changed
        with self.assertRaises(DesktopPreconditionError):tools.require_paint_document()
        tools.attach_document(changed);self.assertIsNone(tools.owner)
        self.assertEqual(tools._scope(changed),'window:2')
    def test_unsafe_manifest_and_symlink_document_are_not_adopted(self):
        self.manifest.chmod(0o666);self.assertIsNone(self.catalog.resolve(self.window));self.manifest.chmod(0o600)
        self.path.unlink();self.path.symlink_to(self.root/'outside.png')
        self.assertIsNone(self.catalog.resolve(self.window))
    def test_board_group_umask_is_supported_but_document_and_public_write_are_rejected(self):
        parents=(self.root/'runtime',self.folder.parent)
        for path in parents:path.chmod(0o775)
        self.assertIsNotNone(self.catalog.resolve(self.window))
        self.folder.chmod(0o775);self.assertIsNone(self.catalog.resolve(self.window));self.folder.chmod(0o700)
        self.folder.parent.chmod(0o777);self.assertIsNone(self.catalog.resolve(self.window))
    def test_manifest_cannot_redirect_paint_save_outside_private_document_folder(self):
        self.record['input_png']=str(self.root/'other.png');self.manifest.write_text(json.dumps(self.record))
        self.assertIsNone(self.catalog.resolve(self.window))
    def test_paint_precondition_failure_happens_before_authorization(self):
        tools=DesktopTools('b'*32,1,'Continue drawing',documents=self.catalog)
        tools.window={**self.window,'title':'rgbPaint 0.8.7 another.png'};tools._window=lambda _:tools.window
        tools.desktop=SimpleNamespace(_human_guard=lambda:None);tools.last_observation=SimpleNamespace(id='frame')
        with patch.object(tools,'authorize') as authorize:
            with self.assertRaises(DesktopPreconditionError):tools.call('paint_select',{})
            authorize.assert_not_called();self.assertIsNone(tools.last_operation)
    def test_document_changed_during_approval_is_rejected_before_input(self):
        tools=DesktopTools('b'*32,1,'Continue drawing',documents=self.catalog);tools.window=self.window
        tools.attach_document(self.window);current=[self.window];actions=[]
        tools._window=lambda _:current[0]
        tools.desktop=SimpleNamespace(_human_guard=lambda:None,execute=lambda *args:actions.append(args));tools.last_observation=SimpleNamespace(id='frame')
        def approve(*_args,**_kwargs):current[0]={**self.window,'title':'rgbPaint 0.8.7 another.png'}
        tools.authorize=approve
        with self.assertRaises(DesktopPreconditionError):tools.call('paint_select',{})
        self.assertEqual(actions,[])


class TerminalInputTests(unittest.TestCase):
    def test_post_action_observation_is_ready_and_consumed_flag_refers_to_old_input(self):
        runtime=DesktopTools('a'*32,1,'Click fixture');window={'window_id':2,'pid':123,'wm_class':'TextEditor'}
        runtime.window=window;runtime._window=lambda _:window;runtime.last_observation=SimpleNamespace(id='old')
        runtime.desktop=SimpleNamespace(_human_guard=lambda:None,execute=lambda *_:{'clicked':True,'observation_consumed':True,'requires_new_observation':True})
        runtime.authorize=lambda *_args,**_kwargs:None
        runtime.observe=lambda:{'observation_id':'fresh','requires_new_observation':False}
        with patch('desktop_tools.time.sleep'):result=runtime._call('click',{'point':[.5,.5]})
        self.assertEqual(result['observation_id'],'fresh');self.assertFalse(result['requires_new_observation'])
        self.assertTrue(result['input_observation_consumed']);self.assertNotIn('observation_consumed',result)
    def test_raw_typing_and_chords_cannot_enter_terminal_without_shell_action(self):
        runtime=DesktopTools('a'*32,1,'Terminal fixture')
        runtime.desktop=SimpleNamespace(_human_guard=lambda:None);runtime.last_observation=SimpleNamespace(id='frame')
        runtime.window={'window_id':2,'pid':123,'wm_class':'Xfce4-terminal'}
        for name,args in (('type_text',{'text':'cd ~'}),('press_keys',{'keys':['Return']}),('click',{'point':[.5,.5]})):
            with self.assertRaisesRegex(RuntimeError,'terminal_command'):runtime._call(name,args)
    def test_terminal_command_requires_terminal_before_authorization_or_dispatch(self):
        runtime=DesktopTools('a'*32,1,'Editor fixture')
        runtime.desktop=SimpleNamespace(_human_guard=lambda:None);runtime.last_observation=SimpleNamespace(id='frame')
        runtime.window={'window_id':2,'pid':123,'wm_class':'TextEditor'}
        with patch.object(runtime,'authorize') as authorize:
            with self.assertRaisesRegex(RuntimeError,'requires an observed terminal'):runtime._call('terminal_command',{'command':'cd ~'})
            authorize.assert_not_called()


class AuthorityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.host=Host();self.now=[10.];self.broker=DesktopBroker(self.host,lambda:self.now[0]);self.task='a'*32
        self.lease=await self.broker.request('client',{'action':'begin','task_id':self.task,'task_revision':1,'purpose':'Draw a fixture','app_id':'project:rgbpaint'})
    async def call(self,action,**fields):return await self.broker.request('client',{'action':action,'task_id':self.task,'token':self.lease['token'],**fields})
    async def test_routine_project_is_authorized_once_per_operation_and_bound_to_digest(self):
        cmd=command(self.task,1,'app_open',{'app_id':'project:rgbpaint'},'b'*32)
        answer=await self.call('authorize',command=cmd)
        self.assertEqual(answer['command_digest'],digest(cmd));self.assertFalse(self.host.pending)
        with self.assertRaises(RuntimeError):await self.call('authorize',command=cmd)
    async def test_broader_input_waits_for_human_approval_then_denial_is_effective(self):
        cmd=command(self.task,1,'click',{'point':[.5,.5]},'b'*32)
        future=asyncio.create_task(self.call('authorize',command=cmd));await asyncio.sleep(0)
        self.assertFalse(future.done());pending=next(iter(self.host.pending.values()))
        self.assertEqual(pending['public']['session_id'],self.task);pending['future'].set_result(False)
        with self.assertRaises(RuntimeError):await future
        self.assertNotIn(cmd['operation_id'],self.broker.leases[self.task]['operations'])
    async def test_approval_is_for_one_task_scope_and_cancelled_request_cannot_run(self):
        future=asyncio.create_task(self.call('authorize',command=command(self.task,1,'click',{'point':[.5,.5]},'b'*32)))
        await asyncio.sleep(0);self.broker.cancel(self.task)
        with self.assertRaises(RuntimeError):await future
        with self.assertRaises(RuntimeError):await self.call('authorize',command=command(self.task,1,'paint_select',{},'c'*32))
    async def test_scope_revision_owner_and_expiry_are_checked(self):
        for cmd in (command(self.task,2,'paint_select',{},'b'*32),command(self.task,1,'app_open',{'app_id':'desktop:other'},'b'*32)):
            with self.assertRaises(RuntimeError):await self.call('authorize',command=cmd)
        with self.assertRaises(RuntimeError):await self.broker.request('other',{'action':'authorize','task_id':self.task,'token':self.lease['token'],'command':command(self.task,1,'paint_select',{},'b'*32)})
        self.now[0]=200.
        with self.assertRaises(RuntimeError):await self.call('authorize',command=command(self.task,1,'paint_select',{},'b'*32))
    async def test_disconnect_revokes_busy_lease_and_credential_token_is_not_in_status(self):
        self.assertTrue(self.broker.active());self.assertNotIn(self.lease['token'],json.dumps(self.broker.status()))
        self.broker.disconnect('client');self.assertFalse(self.broker.active())
    async def test_other_torque_work_blocks_desktop_admission(self):
        self.broker.disconnect('client');self.host.turn_active=True
        with self.assertRaises(RuntimeError):await self.broker.request('new',{'action':'begin','task_id':'c'*32,'task_revision':1,'purpose':'fixture','app_id':'metadata'})
    async def test_human_approval_is_distinguished_from_existing_scope_grant(self):
        work=asyncio.create_task(self.call('authorize',command=command(self.task,1,'click',{'point':[.5,.5]},'b'*32)))
        await asyncio.sleep(0);next(iter(self.host.pending.values()))['future'].set_result(True)
        self.assertTrue((await work)['fresh_approval'])
        answer=await self.call('authorize',command=command(self.task,1,'click',{'point':[.6,.6]},'c'*32))
        self.assertFalse(answer['fresh_approval'])
    async def test_terminal_commands_use_exact_shell_approval_even_after_task_grant(self):
        self.broker.leases[self.task]['broad']=True
        for index,text in enumerate(('cd ~','pwd')):
            cmd=command(self.task,1,'terminal_command',{'command':text},str(index+1)*32)
            work=asyncio.create_task(self.call('authorize',command=cmd));await asyncio.sleep(0)
            self.assertFalse(work.done());pending=next(iter(self.host.pending.values()))
            self.assertEqual(pending['public']['tool'],'shell');self.assertEqual(pending['public']['arguments'],{'command':text})
            pending['future'].set_result(index==0)
            if index==0:self.assertTrue((await work)['fresh_approval'])
            else:
                with self.assertRaisesRegex(RuntimeError,'not approved'):await work
                self.assertNotIn(cmd['operation_id'],self.broker.leases[self.task]['operations'])
    async def test_full_terminal_permission_has_no_prompt_but_remains_single_use(self):
        self.broker.leases[self.task]['permissions']='full'
        cmd=command(self.task,1,'terminal_command',{'command':'cd ~'},'f'*32)
        result=await self.call('authorize',command=cmd)
        self.assertTrue(result['authorized']);self.assertFalse(result['fresh_approval']);self.assertFalse(self.host.pending)
        with self.assertRaises(RuntimeError):await self.call('authorize',command=cmd)
    async def test_ask_terminal_permission_denial_prevents_authorization(self):
        self.broker.leases[self.task]['permissions']='ask'
        work=asyncio.create_task(self.call('authorize',command=command(self.task,1,'terminal_command',{'command':'pwd'},'f'*32)))
        await asyncio.sleep(0);next(iter(self.host.pending.values()))['future'].set_result(False)
        with self.assertRaises(RuntimeError):await work
        self.assertFalse(self.broker.leases[self.task]['operations'])


class ApprovalRefreshTests(unittest.TestCase):
    def runtime(self,fresh,changed=False):
        runtime=DesktopTools('a'*32,1,'Click the owned fixture');runtime.scope='window:1'
        driver=SimpleNamespace(expected_pointer=(0,0),position=(0,0))
        driver.pointer=lambda:(*driver.position,0);driver.buttons=lambda:0;driver.pressed_keys=lambda:set();runtime.driver=driver
        old=SimpleNamespace(page=None,image_digest='old',window_geometry=(0,0,100,100))
        desktop=SimpleNamespace(current=old)
        def guard():
            if driver.expected_pointer!=driver.position:raise InputCancelled('Human input')
        def observe(**_):
            guard();desktop.current=SimpleNamespace(page=None,image_digest='new' if changed else 'old',window_geometry=(0,0,100,100));return desktop.current
        desktop._human_guard=guard;desktop.observe=observe;runtime.desktop=desktop
        class Authority:
            def authorize(self,cmd):driver.position=(20,20);return {'fresh_approval':fresh}
        runtime.authority=Authority();return runtime
    def test_approval_pointer_move_requires_identical_fresh_app_image(self):
        runtime=self.runtime(True);runtime.authorize('click',{'point':[.5,.5]})
        self.assertEqual(runtime.driver.expected_pointer,(20,20));self.assertIs(runtime.last_observation,runtime.desktop.current)
        with self.assertRaises(StaleObservation):self.runtime(True,True).authorize('click',{'point':[.5,.5]})
        changed_request=self.runtime(True);changed_request.dispatch_guard=lambda:False
        with self.assertRaises(StaleObservation):changed_request.authorize('click',{'point':[.5,.5]})
    def test_ordinary_human_pointer_movement_still_cancels_input(self):
        with self.assertRaises(InputCancelled):self.runtime(False).authorize('click',{'point':[.5,.5]})


class Exit:
    def __init__(self):self.requests=[]
    def request_goodbye(self,target,now):self.requests.append(target)

class Runtime:
    instances=[]
    def __init__(self,*args,**options):self.calls=[];self.closed=False;self.cancelled=False;Runtime.instances.append(self)
    def __enter__(self):return self
    def call(self,name,args):
        self.calls.append(name)
        if name=='apps_list':return {'apps':[{'id':'project:rgbpaint','name':'rgbPaint'}],'total_matches':1,'complete':True,'scope':'installed'}
        return {'launch_dispatched':True,'window_verified':True}
    def close(self):self.closed=True
    def cancel(self):self.cancelled=True


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        now=[10.];self.now=now;self.context=ConversationContext(lambda:now[0]);self.context.observe({'type':'session.input_transcript.delta','delta':'Open rgbPaint.','start_ms':1000,'end_ms':2000});now[0]=11.
        self.exit=Exit();self.events=[];Runtime.instances=[]
        self.decisions=[]
        async def planner(*_):return self.decisions.pop(0)
        self.service=DesktopService(self.context,self.exit,ApprovalState(),tools_factory=Runtime,planner=planner)
        async def send(raw):self.events.append(json.loads(raw))
        self.service.send=send
    async def asyncTearDown(self):await self.service.close()
    async def test_connected_chain_uses_context_typed_calls_results_and_cleanup(self):
        self.decisions=[proposal('apps_list',{'query':'paint','scope':'installed'}),proposal('app_open',{'app_id':'project:rgbpaint'}),proposal('finish',{'summary':'The paint window is open.'})]
        await self.service.handle('delegation')
        self.assertEqual(Runtime.instances[0].calls,['apps_list','app_open']);self.assertTrue(Runtime.instances[0].closed)
        self.assertIn('"window_verified":true',self.events[-1]['content']);self.assertFalse(self.service.snapshot()['active'])
        await self.service.handle('duplicate');self.assertEqual(len(Runtime.instances),1)
    async def test_initial_window_context_is_supplied_without_a_model_lookup(self):
        class Prefilled(Runtime):
            def initial_context(self):
                self.calls.append('windows_list');return {'windows':[{'window_id':2}],'context_prefilled':True}
        seen=[]
        async def planner(packet,state,*_):
            seen.append(state)
            return proposal('finish',{'summary':'Window metadata is ready.'})
        self.service.tools_factory=Prefilled;self.service.planner=planner
        await self.service.handle('prefill')
        self.assertTrue(seen[0]['context_prefilled']);self.assertEqual(self.service.model_calls,1)
        self.assertEqual(Runtime.instances[0].calls,['windows_list']);self.assertTrue(Runtime.instances[0].closed)
        self.assertEqual(self.service.job['trace'][0]['timing']['source'],'prefill')
    async def test_full_model_and_tool_timings_survive_session_close_without_user_text(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.service.journal=SessionJournal(Path(temporary)/'logs',tools=SCHEMAS);self.service.journal.start()
            self.decisions=[proposal('app_open',{'app_id':'project:rgbpaint'}),proposal('finish',{'summary':'Open.'})]
            await self.service.handle('logged');await self.service.close()
            raw=self.service.journal.path.read_text();events=[json.loads(line) for line in raw.splitlines()]
            self.assertNotIn('Open rgbPaint.',raw)
            self.assertEqual(len([e for e in events if e['event']=='planner_finish']),2)
            tool=next(e for e in events if e['event']=='tool_finish');self.assertEqual(tool['tool'],'app_open');self.assertGreaterEqual(tool['elapsed_ms'],0)
            self.assertTrue(any(e['event']=='task_finish' for e in events));self.assertTrue(self.service.journal.metadata()['closed'])
    async def test_live_error_keeps_code_and_correlation_without_message_or_context(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.service.journal=SessionJournal(Path(temporary)/'logs',tools=SCHEMAS);self.service.journal.start()
            secret='sk-private-fixture-never-record'
            self.service.note_received({'type':'error','error':{'code':'missing_scope','type':'invalid_request_error',
                'message':'api.responses.write history compaction session will continue '+secret}})
            self.assertIsNone(self.service.last_live_error)
            self.service.note_sent({'type':'session.commentary.append','event_id':'sent-1','content':secret})
            self.service.note_received({'type':'error','event_id':'received-1','error':{'code':'unknown_parameter','type':'invalid_request_error','param':'session.voice','client_event_id':'sent-1','message':secret}})
            self.service.note_connection_end(RuntimeError(secret))
            self.service.journal.close();raw=self.service.journal.path.read_text()
            self.assertNotIn(secret,raw);self.assertNotIn('sent-1',raw)
            self.assertEqual(self.service.last_live_error,{'error_code':'unknown_parameter','error_type':'invalid_request_error','error_param':'session.voice','client_event_type':'session.commentary.append'})
            error=next(json.loads(line) for line in raw.splitlines() if json.loads(line)['event']=='live_error')
            self.assertEqual(error['client_event_type'],'session.commentary.append')
            self.assertTrue(any(json.loads(line)['event']=='live_notice' for line in raw.splitlines()))
    async def test_planning_cancellation_and_timeout_have_distinct_logged_outcomes(self):
        for failure,outcome in ((PlanningCancelled,'cancelled'),(PlanningTimeout,'timed_out')):
            with tempfile.TemporaryDirectory() as temporary:
                self.service.completed={};self.service.journal=SessionJournal(Path(temporary)/'logs',tools=SCHEMAS);self.service.journal.start()
                async def planner(*_):raise failure('Synthetic planner stop')
                self.service.planner=planner;await self.service.handle('planning-'+outcome);self.service.journal.close()
                events=[json.loads(line) for line in self.service.journal.path.read_text().splitlines()]
                self.assertEqual(next(e['outcome'] for e in events if e['event']=='planner_finish'),outcome)
    async def test_lifecycle_goes_through_typed_decision_without_opening_apps(self):
        self.decisions=[proposal('overlay_close',{})];await self.service.handle('close')
        self.assertEqual(self.exit.requests,['overlay']);self.assertEqual(Runtime.instances,[])
    async def test_invalid_model_fields_never_reach_runtime(self):
        self.decisions=[{'tool':'app_open','arguments':{'app_id':'project:rgbpaint','permissions':'full'}}]*2
        await self.service.handle('invalid');self.assertEqual(Runtime.instances,[])
        self.assertEqual(self.service.last_stop['error_type'],'InvalidDecision')
        self.assertEqual(self.service.model_calls,2);self.assertEqual(self.service.validation_corrections,1)
    async def test_one_corrected_proposal_uses_same_request_and_dispatches_only_valid_keys(self):
        seen=[]
        async def planner(packet,state,history,cancel):
            seen.append((packet,state,history))
            if len(seen)==1:return {'tool':'press_keys','arguments':{'keys':['Ctrl','s']}}
            if len(seen)==2:return proposal('press_keys',{'keys':['Control_L','s']})
            return proposal('finish',{'summary':'Key input sent.'})
        self.service.planner=planner
        await self.service.handle('corrected')
        self.assertEqual(Runtime.instances[0].calls,['press_keys'])
        self.assertEqual(seen[0][0],seen[1][0]);self.assertEqual(seen[0][2],seen[1][2])
        self.assertNotIn('validation_feedback',seen[0][1])
        self.assertFalse(seen[1][1]['validation_feedback']['dispatched'])
        self.assertEqual(self.service.model_calls,3);self.assertEqual(self.service.validation_corrections,1)
        self.assertIsNone(self.service.last_stop)
        self.assertEqual(self.service.snapshot()['recent_decisions'][0]['tool'],'press_keys')
    async def test_network_error_is_not_retried_or_relabelled_as_a_keyboard_error(self):
        calls=0
        async def planner(*_):
            nonlocal calls
            calls+=1;raise RuntimeError('Modular planner failed (HTTP 429); no retry issued')
        self.service.planner=planner
        await self.service.handle('network')
        self.assertEqual(calls,1);self.assertEqual(Runtime.instances,[])
        self.assertEqual(self.service.validation_corrections,0);self.assertIsNone(self.service.last_stop['tool'])
    async def test_cancellation_after_rejected_proposal_prevents_correction_call(self):
        calls=0
        async def planner(packet,state,history,cancel):
            nonlocal calls
            calls+=1;cancel.set();return {'tool':'press_keys','arguments':{'keys':['Ctrl','s']}}
        self.service.planner=planner
        await self.service.handle('cancelled-validation')
        self.assertEqual(calls,1);self.assertEqual(Runtime.instances,[])
        self.assertEqual(self.service.validation_corrections,0)
    async def test_changed_request_after_rejected_proposal_prevents_old_request_retry(self):
        calls=0
        async def planner(*_):
            nonlocal calls
            calls+=1
            self.context.observe({'type':'session.input_transcript.delta','delta':' Actually keep it closed.','start_ms':2100,'end_ms':3000})
            return {'tool':'press_keys','arguments':{'keys':['Ctrl','s']}}
        self.service.planner=planner
        await self.service.handle('superseded-validation')
        self.assertEqual(calls,1);self.assertEqual(Runtime.instances,[])
        self.assertEqual(self.service.validation_corrections,0)
    async def test_subprocess_validation_metadata_reaches_bounded_correction(self):
        self.service.planner=None;requests=[]
        replies=[{'error':'Rejected fixture','error_type':'InvalidDecision','validation':{'tool':'press_keys','code':'argument_schema'}},
            {'decision':proposal('finish',{'summary':'No input sent.'})}]
        class Process:
            def __init__(self,value):self.value=value;self.returncode=1 if 'error' in value else 0
            async def communicate(self,raw):requests.append(json.loads(raw));return json.dumps(self.value).encode(),b''
        async def spawn(*_args,**_options):return Process(replies.pop(0))
        with patch('desktop_service.asyncio.create_subprocess_exec',spawn):await self.service.handle('stdio-correction')
        self.assertEqual(len(requests),2);self.assertEqual(Runtime.instances,[])
        self.assertFalse(requests[1]['state']['validation_feedback']['dispatched'])
        self.assertEqual(requests[0]['context'],requests[1]['context'])
    async def test_corrected_proposal_cannot_dispatch_after_task_deadline(self):
        clock=[10.];calls=0
        async def planner(*_):
            nonlocal calls
            calls+=1
            if calls==1:
                clock[0]=189.;return {'tool':'press_keys','arguments':{'keys':['Ctrl','s']}}
            clock[0]=191.;return proposal('app_open',{'app_id':'project:rgbpaint'})
        self.service.planner=planner
        with patch('desktop_service.time.monotonic',lambda:clock[0]):await self.service.handle('expired-correction')
        self.assertEqual(calls,2);self.assertEqual(Runtime.instances,[])
        self.assertIn('expired before dispatch',self.service.last_stop['reason'])
    async def test_failure_preserves_prior_drawing_and_reports_actual_rejected_tool(self):
        class DrawingRuntime(Runtime):
            def call(self,name,args):self.calls.append(name);return {'saved_document':None}
        self.service.tools_factory=DrawingRuntime
        self.decisions=[proposal('app_open',{'app_id':'project:rgbpaint'}),
            proposal('draw_path',{'points':[[.2,.2],[.8,.8]],'duration':.5,'region':'page'}),
            proposal('window_observe',{'window_id':123}),
            {'tool':'press_keys','arguments':{'keys':['Ctrl','z']}},
            {'tool':'press_keys','arguments':{'keys':['ctrl+z']}}]
        await self.service.handle('partial')
        self.assertEqual(Runtime.instances[0].calls,['app_open','draw_path','window_observe'])
        self.assertEqual(self.service.last_stop['tool'],'press_keys')
        facts=json.loads(self.events[-1]['content'])['runtime_records']
        self.assertEqual(facts['status'],'stopped');self.assertEqual(facts['draw_paths_dispatched'],1)
        self.assertIn('draw_path',facts['completed_tools']);self.assertFalse(facts['saved_file_verified'])
        self.assertFalse(facts['uncertain_effect']);self.assertTrue(facts['cleanup_completed'])
        self.assertLessEqual(len(self.events[-1]['content'].encode()),500)
    async def test_document_precondition_reports_blocker_and_no_uncertain_input(self):
        class Refused(Runtime):
            def call(self,name,args):
                self.last_operation={'operation_id':'f'*32,'tool':name}
                raise DesktopPreconditionError()
        self.service.tools_factory=Refused;self.decisions=[proposal('paint_select',{})]
        await self.service.handle('unverified-document')
        facts=json.loads(self.events[-1]['content'])['runtime_records']
        self.assertEqual(facts['failure_stage'],'pre_dispatch');self.assertEqual(facts['failure_code'],'paint_document_unverified')
        self.assertIn('verified Torque paint document',facts['blocker']);self.assertFalse(facts['uncertain_effect'])
        self.assertEqual(self.context.snapshot()['uncertain_actions'],[])
        self.assertEqual(self.service.last_stop['tool'],'paint_select')
    async def test_successful_new_task_clears_previous_failure_diagnostics(self):
        self.decisions=[{'tool':'press_keys','arguments':{'keys':['Ctrl','s']}}]*2
        await self.service.handle('failed');self.assertIsNotNone(self.service.last_stop)
        self.context.observe({'type':'session.output_transcript.delta','delta':'The task stopped.','start_ms':3000,'end_ms':4000})
        self.context.observe({'type':'session.input_transcript.delta','delta':'Open paint again.','start_ms':6000,'end_ms':7000});self.now[0]=12.
        self.decisions=[proposal('finish',{'summary':'No further action requested.'})]
        await self.service.handle('new');self.assertIsNone(self.service.last_stop)
    async def test_failure_keeps_confirmed_save_even_after_later_observation(self):
        class SavedRuntime(Runtime):
            def call(self,name,args):
                self.calls.append(name)
                return {'saved_document':{'file_verified':True}} if name=='paint_save' else {'saved_document':None}
        self.service.tools_factory=SavedRuntime
        self.decisions=[proposal('paint_save',{}),proposal('window_observe',{'window_id':123}),
            {'tool':'press_keys','arguments':{'keys':['Ctrl','z']}}]
        self.decisions.append({'tool':'press_keys','arguments':{'keys':['Ctrl','z']}})
        await self.service.handle('saved-partial')
        facts=json.loads(self.events[-1]['content'])['runtime_records']
        self.assertTrue(facts['saved_file_verified']);self.assertIn('paint_save',facts['completed_tools'])
    async def test_close_keeps_human_approval_out_of_model_control(self):
        state=ApprovalState();pending={'request_id':'request','session_id':'session','arguments':{'purpose':'fixture'}}
        state.update(pending);state.answer('yes');self.assertEqual(state.drain(),[])
        state.answer(True);self.assertEqual(state.drain(),[{'request_id':'request','session_id':'session','allow':True}])
    async def test_user_correction_during_planning_blocks_stale_action(self):
        began=asyncio.Event();release=asyncio.Event()
        async def planner(*_):began.set();await release.wait();return proposal('app_open',{'app_id':'project:rgbpaint'})
        self.service.planner=planner;work=asyncio.create_task(self.service.handle('stale'))
        await began.wait()
        self.context.observe({'type':'session.output_transcript.delta','delta':'I am checking the apps.','start_ms':3000,'end_ms':4000})
        self.context.observe({'type':'session.input_transcript.delta','delta':'Actually do not open it.','start_ms':6000,'end_ms':7000})
        release.set()
        for _ in range(20):
            if self.service.phase=='waiting_for_followup':break
            await asyncio.sleep(.01)
        self.assertEqual(Runtime.instances,[]);self.assertEqual(self.service.phase,'waiting_for_followup')
        await self.service.cancel_current();await work;self.assertEqual(Runtime.instances,[])
    async def test_late_same_utterance_fragment_replans_without_waiting_for_new_delegation(self):
        began=asyncio.Event();release=asyncio.Event();calls=0
        async def planner(packet,*_):
            nonlocal calls
            calls+=1
            if calls==1:
                began.set();await release.wait();return proposal('app_open',{'app_id':'project:rgbpaint'})
            self.assertIn('do not open',packet['latest_ask']['text'])
            return proposal('finish',{'summary':'No application was opened.'})
        self.service.planner=planner;work=asyncio.create_task(self.service.handle('streaming'));await began.wait()
        self.context.observe({'type':'session.input_transcript.delta','delta':' Actually do not open it.','start_ms':2200,'end_ms':3500})
        self.now[0]=12.;release.set();await asyncio.wait_for(work,2)
        self.assertEqual(calls,2);self.assertEqual(Runtime.instances,[])
        self.assertEqual(self.service.job['public']['revision'],2)
    async def test_read_only_side_question_preserves_active_task(self):
        waiting=asyncio.Event();finish=asyncio.Event();calls=0
        async def planner(packet,state,history,cancel):
            nonlocal calls
            if state.get('routing_only'):return proposal('apps_list',{'query':'','scope':'desktop'})
            calls+=1
            if calls==1:return proposal('app_open',{'app_id':'project:rgbpaint'})
            waiting.set();await finish.wait();return proposal('finish',{'summary':'The requested app is open.'})
        self.service.planner=planner;original=asyncio.create_task(self.service.handle('original'));await waiting.wait()
        self.context.observe({'type':'session.output_transcript.delta','delta':'The app is open now.','start_ms':3000,'end_ms':4000})
        self.context.observe({'type':'session.input_transcript.delta','delta':'How many shortcuts?','start_ms':6000,'end_ms':7000});self.now[0]=12.
        task_id=self.service.job['id'];await self.service.handle('aside')
        self.assertEqual(self.service.job['id'],task_id);self.assertFalse(Runtime.instances[0].cancelled)
        self.assertEqual(Runtime.instances[0].calls,['app_open','apps_list'])
        finish.set();await original;self.assertTrue(Runtime.instances[0].closed)
    async def test_parallel_duplicate_delegations_do_not_start_two_jobs(self):
        began=asyncio.Event();release=asyncio.Event();calls=0
        async def planner(*_):
            nonlocal calls
            calls+=1
            if calls==1:began.set();await release.wait();return proposal('app_open',{'app_id':'project:rgbpaint'})
            return proposal('finish',{'summary':'The app is open.'})
        self.service.planner=planner;first=asyncio.create_task(self.service.handle('first'));await began.wait()
        await self.service.handle('duplicate');self.assertEqual(self.service.counter,1);self.assertEqual(calls,1)
        release.set();await first;self.assertEqual(len(Runtime.instances),1)
    async def test_retracted_close_during_cleanup_does_not_arm_goodbye(self):
        packet=self.context.snapshot()
        async def cancelled_then_corrected():
            self.context.observe({'type':'session.input_transcript.delta','delta':' Actually keep it open.','start_ms':2200,'end_ms':3500})
        self.service.cancel_current=cancelled_then_corrected
        await self.service.lifecycle('overlay_close','close',packet);self.assertEqual(self.exit.requests,[])
    async def test_interrupted_authorized_effect_is_recorded_unknown_and_not_replayed(self):
        service=self.service
        class Interrupted(Runtime):
            def call(self,name,args):
                self.calls.append(name);self.last_operation={'operation_id':'b'*32,'tool':name}
                service.phase='interpreting_followup'
                raise RuntimeError('Fixture interrupted after authorization')
        self.service.tools_factory=Interrupted
        self.decisions=[proposal('app_open',{'app_id':'project:rgbpaint'})]
        await self.service.handle('interrupted')
        actions=self.context.snapshot()['uncertain_actions']
        self.assertEqual(len(actions),1);self.assertEqual(actions[0]['data']['outcome'],'unknown')
        self.assertEqual(self.context.snapshot()['completed_actions'],[])
        self.assertFalse(actions[0]['data']['retry_allowed']);self.assertEqual(Runtime.instances[0].calls,['app_open'])
        self.assertEqual(self.service.validation_corrections,0)
        facts=json.loads(self.events[-1]['content'])['runtime_records']
        self.assertTrue(facts['uncertain_effect']);self.assertEqual(facts['completed_tools'],[])


if __name__=='__main__':unittest.main()
