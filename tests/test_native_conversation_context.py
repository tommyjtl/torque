"""Latest captions, exact request/history separation and stale lookup replies."""
import asyncio
import importlib.util
import json
from pathlib import Path
import threading
import unittest

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control/native-voice'
if not (ROOT/'conversation_context.py').is_file():ROOT=Path(__file__).resolve().parents[1]
def load(name):
    spec=importlib.util.spec_from_file_location('native_'+name,ROOT/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
context_module=load('conversation_context');info=load('desktop_info');overlay=load('overlay_state')


def fragment(role,text,start,end=None,identity=None):
    event={'type':f'session.{role}_transcript.delta','delta':text,'start_ms':start,'end_ms':start+200 if end is None else end}
    if identity:event['event_id']=identity
    return event


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.now=10.;self.context=context_module.ConversationContext(lambda:self.now)
    def add(self,role,text,start,end=None,identity=None):self.context.observe(fragment(role,text,start,end,identity))
    def test_card_displays_latest_exchange_while_history_keeps_earlier_words(self):
        self.add('output','Heeey!',0)
        self.add('input','How many apps?',1500,2200)
        self.assertEqual(self.context.captions(),{'input_text':'How many apps?','output_text':''})
        self.add('output','There are seven shortcuts.',3000,4000)
        self.add('input','Is rgbPaint there?',6000,7000)
        self.assertEqual(self.context.captions(),{'input_text':'Is rgbPaint there?','output_text':''})
        self.add('output','No shortcut by that name.',8000,9000)
        self.assertEqual(self.context.captions()['output_text'],'No shortcut by that name.')
        packet=self.context.snapshot()
        self.assertEqual(packet['latest_ask']['text'],'Is rgbPaint there?')
        self.assertIn('How many apps?',[m['text'] for m in packet['recent_history']])
        self.assertIn('Heeey!',[m['text'] for m in packet['recent_history']])
    def test_short_backchannel_and_pause_do_not_erase_an_unfinished_ask(self):
        self.add('input',"I'd like",1000,1500);self.add('output','Sure.',1600,1700)
        self.add('input',' to change the drawing.',1800,2500)
        self.assertEqual(self.context.snapshot()['latest_ask']['text'],"I'd like to change the drawing.")
        self.add('input',' Make it blue.',5000,6000)
        # No substantial answer/new request boundary: keep the continuation.
        self.assertIn('change the drawing. Make it blue.',self.context.snapshot()['latest_ask']['text'])
    def test_late_fragments_update_original_exchange_not_current_caption(self):
        self.add('input','First ask.',1000,1800);self.add('output','First answer has several words.',2000,3500)
        self.add('input','Second ask.',5000,5500);self.add('output','Second answer.',6500,7000)
        self.add('output',' Old tail.',3500,3800)
        self.assertEqual(self.context.captions()['output_text'],'Second answer.')
        self.assertIn('First answer has several words. Old tail.',[m['text'] for m in self.context.snapshot()['recent_history']])
    def test_exact_fragments_are_deduplicated_only_by_event_id(self):
        self.add('input','Well, ',1000,1200,'one');self.add('input','Well, ',1000,1200,'one')
        self.add('input','well, ',1200,1400,'two');self.add('input','hello.',1400,1800,'three')
        self.assertEqual(self.context.snapshot()['latest_ask']['text'],'Well, well, hello.')
    def test_latest_words_do_not_overwrite_task_and_explicit_refinement_keeps_sources(self):
        self.add('input','Draw a rectangle.',1000,2000);packet=self.context.snapshot()
        self.assertTrue(self.context.begin_task('task-1',packet,'Draw a rectangle'))
        self.add('output','I am preparing the drawing.',3000,4000)
        self.add('input','How long will it take?',6000,7000)
        self.assertEqual(self.context.snapshot()['current_task']['interpretation'],'Draw a rectangle')
        self.assertFalse(self.context.revise_task(packet['request_token'],'Old result must not rewrite the task'))
        self.add('output','A few seconds for this.',8000,9000)
        self.add('input','Actually make it a blue triangle.',11000,13000)
        current=self.context.snapshot();self.assertTrue(self.context.revise_task(current['request_token'],'Draw a blue triangle'))
        task=self.context.snapshot()['current_task']
        self.assertEqual(task['version'],2);self.assertEqual(task['interpretation'],'Draw a blue triangle')
        self.assertEqual([m['text'] for m in task['source_requests']],['Draw a rectangle.','Actually make it a blue triangle.'])
    def test_request_version_changes_for_corrections_and_results_do_not_mutate_history(self):
        self.add('input','List the shortcuts.',1000,2000);packet=self.context.snapshot()
        self.context.begin_task('lookup',packet,'Read shortcuts')
        self.add('input',' Actually just count them.',2200,3500)
        facts={'shortcut_count':7,'shortcut_names':['Torque']}
        self.assertFalse(self.context.complete_lookup('lookup',packet,facts));facts['shortcut_names'].append('fake')
        stored=self.context.snapshot()['verified_facts'][0]
        self.assertEqual(stored['source'],'desktop_shortcut_reader');self.assertNotIn('fake',stored['data']['shortcut_names'])
        self.assertNotIn('shortcut_count',self.context.snapshot()['latest_ask'])
    def test_session_reset_forgets_history_task_and_facts(self):
        self.add('input','Private temporary words.',1000);packet=self.context.snapshot()
        self.context.begin_task('lookup',packet,'Read shortcuts');self.context.complete_lookup('lookup',packet,{'shortcut_count':0,'shortcut_names':[]})
        self.context.reset();new=self.context.snapshot()
        self.assertIsNone(new['latest_ask']);self.assertIsNone(new['current_task']);self.assertEqual(new['verified_facts'],[])
        self.assertFalse(self.context.current(packet['request_token']));self.assertEqual(self.context.captions()['input_text'],'')
    def test_bounded_memory_and_metadata_exclude_transcript_text(self):
        for i in range(50):
            self.add('input',f'private marker {i} '+'a'*800,i*5000,i*5000+1000)
            self.add('output','This is a synthetic answer.',i*5000+2000,i*5000+3000)
        self.assertLessEqual(len(self.context.messages),32);self.assertGreater(self.context.metadata()['history_omitted'],0)
        self.assertNotIn('private marker',json.dumps(self.context.metadata()))
        self.assertIn('private marker 49',self.context.snapshot()['latest_ask']['text'])
        self.add('input','b'*9000,999999,1000000)
        self.assertTrue(self.context.snapshot()['latest_ask']['truncated'])
    def test_invalid_timing_does_not_replace_the_current_ask(self):
        self.add('input','A real ask.',1000)
        self.context.observe(fragment('input','bad',float('nan')))
        self.context.observe(fragment('input','bad',-1))
        self.assertEqual(self.context.snapshot()['latest_ask']['text'],'A real ask.')
    def test_client_display_uses_context_without_changing_audio_or_model_state(self):
        class Client:
            playback=object()
            def running(self):return False
            def snapshot(self):return {'phase':'idle','input_text':'all old cumulative input','output_text':'all old cumulative output'}
            def start(self):pass
        client=overlay.OutputClient(lambda _:Client(),lambda:'headset',conversation=self.context)
        self.add('input','Latest only.',1000)
        self.assertEqual(client.snapshot()['input_text'],'Latest only.')
        self.assertEqual(client.client.snapshot()['input_text'],'all old cumulative input')
        client.start();self.assertIsNone(self.context.snapshot()['latest_ask'])


class Socket:
    def __init__(self):self.sent=[];self.incoming=asyncio.Queue()
    async def send(self,raw):self.sent.append(json.loads(raw))
    async def recv(self):return await self.incoming.get()
class Context:
    def __init__(self,socket):self.socket=socket
    async def __aenter__(self):return self.socket
    async def __aexit__(self,*_):pass


class ContextConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def received(self,connection,socket,event):
        raw=json.dumps(event);await socket.incoming.put(raw);self.assertEqual(await connection.recv(),raw)
    async def test_current_lookup_gets_latest_request_and_only_verified_names(self):
        now=[10.];memory=context_module.ConversationContext(lambda:now[0]);socket=Socket()
        async with info.DesktopConnection(Context(socket),lambda:{'shortcut_count':1,'shortcut_names':['Torque']},conversation=memory) as connection:
            await self.received(connection,socket,fragment('input','Is rgbPaint on the desktop?',1000,2200));now[0]=11.
            await connection.reply('lookup')
            self.assertEqual(socket.sent[0]['type'],'session.thinking.append')
            self.assertEqual(socket.sent[-1]['type'],'session.commentary.append')
            self.assertIn('Complete names: ["Torque"]',socket.sent[-1]['content'])
            self.assertNotIn('rgbPaint',socket.sent[-1]['content'])
            self.assertEqual(memory.snapshot()['current_task']['source_requests'][0]['text'],'Is rgbPaint on the desktop?')
    async def test_new_ask_while_lookup_runs_makes_old_result_reference_only(self):
        now=[10.];memory=context_module.ConversationContext(lambda:now[0]);socket=Socket();began=threading.Event();finish=threading.Event()
        def read():began.set();finish.wait(2);return {'shortcut_count':7,'shortcut_names':['Torque']}
        async with info.DesktopConnection(Context(socket),read,conversation=memory) as connection:
            await self.received(connection,socket,fragment('input','How many shortcuts?',1000,2000));now[0]=11.
            task=asyncio.create_task(connection.reply('old-lookup'));await asyncio.to_thread(began.wait,1)
            await self.received(connection,socket,fragment('input',' Actually tell me whether rgbPaint is there.',2100,4000));finish.set()
            await asyncio.wait_for(task,2)
            self.assertEqual(socket.sent[-1]['type'],'session.thinking.append')
            self.assertIn('Reference-only',socket.sent[-1]['content']);self.assertLessEqual(len(socket.sent[-1]['content'].encode()),500)
    async def test_correction_while_waiting_for_socket_lock_is_checked_before_speaking(self):
        now=[10.];memory=context_module.ConversationContext(lambda:now[0]);socket=Socket();began=threading.Event();finish=threading.Event()
        def read():began.set();finish.wait(2);return {'shortcut_count':1,'shortcut_names':['Torque']}
        async with info.DesktopConnection(Context(socket),read,conversation=memory) as connection:
            await self.received(connection,socket,fragment('input','List my shortcuts.',1000,2000));now[0]=11.
            task=asyncio.create_task(connection.reply('lookup'));await asyncio.to_thread(began.wait,1)
            await connection.lock.acquire()
            try:
                finish.set();await asyncio.sleep(.03)
                await self.received(connection,socket,fragment('input',' Actually count them.',2200,3500))
            finally:connection.lock.release()
            await asyncio.wait_for(task,2)
            self.assertEqual(socket.sent[-1]['type'],'session.thinking.append')
    def test_capability_prompt_requires_verified_membership_and_latest_ask(self):
        prompt=info.desktop_instructions('Delegation policy: Backend tools: none. Do not generate <|SpawnThinking|>.')
        self.assertIn('Never add a shortcut just because the user named an app',prompt)
        self.assertIn('Answer the latest user ask',prompt);self.assertIn('partial list cannot prove absence',prompt)


if __name__=='__main__':unittest.main()
