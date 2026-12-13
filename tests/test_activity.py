"""Production model/host progress is metadata-only, bounded and snapshot-safe."""
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'packages/session/src'),str(ROOT/'packages/device/src')]
from torque.activity import Activity,model_event


class ActivityTests(unittest.TestCase):
    def test_model_normalization_omits_content_errors_and_arbitrary_payloads(self):
        event={'type':'model.start','executionId':'run','data':{'modelCallId':1,'messageCount':3,
            'messages':['fixture-private'],'toolsJson':'fixture-private','instructions':['fixture-private']}}
        normalized=model_event(event,'known/model')
        self.assertNotIn('fixture-private',str(normalized))
        self.assertEqual(normalized['detail'],'3 context messages')
        event={'type':'model.end','executionId':'run','data':{'modelCallId':1,'error':'fixture-private',
            'output':'fixture-private','usage':{'inputTokens':42,'outputTokens':7,'reasoningTokens':5}}}
        normalized=model_event(event,'known/model')
        self.assertEqual(normalized['status'],'failure')
        self.assertEqual(normalized['detail'],'42 in / 7 out tokens')
        self.assertNotIn('fixture-private',str(normalized))
        self.assertIsNone(model_event({'type':'unrecognized','data':{}},'model'))

    def test_snapshot_uses_elapsed_time_and_does_not_replay_starts(self):
        now=[10.];server=Activity(lambda:now[0])
        server.update({'id':'model','phase':'start','kind':'model','label':'Waiting'})
        now[0]=14.;snapshot=server.snapshot('turn','epoch')
        client=Activity(lambda:100.)
        client.restore(snapshot)
        self.assertEqual(client.rows['model'].started,96.)
        client.restore(snapshot)
        self.assertEqual(len(client.rows),1)
        server.finish('cancelled');client.restore(server.snapshot('turn','epoch'))
        self.assertTrue(client.closed);self.assertIn('cancelled',client.text())

    def test_approval_overlap_bounds_duplicates_and_late_events(self):
        activity=Activity(lambda:5.)
        activity.update({'id':'read','phase':'start','kind':'tool','label':'read_file'})
        activity.update({'id':'write','phase':'start','kind':'tool','label':'write_file'})
        activity.update({'id':'write','phase':'update','kind':'approval','detail':'Waiting for approval'})
        self.assertIn('? write_file',activity.text())
        activity.update({'id':'read','phase':'end','status':'success','detail':'8 bytes'})
        self.assertEqual(activity.rows['write'].status,'active')
        activity.update({'id':'write','phase':'end','status':'failure','detail':'Not approved'})
        activity.update({'id':'write','phase':'end','status':'success'})
        self.assertEqual(activity.rows['write'].status,'failure')
        activity.finish('failure');activity.update({'id':'late','phase':'start','label':'Late'})
        self.assertNotIn('late',activity.rows)
        other=Activity()
        for index in range(100):other.update({'id':str(index),'phase':'start','label':'Test'})
        self.assertEqual(len(other.rows),16)
