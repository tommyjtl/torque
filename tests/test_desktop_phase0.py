"""Phase 0 path bounds and input-release checks without accessing a display."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control'
if not (ROOT/'backend.py').is_file():ROOT=Path(__file__).resolve().parents[1]
def load(name):
    spec=importlib.util.spec_from_file_location('desktop_phase0_'+name,ROOT/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
executor=load('x11_executor');backend=load('backend')


class DesktopPhase0Tests(unittest.TestCase):
    def fake(self):
        value=object.__new__(executor.X11);value.root=1;value.display=object();value.held=False;value.keys=[]
        value.geometry=lambda window:(0,0,640,480);value.active=lambda:2;value.buttons=lambda:0
        value.x=SimpleNamespace(XFlush=lambda _:None)
        buttons=[];motions=[]
        value.t=SimpleNamespace(XTestFakeButtonEvent=lambda _d,b,down,_delay:buttons.append(bool(down)) or 1)
        value.motion=lambda x,y:motions.append((x,y))
        return value,buttons,motions

    def test_path_is_local_bounded_and_keeps_endpoints(self):
        path=list(executor.interpolate([(10,20),(110,20),(110,120)],1))
        self.assertEqual(len(path),61);self.assertEqual(path[0],(0.,(10,20)))
        self.assertEqual(path[-1],(1.,(110,120)))
        self.assertTrue(all(10<=x<=110 and 20<=y<=120 for _,(x,y) in path))

    def test_invalid_path_or_duration_is_refused_before_input(self):
        for points,duration in (([(1,2)],1), ([(1,2),(1,2)],1), ([(1,2),(2,3)],6), ([(float('nan'),2),(2,3)],1)):
            with self.assertRaises(ValueError):list(executor.interpolate(points,duration))
        value,buttons,_=self.fake()
        with self.assertRaises(ValueError):value.draw(2,[(10,20),(641,20)],.05)
        self.assertEqual(buttons,[])

    def test_user_held_input_is_refused(self):
        value,buttons,_=self.fake();value.buttons=lambda:256
        with self.assertRaisesRegex(RuntimeError,'User is holding'):value.draw(2,[(10,20),(20,20)],.05)
        self.assertEqual(buttons,[])

    def test_focus_change_mid_stroke_releases_owned_button(self):
        value,buttons,_=self.fake();checks=iter((2,2,99));value.active=lambda:next(checks)
        with self.assertRaisesRegex(RuntimeError,'Focus changed'):value.draw(2,[(10,20),(20,20)],.05)
        self.assertEqual(buttons,[True,False]);self.assertFalse(value.held)

    def test_interrupted_motion_releases_owned_button(self):
        value,buttons,motions=self.fake()
        def motion(x,y):
            motions.append((x,y))
            if len(motions)>1:raise KeyboardInterrupt()
        value.motion=motion
        with self.assertRaises(KeyboardInterrupt):value.draw(2,[(10,20),(20,20)],.05)
        self.assertEqual(buttons,[True,False]);self.assertFalse(value.held)

    def test_observation_probe_cannot_invoke_an_input_or_shell_tool(self):
        probe=backend.Backend();probe.tools={'run_shell':{},'click':{}}
        for name in ('run_shell','click'):
            with self.assertRaises(ValueError):probe.call(name,{})

    def test_failed_chord_releases_owned_keys_in_reverse_order(self):
        value,_,_=self.fake();events=[]
        value.x.XStringToKeysym=lambda name:1 if name==b'Control_L' else 2
        value.x.XKeysymToKeycode=lambda _display,symbol:symbol+10
        def key(_display,code,down,_delay):
            events.append((code,bool(down)))
            return not(down and code==12)
        value.t.XTestFakeKeyEvent=key
        with self.assertRaisesRegex(RuntimeError,'key was refused'):value.hotkey(2,['Control_L','s'])
        self.assertEqual(events,[(11,True),(12,True),(12,False),(11,False)])
        self.assertEqual(value.keys,[])


if __name__=='__main__':unittest.main()
