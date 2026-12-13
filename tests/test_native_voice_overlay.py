"""Native voice presentation: wrapping, speaker order, idle and bounded viewport."""
import importlib.util
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control/native-voice'
if not (ROOT/'overlay_state.py').is_file():ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('native_overlay_state',ROOT/'overlay_state.py')
state=importlib.util.module_from_spec(spec);spec.loader.exec_module(state)
orb_spec=importlib.util.spec_from_file_location('native_mini_orb',ROOT/'mini_orb.py')
mini=importlib.util.module_from_spec(orb_spec);orb_spec.loader.exec_module(mini)


def measure(text,width,size):
    import math
    return math.ceil(max(1,len(text))*size*.6/width)*round(size*1.4)


class NativeVoiceOverlayTests(unittest.TestCase):
    def test_live_opens_automatically_with_explicit_manual_override(self):
        self.assertTrue(state.start_on_open(True))
        self.assertFalse(state.start_on_open(True,manual_start=True))
        self.assertFalse(state.start_on_open(False))
        self.assertTrue(state.start_on_open(False,demo_autostart=True))

    def test_input_feedback_is_not_hidden_by_a_queued_greeting(self):
        v=state.view({'phase':'ready','speech_active':True,'sent':.8,'speaking_until':50},True,10)
        self.assertEqual(v['orb_mode'],'listening');self.assertEqual(v['energy'],.8)
        ended=state.view({'phase':'idle','speech_active':True,'sent':.8},False,10)
        self.assertEqual(ended['energy'],0);self.assertFalse(ended['input_active'])
    def test_idle_clears_stale_captions_only_after_session_stops(self):
        source={'phase':'idle','input_text':'previous request','output_text':'previous reply'}
        self.assertTrue(state.view(source,False,10)['compact'])
        self.assertFalse(state.view(source,True,10)['compact'])

    def test_user_is_above_torque_and_both_texts_are_preserved(self):
        source={'phase':'ready','input_text':'Can you hear me?','output_text':'Yep, every word.'}
        view=state.view(source,True,10);plan=state.geometry(view,640,480,measure)
        self.assertEqual(plan['width'],480);self.assertEqual([r['label'] for r in plan['rows']],['You','Torque'])
        self.assertLess(plan['rows'][0]['y'],plan['rows'][1]['y'])
        self.assertEqual(view['assistant'],source['output_text'])

    def test_long_captions_show_only_two_lines_of_latest_text_without_changing_context(self):
        view=state.view({'phase':'ready','input_text':'hello '*300,'output_text':'reply '*300},True,10)
        plan=state.geometry(view,640,480,measure)
        self.assertLessEqual(plan['height'],110);self.assertEqual(plan['scroll_max'],0)
        for row in plan['rows']:
            self.assertLessEqual(row['height'],2*measure('Ag',plan['text_width'],row['size']))
            self.assertTrue(row['display_text'].startswith('… '))
        self.assertEqual(view['user'],'hello '*300);self.assertEqual(view['assistant'],'reply '*300)

    def test_newlines_unicode_and_latest_result_fit_caption_budget(self):
        original=('earlier words\n'*100)+'最新の結果: circle stopped before drawing.'
        view=state.view({'phase':'ready','input_text':original,'output_text':original},True,10)
        plan=state.geometry(view,320,480,measure)
        for row in plan['rows']:
            self.assertNotIn('\n',row['display_text']);self.assertTrue(row['display_text'].endswith('drawing.'))
            self.assertLessEqual(row['height'],2*measure('Ag',plan['text_width'],row['size']))
        self.assertEqual(view['assistant'],original)

    def test_approval_command_is_not_truncated_with_captions(self):
        pending={'tool':'shell','app_name':'Terminal','arguments':{'command':'synthetic-command '*8}}
        value=state.view({'phase':'ready','input_text':'hello '*100,'output_text':'reply '*100,'desktop_approval':pending},True,10)
        plan=state.geometry(value,640,480,measure)
        row=next(row for row in plan['rows'] if row['key']=='approval_text')
        self.assertEqual(row['display_text'],value['approval_text']);self.assertIsNone(row['max_lines'])

    def test_touch_targets_fit_and_do_not_overlap_on_idle_or_active_card(self):
        for source,running in (({'phase':'idle'},False),({'phase':'ready','output_text':'Hi'},True)):
            plan=state.geometry(state.view(source,running,10),640,480,measure)
            ring,close=plan['ring'],plan['close']
            self.assertEqual(ring[2:],(44,44));self.assertEqual(close[2:],(44,44))
            self.assertLessEqual(ring[0]+ring[2],close[0]);self.assertLessEqual(close[0]+close[2],plan['width'])
            self.assertTrue(state.contains(ring,ring[0]+2,ring[1]+2));self.assertFalse(state.contains(ring,-1,-1))

    def test_error_is_separate_from_spoken_caption(self):
        view=state.view({'phase':'error','message':'Microphone unavailable','output_text':'Last spoken reply'},False,10)
        self.assertEqual(view['error'],'Microphone unavailable');self.assertEqual(view['assistant'],'Last spoken reply')
        self.assertEqual(view['mood'],'error');self.assertFalse(view['compact'])

    def test_untrusted_controls_and_nonfinite_meter_are_sanitized(self):
        view=state.view({'phase':'ready','output_text':'Hello\x00\x1b world','sent':float('nan')},True,10)
        self.assertEqual(view['assistant'],'Hello world');self.assertEqual(view['energy'],0.)

    def test_narrow_display_and_idle_geometry_remain_inside_screen(self):
        for width in (320,640):
            for source,running in (({'phase':'idle'},False),({'phase':'ready','output_text':'A longer wrapped reply '*10},True)):
                plan=state.geometry(state.view(source,running,10),width,480,measure)
                self.assertGreaterEqual(plan['x'],12);self.assertGreaterEqual(plan['y'],12)
                self.assertLessEqual(plan['x']+plan['width'],width-12)


class OutputSelectionTests(unittest.TestCase):
    def factory(self,output):
        class Client:
            def __init__(self):self.playback=object();self.started=False
            def running(self):return self.started
            def start(self):self.started=True
            def snapshot(self):return {'phase':'idle','audio_output':output}
            def request_stop(self):self.started=False
            def set_talking(self,value):pass
        return Client()
    def test_output_is_chosen_before_session_and_locked_while_running(self):
        selected=['bluetooth'];client=state.OutputClient(self.factory,lambda:selected[0])
        volume=client.playback;client.start();self.assertEqual(client.output,'bluetooth');self.assertIs(client.playback,volume)
        selected[0]='headset';client.start();self.assertEqual(client.output,'bluetooth')
        client.request_stop();client.start();self.assertEqual(client.output,'headset');self.assertIs(client.playback,volume)
    def test_unavailable_audio_does_not_start_a_model_session(self):
        def unavailable():raise RuntimeError('Microphone unavailable')
        client=state.OutputClient(self.factory,unavailable);client.start()
        self.assertFalse(client.running());self.assertEqual(client.snapshot()['phase'],'error')
        self.assertEqual(client.snapshot()['message'],'Microphone unavailable')
    def test_auto_uses_line_out_without_bluetooth_discovery(self):
        calls=[]
        self.assertEqual(state.select_output('auto',lambda output:calls.append(output)),'line-out')
        self.assertEqual(calls,['line-out']);calls=[]
        def disconnected(output):
            calls.append(output)
            raise RuntimeError('Line Out unavailable')
        with self.assertRaisesRegex(RuntimeError,'Line Out unavailable'):
            state.select_output('auto',disconnected)
        self.assertEqual(calls,['line-out'])
    def test_an_explicit_output_choice_is_preserved(self):
        calls=[];self.assertEqual(state.select_output('line-out',lambda output:calls.append(output)),'line-out')
        self.assertEqual(calls,['line-out'])


class MiniOrbTests(unittest.TestCase):
    def factory(self,mode,size):
        self.created.append((mode,size))
        class Engine:
            speed=1.
            def frame(self,t):return ('existing-geometry',mode,t)
        return Engine()
    def test_microphone_envelope_reacts_quickly_and_decays_without_a_fake_wave(self):
        self.created=[];orb=mini.MiniOrb(self.factory)
        orb.update('listening',0,10);self.assertEqual(orb.level,0)
        orb.update('listening',1,10.1);self.assertGreater(orb.level,.8)
        loud=orb.level;orb.update('listening',0,10.3);self.assertLess(orb.level,loud)
        for i in range(40):orb.update('listening',0,10.4+i*.03)
        self.assertLess(orb.level,.001)
    def test_existing_geometry_is_cached_and_state_changes_crossfade(self):
        self.created=[];orb=mini.MiniOrb(self.factory)
        orb.update('breathing',0,10);self.assertEqual(len(list(orb.frames(10))),1)
        orb.update('listening',.8,11);frames=list(orb.frames(11.11))
        self.assertEqual(len(frames),2);self.assertAlmostEqual(sum(weight for _,weight in frames),1.)
        self.assertEqual(len(list(orb.frames(11.4))),1)
        self.assertEqual(self.created,[('breathing',20),('listening',20)])


if __name__=='__main__':unittest.main()
