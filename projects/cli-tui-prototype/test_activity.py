"""Progress is bounded metadata; reads cannot escape the opted-in workspace."""
from pathlib import Path
import tempfile
import unittest

from activity import Activity
from workspace_tools import Workspace


class ActivityTests(unittest.TestCase):
    def test_overlap_duplicate_end_and_late_events_do_not_invent_success(self):
        now=[0.];activity=Activity(lambda:now[0])
        activity.update({'id':'model','phase':'start','kind':'model','label':'Model request'})
        activity.update({'id':'tool','phase':'start','kind':'tool','label':'read_file · README.md'})
        now[0]=2
        activity.update({'id':'model','phase':'end','status':'success','detail':'12 out tokens'})
        self.assertIn('✓ Model request',activity.text())
        self.assertEqual(activity.rows['tool'].status,'active')
        activity.update({'id':'tool','phase':'end','status':'failure','detail':'Blocked'})
        activity.update({'id':'tool','phase':'end','status':'success'})
        self.assertIn('✗ read_file',activity.text())
        activity.finish('failure')
        activity.update({'id':'late','phase':'start','label':'Must not appear'})
        self.assertNotIn('late',activity.rows)

    def test_bounds_control_sanitization_and_ignoring_arbitrary_content(self):
        activity=Activity(lambda:20.)
        for index in range(50):
            activity.update({'id':str(index),'phase':'start','label':'Read\x1b\nfile',
                             'arguments':{'secret':'fixture-secret'},'content':'fixture-secret'})
        self.assertLessEqual(len(activity.rows),16)
        self.assertNotIn('fixture-secret',activity.text())
        self.assertNotIn('\x1b',activity.text())


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'workspace';self.root.mkdir()
        self.workspace=Workspace(self.root)
        (self.root/'hello.py').write_text('print("Hello")\n')

    def test_actual_read_and_listing_return_bounded_summaries(self):
        path,relative=self.workspace.validate('read_file',{'path':'hello.py'})
        result,detail=self.workspace.execute('read_file',path,relative)
        self.assertEqual(result['content'],'print("Hello")\n');self.assertIn('bytes',detail)
        (self.root/'.env.local').write_text('fixture-secret')
        path,relative=self.workspace.validate('list_directory',{'path':'.'})
        result,_=self.workspace.execute('list_directory',path,relative)
        self.assertEqual([entry['name'] for entry in result['entries']],['hello.py'])

    def test_traversal_links_hidden_credentials_oversize_and_unknown_tools_are_blocked(self):
        (Path(self.temp.name)/'outside').write_text('fixture-secret')
        (self.root/'linked').symlink_to(Path(self.temp.name)/'outside')
        for name,arguments in [('read_file',{'path':path}) for path in
                ('../outside','linked','.env.local','foo.env.local','credentials/key','key.pem',str(Path(self.temp.name)/'outside'))]+[
                ('shell',{'path':'.'}),('write_file',{'path':'hello.py'}),('read_file',{'path':None})]:
            with self.subTest(name=name,arguments=arguments),self.assertRaises(ValueError):self.workspace.validate(name,arguments)
        (self.root/'large.txt').write_bytes(b'x'*32769)
        path,relative=self.workspace.validate('read_file',{'path':'large.txt'})
        with self.assertRaises(ValueError):self.workspace.execute('read_file',path,relative)


if __name__=='__main__':unittest.main()
