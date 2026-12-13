"""Scoped desktop policy, stale frames, handoff and inventory without a display."""
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control'
if not (ROOT/'desktop_runtime.py').is_file():ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
try:
    runtime=importlib.import_module('desktop_runtime')
    scene=importlib.import_module('scene')
    registry_module=importlib.import_module('registry')
    paint_module=importlib.import_module('paint_workflow')
    launch_paint_module=importlib.import_module('launch_rgbpaint')
finally:sys.path.pop(0)


def picture(width=200,height=150,papers=()):
    pixels=bytearray(bytes((190,190,190))*width*height)
    for left,top,w,h in papers:
        for y in range(top,top+h):pixels[(y*width+left)*3:(y*width+left+w)*3]=bytes((255,255,255))*w
    return scene.Pixels(width,height,bytes(pixels))


class FakeDriver:
    root=1
    def __init__(self):
        self.held=False;self.keys=[];self.expected_pointer=None;self.position=(0,0,0)
        self.key_state=set();self.focus=2;self.bounds=(10,10,200,150);self.calls=[];self.interrupt=None;self.releases=0
    def active(self):return self.focus
    def geometry(self,window):return (0,0,320,240) if window==1 else self.bounds
    def pointer(self):return self.position
    def pressed_keys(self):return self.key_state
    def require_target(self,window,geometry):
        if window!=self.focus:raise RuntimeError('Focus changed')
        if geometry!=self.bounds:raise RuntimeError('Geometry changed')
    def draw(self,window,points,duration,guard=None):
        self.calls.append(('draw',points,duration));self.held=True;self.position=(*self.position[:2],256)
        try:
            if self.interrupt:self.interrupt()
            if guard:guard()
            return {'motion_events':10}
        finally:self.release()
    def click(self,window,x,y,modifiers=(),guard=None):
        self.calls.append(('click',x,y));return {'clicked':True}
    def hotkey(self,window,keys,guard=None):
        self.calls.append(('hotkey',keys));return {'key_events':2*len(keys)}
    def type_text(self,window,text,guard=None):
        self.calls.append(('text',len(text)));return {'characters_dispatched':len(text),'verified':False}
    def release(self):self.releases+=1;self.held=False;self.keys=[];self.position=(*self.position[:2],0)


class FakeBackend:
    def __init__(self):self.frame=picture();self.captures=0
    def screenshot(self,window,path):
        self.captures+=1;Path(path).write_bytes(b'fixture');return {'path':str(path)}


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.root=Path(self.folder.name)
        self.driver=FakeDriver();self.backend=FakeBackend();self.now=[10.];self.process=['tick','boot']
        self.identity=runtime.WindowIdentity(2,123,'tick','boot')
    def tearDown(self):self.folder.cleanup()
    def session(self,allowed=True,**options):
        return runtime.DesktopSession(self.identity,root=self.root,driver=self.driver,backend=self.backend,
            decoder=lambda _:self.backend.frame,identity_reader=lambda _:tuple(self.process),
            clock=lambda:self.now[0],authorize=(lambda *_:True) if allowed else None,**options)

    def test_input_is_denied_by_default_before_extra_capture(self):
        with self.session(allowed=False) as session:
            observation=session.observe();captures=self.backend.captures
            with self.assertRaises(PermissionError):session.execute(observation.id,{'kind':'hotkey','keys':['F6']})
            self.assertEqual(self.driver.calls,[]);self.assertEqual(self.backend.captures,captures)

    def test_single_use_token_and_unknown_token_do_not_replay_input(self):
        with self.session() as session:
            observation=session.observe()
            with self.assertRaises(runtime.StaleObservation):session.execute('invented',{'kind':'hotkey','keys':['F6']})
            session.execute(observation.id,{'kind':'hotkey','keys':['F6']})
            with self.assertRaises(runtime.StaleObservation):session.execute(observation.id,{'kind':'hotkey','keys':['F6']})
            self.assertEqual(len(self.driver.calls),1)

    def test_expired_observation_is_rejected_before_input(self):
        with self.session() as session:
            observation=session.observe();self.now[0]+=6
            with self.assertRaises(runtime.StaleObservation):session.execute(observation.id,{'kind':'hotkey','keys':['F6']})
            self.assertEqual(self.driver.calls,[])

    def test_semantic_adapter_has_same_freshness_and_single_use_guards(self):
        calls=[]
        with self.session() as session:
            observation=session.observe()
            self.backend.frame=picture(papers=((20,20,160,110),))
            with self.assertRaises(runtime.StaleObservation):
                session.execute_semantic(observation.id,'element_click',lambda:calls.append('unsafe'))
            self.assertEqual(calls,[])
            observation=session.observe()
            def deliver():
                calls.append('once');return {'disposition':{'delivery':'delivered_unverified','retry':'unsafe'}}
            result=session.execute_semantic(observation.id,'element_click',deliver)
            self.assertTrue(result['observation_consumed'])
            with self.assertRaises(runtime.StaleObservation):session.execute_semantic(observation.id,'element_click',deliver)
            self.assertEqual(calls,['once'])

    def test_semantic_interruption_releases_input_and_is_not_replayed(self):
        with self.session() as session:
            observation=session.observe()
            def interrupted():raise RuntimeError('Synthetic uncertain delivery')
            with self.assertRaises(RuntimeError):session.execute_semantic(observation.id,'element_type',interrupted)
            self.assertTrue(session.events[-1]['effects_may_have_occurred'])
            self.assertFalse(self.driver.held)
            with self.assertRaises(runtime.StaleObservation):session.execute_semantic(observation.id,'element_type',interrupted)

    def test_rendered_change_with_same_geometry_is_rejected(self):
        with self.session() as session:
            observation=session.observe();self.backend.frame=picture(papers=((20,20,160,110),))
            with self.assertRaises(runtime.StaleObservation):session.execute(observation.id,{'kind':'click','point':[.5,.5]})
            self.assertEqual(self.driver.calls,[])

    def test_geometry_change_and_pid_reuse_are_rejected(self):
        with self.session() as session:
            observation=session.observe();self.driver.bounds=(10,10,201,150)
            with self.assertRaisesRegex(RuntimeError,'Geometry'):session.execute(observation.id,{'kind':'hotkey','keys':['F6']})
            self.driver.bounds=(10,10,200,150);self.process[0]='replacement'
            with self.assertRaisesRegex(RuntimeError,'identity'):session.execute(observation.id,{'kind':'hotkey','keys':['F6']})
            self.assertEqual(self.driver.calls,[])

    def test_human_pointer_or_keyboard_changes_stop_input(self):
        with self.session() as session:
            observation=session.observe();self.driver.position=(20,30,0)
            with self.assertRaises(runtime.InputCancelled):session.execute(observation.id,{'kind':'hotkey','keys':['F6']})
            self.driver.position=(0,0,0);self.driver.key_state={38}
            with self.assertRaises(runtime.InputCancelled):session.execute(observation.id,{'kind':'hotkey','keys':['F6']})
            self.assertEqual(self.driver.calls,[])

    def test_handoff_between_observations_is_sticky(self):
        with self.session() as session:
            session.observe();self.driver.position=(20,30,0)
            with self.assertRaises(runtime.InputCancelled):session.observe()
            self.driver.position=(0,0,0)
            with self.assertRaises(runtime.InputCancelled):session.observe()

    def test_clipped_page_needs_explicit_visible_frame(self):
        self.backend.frame=picture(papers=((0,20,160,110),))
        with self.session() as session:
            observation=session.observe(paper=True,allow_clipped_paper=True)
            self.assertTrue(observation.page_clipped)
            with self.assertRaises(ValueError):session.execute(observation.id,{'kind':'draw_path','points':[[0.,0.],[1.,1.]],'duration':1.})
            session.execute(observation.id,{'kind':'draw_path','region':'visible_paper','points':[[.2,.2],[.8,.8]],'duration':1.})
            self.assertEqual(len(self.driver.calls),1)

    def test_window_manager_ids_are_formatted_as_hex(self):
        with self.session() as session,patch.object(runtime.subprocess,'run') as request:
            observation=session.observe();session.execute(observation.id,{'kind':'fit_window'})
            self.assertTrue(all('0x2' in c.args[0] for c in request.call_args_list))

    def test_expiry_during_preflight_is_refused(self):
        with self.session() as session:
            observation=session.observe()
            original=self.backend.screenshot
            def slow(*args):self.now[0]+=6;return original(*args)
            self.backend.screenshot=slow
            with self.assertRaises(runtime.StaleObservation):session.execute(observation.id,{'kind':'hotkey','keys':['F6']})
            self.assertEqual(self.driver.calls,[])

    def test_cancellation_mid_path_releases_owned_input_and_marks_partial_effects(self):
        self.backend.frame=picture(papers=((20,20,160,110),))
        with self.session() as session:
            observation=session.observe(paper=True);self.driver.interrupt=session.cancel
            with self.assertRaises(runtime.InputCancelled):session.execute(observation.id,
                {'kind':'draw_path','region':'page','points':[[.1,.1],[.9,.9]],'duration':1.})
            self.assertFalse(self.driver.held)
            self.assertTrue(session.events[-1]['effects_may_have_occurred'])
    def test_terminal_command_clears_types_and_submits_as_one_observation(self):
        with self.session() as session:
            observation=session.observe()
            result=session.execute(observation.id,{'kind':'terminal_command','command':'cd ~'})
            self.assertEqual(self.driver.calls,[('hotkey',['Control_L','u']),('text',4),('hotkey',['Return'])])
            self.assertTrue(result['terminal_command_dispatched']);self.assertFalse(result['command_success_verified'])
            with self.assertRaises(runtime.StaleObservation):session.execute(observation.id,{'kind':'terminal_command','command':'pwd'})
    def test_interrupted_terminal_typing_never_sends_enter_or_replays(self):
        with self.session() as session:
            observation=session.observe()
            def interrupted(*args,**kwargs):raise RuntimeError('Synthetic typing interruption')
            self.driver.type_text=interrupted
            with self.assertRaisesRegex(RuntimeError,'typing interruption'):session.execute(observation.id,{'kind':'terminal_command','command':'cd ~'})
            self.assertEqual(self.driver.calls,[('hotkey',['Control_L','u'])])
            self.assertTrue(session.events[-1]['effects_may_have_occurred'])
            with self.assertRaises(runtime.StaleObservation):session.execute(observation.id,{'kind':'terminal_command','command':'cd ~'})
    def test_terminal_command_rejects_newlines_and_changed_focus_before_any_keys(self):
        with self.session() as session:
            observation=session.observe()
            with self.assertRaises(ValueError):session.execute(observation.id,{'kind':'terminal_command','command':'pwd\nwhoami'})
            self.assertEqual(self.driver.calls,[])
            self.driver.focus=99
            with self.assertRaises(RuntimeError):session.execute(observation.id,{'kind':'terminal_command','command':'cd ~'})
            self.assertEqual(self.driver.calls,[])

    def test_normalized_page_coordinates_use_verified_crop_origin(self):
        self.backend.frame=picture(papers=((20,20,160,110),))
        with self.session() as session:
            observation=session.observe(paper=True)
            session.execute(observation.id,{'kind':'draw_path','points':[[0.,0.],[1.,1.]],'duration':1.})
            self.assertEqual(self.driver.calls[0][1],[(30,30),(189,139)])

    def test_outside_coordinates_and_privilege_fields_are_rejected(self):
        with self.session() as session:
            observation=session.observe()
            with self.assertRaises(ValueError):session.execute(observation.id,{'kind':'click','point':[1.2,.5]})
            with self.assertRaises(ValueError):session.execute(observation.id,{'kind':'hotkey','keys':['F6'],'permissions':'full'})
            self.assertEqual(self.driver.calls,[])

    def test_text_is_dispatch_only_and_not_logged(self):
        with self.session() as session:
            observation=session.observe();result=session.execute(observation.id,{'kind':'type_text','text':'PRIVATE_TEST_MARKER'})
            self.assertFalse(result['verified']);self.assertNotIn('PRIVATE_TEST_MARKER',json.dumps(session.events))
            observation=session.observe()
            for text in ('x\n','你好','x'*161):
                with self.assertRaises(ValueError):session.execute(observation.id,{'kind':'type_text','text':text})

    def test_exclusive_lease_and_cleanup_after_refusal(self):
        with self.session() as first:
            second_driver=FakeDriver()
            with self.assertRaisesRegex(RuntimeError,'lease'):
                with runtime.DesktopSession(self.identity,root=self.root,driver=second_driver,backend=self.backend):pass
            self.assertEqual(second_driver.releases,0)
            self.assertIsNotNone(first.lock_fd)
        with self.session():pass

    def test_symlinked_lease_is_not_followed(self):
        folder=self.root/'runtime';folder.mkdir();target=self.root/'other';target.write_text('marker')
        (folder/'desktop.lock').symlink_to(target)
        with self.assertRaises(OSError):
            with self.session():pass
        self.assertEqual(target.read_text(),'marker')


class SceneTests(unittest.TestCase):
    def test_workspace_focus_point_is_derived_from_neutral_pixels(self):
        frame=picture(500,300,((250,70,200,150),))
        x,y=scene.workspace_point(frame)
        pixel=frame.rgb[(round(y*299)*500+round(x*499))*3:][:3]
        self.assertEqual(pixel,bytes((190,190,190)))
        with self.assertRaises(RuntimeError):scene.workspace_point(picture(200,150,((0,0,200,150),)))

    def test_paper_detection_and_clipped_or_ambiguous_paper_refusal(self):
        self.assertEqual(scene.find_page(picture(papers=((20,20,160,110),))),(20,20,160,110))
        with self.assertRaises(RuntimeError):scene.find_page(picture(papers=((0,20,160,110),)))
        with self.assertRaisesRegex(RuntimeError,'ambiguous'):
            scene.find_page(picture(500,250,((20,30,180,150),(280,30,180,150))))

    def test_visible_paper_patch_is_bounded_and_aspect_preserved(self):
        self.assertEqual(scene.find_page(picture(papers=((0,20,160,110),)),allow_clipped=True),(0,20,160,110))
        x,y,w,h=scene.drawing_patch((0,20,160,110))
        self.assertTrue(0<=x and 20<=y and x+w<=160 and y+h<=130)
        self.assertAlmostEqual(w/h,4/3,delta=.02)


class RegistryTests(unittest.TestCase):
    def test_xdg_precedence_hidden_entries_and_no_raw_exec_in_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);user=root/'home/.local/share/applications';system=root/'system';user.mkdir(parents=True);system.mkdir()
            (system/'editor.desktop').write_text('[Desktop Entry]\nType=Application\nName=System Editor\nExec=editor PRIVATE_TEST_MARKER\n')
            (user/'editor.desktop').write_text('[Desktop Entry]\nType=Application\nName=Hidden override\nHidden=true\n')
            (system/'terminal.desktop').write_text('[Desktop Entry]\nType=Application\nName=Terminal\nExec=terminal PRIVATE_TEST_MARKER\nStartupWMClass=Terminal\n')
            registry=registry_module.AppRegistry(project=root,home=root/'home',system_dirs=[system]);entries=registry.scan()
            self.assertNotIn('desktop:editor.desktop',registry.entries)
            self.assertNotIn('PRIVATE_TEST_MARKER',json.dumps(entries))
            cache=root/'cache/apps.json';registry.save(cache)
            self.assertNotIn('PRIVATE_TEST_MARKER',cache.read_text())
            self.assertEqual(cache.stat().st_mode&0o777,0o600)
            self.assertEqual(registry.resolve('Terminal')['id'],'desktop:terminal.desktop')
            (system/'terminal.desktop').write_text('[Desktop Entry]\nType=Application\nName=Changed\nExec=other\n')
            with self.assertRaisesRegex(RuntimeError,'changed'):registry.validate_launcher('desktop:terminal.desktop')

    def test_ambiguous_names_require_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ('one','two'):(root/(name+'.desktop')).write_text('[Desktop Entry]\nType=Application\nName=Editor\nExec=editor\n')
            registry=registry_module.AppRegistry(project=root,home=root/'home',system_dirs=[root]);registry.scan()
            with self.assertRaises(ValueError):registry.resolve('Editor')


class PaintFixtureTests(unittest.TestCase):
    def test_saved_image_verification_requires_the_actual_outline(self):
        width,height=360,240;pixels=bytearray(b'\xff'*width*height*3)
        with self.assertRaisesRegex(RuntimeError,'empty'):paint_module.verify_house(scene.Pixels(width,height,bytes(pixels)))
        points=scene.normalized_points((0,0,width,height),paint_module.HOUSE)
        for (ax,ay),(bx,by) in zip(points,points[1:]):
            steps=max(abs(bx-ax),abs(by-ay))
            for i in range(steps+1):
                x=round(ax+(bx-ax)*i/steps);y=round(ay+(by-ay)*i/steps)
                pixels[(y*width+x)*3:(y*width+x+1)*3]=b'\0\0\0'
        result=paint_module.verify_house(scene.Pixels(width,height,bytes(pixels)))
        self.assertEqual(result['path_sample_coverage'],1.)
        with self.assertRaisesRegex(RuntimeError,'overfilled'):paint_module.verify_house(scene.Pixels(width,height,b'\0'*width*height*3))
        pixels=bytearray(b'\xff'*width*height*3)
        pixels[:600]=b'\0'*600
        with self.assertRaisesRegex(RuntimeError,'outline'):paint_module.verify_house(scene.Pixels(width,height,bytes(pixels)))

    def test_blank_fixture_contains_only_white_pixels_and_has_bounded_dimensions(self):
        import struct,zlib
        png=launch_paint_module.blank_png();self.assertEqual(png[:8],b'\x89PNG\r\n\x1a\n')
        self.assertEqual(struct.unpack('>II',png[16:24]),(360,240))
        position=8;compressed=b''
        while position<len(png):
            size=struct.unpack('>I',png[position:position+4])[0]
            if png[position+4:position+8]==b'IDAT':compressed+=png[position+8:position+8+size]
            position+=12+size
        self.assertEqual(zlib.decompress(compressed),(b'\0'+b'\xff'*360*3)*240)
        with self.assertRaises(ValueError):launch_paint_module.blank_png(10000,240)


if __name__=='__main__':unittest.main()
