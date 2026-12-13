"""Durable diagnostics retain timings and technical codes, never payloads."""
import json
from array import array
import base64
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control'
if not (ROOT/'session_journal.py').is_file():ROOT=next(p for p in Path(__file__).resolve().parents if (p/'session_journal.py').is_file())
sys.path.insert(0,str(ROOT))
from session_journal import SessionJournal,error_fields,reference,output_is_active

class SessionJournalTests(unittest.TestCase):
    def test_pcm_timing_ignores_silence_noise_and_malformed_packets(self):
        for sample,expected in ((0,False),(1,False),(100,True)):
            pcm=array('h',[sample]*240).tobytes()
            self.assertEqual(output_is_active(base64.b64encode(pcm).decode()),expected)
        for invalid in (None,'not base64',base64.b64encode(b'x').decode(),'A'*256004):self.assertFalse(output_is_active(invalid))
    def test_log_is_private_and_payload_fields_are_never_retained(self):
        with tempfile.TemporaryDirectory() as temporary:
            journal=SessionJournal(Path(temporary)/'logs',tools={'type_text'});journal.start()
            secret='sk-fixture-private-value-not-a-real-key'
            journal.record('tool_finish',tool='type_text',characters=len(secret),elapsed_ms=12.5,
                content=secret,message=secret,text=secret,transcript=secret,image_base64=secret,arguments={'text':secret},command_ref=reference(secret))
            journal.close();path=journal.path;raw=path.read_text();data=json.loads(raw)
            self.assertNotIn(secret,raw);self.assertEqual(data['characters'],len(secret));self.assertEqual(data['tool'],'type_text')
            self.assertEqual(path.stat().st_mode&0o777,0o600);self.assertTrue(journal.metadata()['closed'])
    def test_error_details_are_machine_fields_only(self):
        secret='sk-fixture-do-not-record'
        fields=error_fields({'error':{'code':'unknown_parameter','type':'invalid_request_error','param':'session.voice','message':secret,'client_event_id':secret}})
        self.assertEqual(fields,{'error_code':'unknown_parameter','error_type':'invalid_request_error','error_param':'session.voice'})
        self.assertEqual(error_fields({'error':{'code':secret,'type':secret,'param':'private.'+secret}}),{})
    def test_size_limit_is_visible_and_old_sessions_are_retained(self):
        with tempfile.TemporaryDirectory() as temporary:
            journal=SessionJournal(Path(temporary)/'logs',max_bytes=600);journal.start();old=journal.path
            for index in range(100):journal.record('planner_finish',call=index,elapsed_ms=1.)
            journal.close();self.assertLessEqual(old.stat().st_size,600);self.assertEqual(journal.metadata()['error'],'SizeLimit')
            journal.start();self.assertNotEqual(journal.path,old);self.assertTrue(old.exists());journal.close()
    def test_unsafe_directory_and_io_failure_do_not_crash_the_application(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);target=root/'target';target.mkdir();link=root/'logs';link.symlink_to(target,target_is_directory=True)
            journal=SessionJournal(link);journal.start();self.assertEqual(journal.metadata()['error'],'PermissionError');self.assertEqual(list(target.iterdir()),[])
            journal=SessionJournal(root/'real');journal.start()
            with patch('session_journal.os.write',side_effect=OSError('synthetic')):journal.record('planner_finish',call=1)
            self.assertEqual(journal.metadata()['error'],'OSError');journal.close()
    def test_invalid_types_and_nonfinite_values_are_discarded(self):
        with tempfile.TemporaryDirectory() as temporary:
            journal=SessionJournal(Path(temporary)/'logs');journal.start()
            journal.record('tool_finish',tool=[],elapsed_ms=float('nan'),request_bytes=True,content={'private':'payload'})
            journal.close();data=json.loads(journal.path.read_text())
            for key in ('tool','elapsed_ms','request_bytes','content'):self.assertNotIn(key,data)

if __name__=='__main__':unittest.main()
