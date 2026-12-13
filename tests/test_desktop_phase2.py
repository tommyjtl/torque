"""Untrusted planner output, narrow grants, saved pixels and credential boundaries."""
import base64
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control'
if not (ROOT/'task_policy.py').is_file():ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
try:
    policy=importlib.import_module('task_policy');planner_module=importlib.import_module('planner')
    scene=importlib.import_module('scene');worker_module=importlib.import_module('model_worker')
    trial_module=importlib.import_module('model_trial')
finally:sys.path.pop(0)

POINTS=[[.5,.15],[.82,.85],[.18,.85],[.5,.15]]


def proposal(kind,**values):
    value={'observation_id':'a'*32,'kind':kind,'app_id':None,'points':None,'duration':None,'note':'Test action'}
    value.update(values)
    if kind=='launch_app':value['app_id']=values.get('app_id','project:rgbpaint')
    if kind=='draw_path':value.update(points=values.get('points',POINTS),duration=values.get('duration',1.5))
    return value


def response(value=None):
    value=value or proposal('abort');kind=value['kind']
    fields=planner_module.tool_schema(kind)['properties']
    arguments={k:v for k,v in value.items() if k!='kind' and (k in fields or k not in ('app_id','points','duration') or v is not None)}
    return {'choices':[{'finish_reason':'tool_calls','message':{'tool_calls':[{'type':'function','function':{
        'name':kind,'arguments':json.dumps(arguments)}}]}}],
        'usage':{'prompt_tokens':100,'completion_tokens':50,'total_tokens':150}}


class Opener:
    def __init__(self,value=None,error=None):self.value=value or response();self.error=error;self.calls=[]
    def open(self,request,timeout):
        self.calls.append((request,timeout))
        if self.error:raise self.error
        return io.BytesIO(json.dumps(self.value).encode())


class PolicyTests(unittest.TestCase):
    def test_default_denial_and_no_worker_launch_without_execute(self):
        with self.assertRaises(PermissionError):policy.PaintTaskPolicy().check(proposal('launch_app'))
        with patch.object(worker_module,'torque_idle') as preflight:
            with self.assertRaises(PermissionError):worker_module.PaintWorker().__enter__()
            preflight.assert_not_called()

    def test_only_the_authorized_sequence_and_saved_finish_are_permitted(self):
        grant=policy.PaintTaskPolicy(True)
        for kind in ('select_paint','draw_path','save_document','finish'):
            with self.assertRaises(PermissionError):grant.check(proposal(kind))
        for kind in ('launch_app','select_paint','draw_path','save_document','finish'):
            value=proposal(kind);grant.check(value);grant.commit(value)
        with self.assertRaises(PermissionError):grant.check(proposal('launch_app'))
        with self.assertRaises(PermissionError):grant.check(proposal('abort'))

    def test_shell_other_apps_extra_fields_and_arbitrary_paths_are_denied(self):
        for value in (proposal('shell'),proposal('launch_app',app_id='desktop:terminal.desktop'),
                      {**proposal('abort'),'command':'rm -rf x'},proposal('save_document',app_id='/tmp/user-file')):
            with self.assertRaises((ValueError,PermissionError)):policy.decision(value)

    def test_bounds_nonfinite_and_boolean_coordinates_are_denied(self):
        for points in ([[.5,.1],[1.,.8],[.2,.8],[.5,.1]],
                       [[True,.1],[.8,.8],[.2,.8],[True,.1]],
                       [[float('nan'),.1],[.8,.8],[.2,.8],[.5,.1]]):
            with self.assertRaises((ValueError,PermissionError)):policy.decision(proposal('draw_path',points=points))
        for duration in (True,float('nan'),.01,4.):
            with self.assertRaises(ValueError):policy.decision(proposal('draw_path',duration=duration))

    def test_degenerate_unclosed_and_replayed_strokes_are_denied(self):
        grant=policy.PaintTaskPolicy(True)
        for kind in ('launch_app','select_paint'):value=proposal(kind);grant.check(value);grant.commit(value)
        for points in ([[.2,.2],[.5,.5],[.8,.8],[.2,.2]],POINTS[:-1]+[[.6,.2]]):
            with self.assertRaises(ValueError):grant.check(proposal('draw_path',points=points))
        value=proposal('draw_path');grant.check(value);grant.commit(value)
        with self.assertRaises(PermissionError):grant.check(value)
        with self.assertRaises(PermissionError):grant.check(proposal('finish'))

    def test_observation_mismatch_stops_before_any_launch(self):
        worker=worker_module.PaintWorker(True);worker.current={'observation_id':'b'*32}
        with patch.object(worker_module,'launch') as launch:
            with self.assertRaises(worker_module.StaleObservation):worker.act(proposal('launch_app'))
            launch.assert_not_called()


class PlannerTests(unittest.TestCase):
    def test_payload_contains_only_bounded_image_and_selected_metadata(self):
        image=b'\x89PNG\r\n\x1a\nfixture';encoded=base64.b64encode(image).decode()
        state={'observation_id':'a'*32,'image_base64':encoded,'image_sha256':hashlib.sha256(image).hexdigest()}
        fake=Opener();planner=planner_module.Planner('private-fixture-key',opener=fake,max_calls=1)
        self.assertEqual(planner.choose('Draw a triangle',state,[])['kind'],'abort')
        request,timeout=fake.calls[0];body=json.loads(request.data)
        self.assertNotIn('private-fixture-key',request.data.decode());self.assertEqual(timeout,25.)
        content=body['messages'][1]['content'];self.assertNotIn('image_base64',content[0]['text'])
        self.assertEqual(content[1]['image_url']['url'],'data:image/png;base64,'+encoded)
        self.assertEqual(planner.metrics[0]['usage']['total_tokens'],150)
        with self.assertRaises(planner_module.PlannerError):planner.choose('Draw a triangle',state,[])
        self.assertEqual(len(fake.calls),1)

    def test_provider_failure_is_not_retried_and_never_echoes_body_or_key(self):
        error=urllib.error.HTTPError('https://api.modular.com/v1/chat/completions',403,'PRIVATE_TEST_MARKER',{},io.BytesIO(b'PRIVATE_TEST_MARKER'))
        fake=Opener(error=error);planner=planner_module.Planner('PRIVATE_TEST_MARKER',opener=fake)
        with self.assertRaises(planner_module.PlannerError) as captured:planner.choose('Draw',{'observation_id':'a'*32},[])
        self.assertNotIn('PRIVATE_TEST_MARKER',str(captured.exception));self.assertIn('403',str(captured.exception))
        self.assertEqual(len(fake.calls),1);self.assertEqual(planner.calls,1)

    def test_invalid_tool_calls_extra_calls_and_duplicate_json_fields_are_refused(self):
        good=response()
        variants=[{'choices':[]},response(proposal('shell')),response({**proposal('abort'),'permissions':'full'})]
        duplicate=response();duplicate['choices'][0]['message']['tool_calls'][0]['function']['arguments']='{"kind":"abort","kind":"launch_app"}'
        variants.append(duplicate)
        two=response();two['choices'][0]['message']['tool_calls']*=2;variants.append(two)
        wrong=response();wrong['choices'][0]['message']['tool_calls'][0]['function']['name']='run_shell';variants.append(wrong)
        for value in variants:
            with self.assertRaises(planner_module.PlannerError):planner_module.parse_response(value)
        self.assertEqual(planner_module.parse_response(good)['kind'],'abort')

    def test_action_specific_arguments_are_canonicalized_without_inferring_actions(self):
        value={'observation_id':'a'*32,'kind':'abort','note':'Stop'}
        parsed=planner_module.parse_response(response(value));self.assertIsNone(parsed['points'])
        with self.assertRaises(planner_module.PlannerError):planner_module.parse_response(response({**value,'kind':'draw_path'}))
        with self.assertRaises(planner_module.PlannerError):planner_module.parse_response(response({'kind':'abort','note':'Stop'}))
        value=response();value['choices'][0]['message']['tool_calls'][0]['function']['arguments']=json.dumps({
            'observation_id':'a'*32,'note':'Stop','points':[]})
        with self.assertRaises(planner_module.PlannerError):planner_module.parse_response(value)

    def test_stop_with_one_complete_tool_call_is_accepted_but_truncation_is_not(self):
        value=response();value['choices'][0]['finish_reason']='stop'
        self.assertEqual(planner_module.parse_response(value)['kind'],'abort')
        value['choices'][0]['finish_reason']='length'
        with self.assertRaises(planner_module.PlannerError):planner_module.parse_response(value)

    def test_corrupt_image_and_invalid_budgets_do_not_reach_provider(self):
        fake=Opener();planner=planner_module.Planner('fixture',opener=fake)
        with self.assertRaises(ValueError):planner.choose('Draw',{'image_base64':base64.b64encode(b'bad').decode()},[])
        self.assertEqual(fake.calls,[])
        for count in (0,9,True):
            with self.assertRaises(ValueError):planner_module.Planner('fixture',max_calls=count)

    def test_credentials_require_owner_only_file_and_never_allow_other_assignments(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'private.env.local';path.write_text('MODULAR_API_KEY=private-fixture-key\n');path.chmod(0o600)
            self.assertEqual(planner_module.credential(path),'private-fixture-key')
            link=Path(folder)/'link';link.symlink_to(path)
            with self.assertRaises(OSError):planner_module.credential(link)
            path.chmod(0o644)
            with self.assertRaises(planner_module.PlannerError):planner_module.credential(path)
            path.chmod(0o600);path.write_text('OTHER=private-fixture-key\n')
            with self.assertRaises(planner_module.PlannerError):planner_module.credential(path)

    def test_transport_child_has_no_provider_environment_credentials(self):
        process=__import__('unittest.mock',fromlist=['Mock']).Mock();process.poll.return_value=0
        with patch.dict(os.environ,{'MODULAR_API_KEY':'PRIVATE_TEST_MARKER','OPENAI_API_KEY':'PRIVATE_TEST_MARKER'}),patch.object(trial_module.subprocess,'Popen',return_value=process) as spawn:
            with trial_module.Transport():pass
            args=spawn.call_args
            self.assertNotIn('PRIVATE_TEST_MARKER',json.dumps(args.args));self.assertNotIn('PRIVATE_TEST_MARKER',json.dumps(args.kwargs['env']))
            self.assertIn('--execute',args.args[0][-1])


class PixelVerificationTests(unittest.TestCase):
    def test_save_verification_checks_ink_precision_and_coverage(self):
        width,height=360,240;pixels=bytearray(b'\xff'*width*height*3)
        with self.assertRaisesRegex(RuntimeError,'empty'):policy.verify_triangle(scene.Pixels(width,height,bytes(pixels)),POINTS)
        points=scene.normalized_points((0,0,width,height),POINTS)
        for (ax,ay),(bx,by) in zip(points,points[1:]):
            steps=max(abs(ax-bx),abs(ay-by))
            for i in range(steps+1):
                x=round(ax+(bx-ax)*i/steps);y=round(ay+(by-ay)*i/steps)
                pixels[(y*width+x)*3:(y*width+x+1)*3]=b'\0\0\0'
        result=policy.verify_triangle(scene.Pixels(width,height,bytes(pixels)),POINTS)
        self.assertEqual(result['path_coverage'],1.);self.assertEqual(result['ink_precision'],1.)
        pixels[:3000]=b'\0'*3000
        with self.assertRaisesRegex(RuntimeError,'match'):policy.verify_triangle(scene.Pixels(width,height,bytes(pixels)),POINTS)


if __name__=='__main__':unittest.main()
