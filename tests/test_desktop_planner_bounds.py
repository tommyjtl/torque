"""Circle proposal failures remain pre-dispatch and expose useful safe feedback."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'packages/device/src'),str(ROOT/'packages/session/src'),str(ROOT/'projects/desktop-control')]
from desktop_plan import parse,choose,InvalidDecision,available_tools
from torque.desktop_contract import proposal,SCHEMAS
from window_capture import png


def response(args,reason='tool_calls'):
    return {'choices':[{'finish_reason':reason,'message':{'tool_calls':[
        {'function':{'name':'draw_path','arguments':args if isinstance(args,str) else json.dumps(args)}}]}}]}


class PlannerBoundsTests(unittest.TestCase):
    def test_output_budget_never_dispatches_partial_coordinates(self):
        with self.assertRaises(InvalidDecision) as raised:parse(response('{"points":[','length'))
        error=raised.exception
        self.assertEqual(error.code,'output_limit');self.assertEqual(error.tool,'draw_path')
        self.assertFalse(error.feedback()['dispatched']);self.assertIn('32',error.feedback()['instruction'])

    def test_invalid_path_reports_field_without_returning_coordinates(self):
        args={'points':[[.5,.5],[.6,.6]],'region':'page','duration':1}
        for change,field in [({'points':[[.5,.5]]*65},'points'),({'region':'canvas'},'region'),({'duration':9},'duration')]:
            with self.assertRaises(InvalidDecision) as raised:parse(response({**args,**change}))
            feedback=raised.exception.feedback();self.assertEqual(feedback['parameter'],field)
            self.assertNotIn('0.5',json.dumps(feedback));self.assertFalse(feedback['dispatched'])

    def test_planner_budget_is_smaller_without_changing_the_execution_contract(self):
        raw=png(1,1,b'\xff\xff\xff')
        state={'image_base64':base64.b64encode(raw).decode(),'image_sha256':hashlib.sha256(raw).hexdigest(),
               'observation_id':'a'*32,'window':{'wm_class':'rgbpaint'}}
        tool=next(t for t in available_tools(state) if t['function']['name']=='draw_path')
        self.assertEqual(tool['function']['parameters']['properties']['points']['maxItems'],32)
        self.assertEqual(SCHEMAS['draw_path']['properties']['points']['maxItems'],64)
        args={'points':[[.5,.5]]*33,'duration':1,'region':'capture'}
        proposal('draw_path',args)  # Existing executor clients retain their 64-point contract.
        class Reply:
            status=200
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def read(self,_):return json.dumps(response(args)).encode()
        class Opener:
            def open(self,*args,**kwargs):return Reply()
        with self.assertRaises(InvalidDecision) as raised:choose({},state,[],'fixture',opener=Opener())
        self.assertEqual(raised.exception.parameter,'points')


if __name__=='__main__':unittest.main()
