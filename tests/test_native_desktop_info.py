"""Read-only desktop facts and GPT-Live delegation, without model/audio calls."""
import asyncio
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control/native-voice'
if not (ROOT/'desktop_info.py').is_file():ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('native_desktop_info',ROOT/'desktop_info.py')
info=importlib.util.module_from_spec(spec);spec.loader.exec_module(info)


class DesktopFactsTests(unittest.TestCase):
    def test_counts_launchers_without_exposing_commands_or_following_symlinks(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'paint.desktop').write_text('[Desktop Entry]\nType=Application\nName=Paint\nExec=PRIVATE_TEST_MARKER\n')
            (root/'hidden.desktop').write_text('[Desktop Entry]\nType=Application\nName=Hidden\nHidden=true\n')
            (root/'directory.desktop').write_text('[Desktop Entry]\nType=Directory\nName=Folder\n')
            (root/'alias.desktop').symlink_to(root/'paint.desktop')
            snapshot=info.shortcut_snapshot(root)
            self.assertEqual(snapshot,{'shortcut_count':1,'shortcut_names':['Paint']})
            self.assertNotIn('PRIVATE_TEST_MARKER',info.spoken_facts(snapshot))
    def test_result_is_bounded_and_distinguishes_shortcuts_from_installed_apps(self):
        content=info.spoken_facts({'shortcut_count':100,'shortcut_names':['长名称'*50]*100})
        self.assertLessEqual(len(content.encode()),480);self.assertIn('100',content)
        self.assertIn('not installed software or open windows',content)
    def test_app_specific_prompt_exposes_only_read_only_metadata(self):
        old='Personality\nDelegation policy: Backend tools: none. Do not generate <|SpawnThinking|>.'
        changed=info.desktop_instructions(old)
        self.assertIn('Generate <|SpawnThinking|>',changed);self.assertIn('No app launching',changed)
        self.assertNotIn('Do not generate <|SpawnThinking|>',changed)
        self.assertEqual(old,'Personality\nDelegation policy: Backend tools: none. Do not generate <|SpawnThinking|>.')
        full=info.desktop_instructions(old,full_desktop=True)
        self.assertIn('launch apps',full);self.assertNotIn('backend returns read-only shortcut names',full)
        self.assertNotIn('No app launching',full);self.assertIn('runtime_records',full)


class Socket:
    def __init__(self):self.sent=[];self.incoming=asyncio.Queue()
    async def send(self,raw):self.sent.append(json.loads(raw))
    async def recv(self):return await self.incoming.get()


class Context:
    def __init__(self,socket):self.socket=socket;self.closed=False
    async def __aenter__(self):return self.socket
    async def __aexit__(self,*_):self.closed=True


class DelegationTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_adapts_capabilities_and_audio_packets_pass_unchanged(self):
        socket=Socket();context=Context(socket)
        async with info.DesktopConnection(context) as connection:
            await connection.send(json.dumps({'type':'session.start','session':{'model':'gpt-live-1','instructions':'Delegation policy: Backend tools: none. Do not generate <|SpawnThinking|>.','audio':{'format':{'type':'audio/pcm','rate':24000}}}}))
            await connection.send(json.dumps({'type':'session.input_audio.append','audio':'fixture-audio'}))
        self.assertEqual(socket.sent[0]['session']['delegation'],{'type':'client','acknowledgement_delay_ms':800})
        self.assertEqual(socket.sent[0]['session']['model'],'gpt-live-1')
        self.assertEqual(socket.sent[1],{'type':'session.input_audio.append','audio':'fixture-audio'})
        self.assertTrue(context.closed)
    async def test_delegation_returns_fresh_facts_with_same_id_and_deduplicates(self):
        socket=Socket();calls=[]
        def read():calls.append(1);return {'shortcut_count':2,'shortcut_names':['Paint','Torque']}
        event=json.dumps({'type':'session.delegation.created','delegation':{'id':'opaque-id','target':'client'}})
        async with info.DesktopConnection(Context(socket),read) as connection:
            await socket.incoming.put(event);self.assertEqual(await connection.recv(),event)
            await asyncio.wait_for(asyncio.gather(*connection.tasks),2)
            await socket.incoming.put(event);await connection.recv();await asyncio.sleep(.01)
            self.assertEqual(calls,[1]);self.assertEqual(len(socket.sent),1)
            self.assertEqual(socket.sent[0]['delegation_id'],'opaque-id')
            self.assertIn('2 application shortcuts',socket.sent[0]['content'])
    async def test_other_targets_and_malformed_metadata_do_not_start_lookups(self):
        socket=Socket();calls=[]
        async with info.DesktopConnection(Context(socket),lambda:calls.append(1)) as connection:
            for delegation in (None,{'id':'x','target':'responses'}):
                raw=json.dumps({'type':'session.delegation.created','delegation':delegation})
                await socket.incoming.put(raw);self.assertEqual(await connection.recv(),raw)
        self.assertEqual(calls,[]);self.assertEqual(socket.sent,[])
    async def test_lookup_failure_does_not_echo_exception_or_claim_an_action(self):
        socket=Socket()
        def read():raise RuntimeError('PRIVATE_TEST_MARKER')
        async with info.DesktopConnection(Context(socket),read) as connection:
            await socket.incoming.put(json.dumps({'type':'session.delegation.created','delegation':{'id':'x','target':'client'}}));await connection.recv()
            await asyncio.wait_for(asyncio.gather(*connection.tasks),2)
        self.assertNotIn('PRIVATE_TEST_MARKER',socket.sent[0]['content']);self.assertIn('No action was performed',socket.sent[0]['content'])
    async def test_closing_discards_a_late_lookup_result(self):
        socket=Socket();began=threading.Event();finish=threading.Event()
        def read():began.set();finish.wait(2);return {'shortcut_count':0,'shortcut_names':[]}
        async with info.DesktopConnection(Context(socket),read) as connection:
            await socket.incoming.put(json.dumps({'type':'session.delegation.created','delegation':{'id':'x','target':'client'}}));await connection.recv()
            await asyncio.to_thread(began.wait,1)
            await connection.send(json.dumps({'type':'session.close'}));finish.set()
            await asyncio.wait_for(asyncio.gather(*connection.tasks),2)
        self.assertEqual(socket.sent,[{'type':'session.close'}])


if __name__=='__main__':unittest.main()
