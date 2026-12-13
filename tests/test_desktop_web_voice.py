"""Browser voice adapter: fixed model, local HTTP boundaries and credential privacy."""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control/web-voice'
spec=importlib.util.spec_from_file_location('desktop_web_voice_server',ROOT/'serve.py')
web=importlib.util.module_from_spec(spec);spec.loader.exec_module(web)
OFFER='v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n'
ANSWER={'session':{'id':'opaque-test-session'},'transport':{'type':'webrtc','sdp':'v=0\r\nanswer'}}


class Opener:
    def __init__(self,error=None,value=None):self.error=error;self.value=value or ANSWER;self.requests=[]
    def open(self,request,timeout):
        self.requests.append((request,timeout))
        if self.error:raise self.error
        return io.BytesIO(json.dumps(self.value).encode())


class VoiceServerTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.key_file=Path(self.folder.name)/'private.env.local'
        self.key_file.write_text('OPENAI_API_KEY=private-fixture-not-a-real-key\n');self.key_file.chmod(0o600)
        self.calls=[]
        def create(sdp,key):self.calls.append((sdp,key));return ANSWER
        self.app=web.App(self.key_file,create=create)
        self.server=web.ThreadingHTTPServer(('127.0.0.1',0),web.handler(self.app));self.server.daemon_threads=True
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.origin=f'http://127.0.0.1:{self.server.server_port}'
    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join();self.folder.cleanup()
    def request(self,path='/',value=None,headers=None):
        data=json.dumps(value).encode() if value is not None else None
        request=urllib.request.Request(self.origin+path,data=data,headers=headers or ({'Origin':self.origin,'Content-Type':'application/json'} if data else {}))
        try:response=urllib.request.urlopen(request,timeout=3)
        except urllib.error.HTTPError as error:response=error
        with response:return response.status,response.read()
    def body(self,request_id='a'*32):return {'csrf':self.app.csrf,'request_id':request_id,'sdp':OFFER}

    def test_page_and_health_do_not_start_paid_sessions_or_expose_key(self):
        status,html=self.request();self.assertEqual(status,200)
        self.assertIn(b'live-adapter.js',html);self.assertNotIn(b'private-fixture-not-a-real-key',html)
        status,raw=self.request('/api/status');value=json.loads(raw)
        self.assertTrue(value['key_ready']);self.assertFalse(value['canvas_tools']);self.assertEqual(value['model'],'gpt-live-1')
        self.assertEqual(self.calls,[]);self.assertNotIn(b'private-fixture-not-a-real-key',raw)

    def test_fixed_conversation_only_webrtc_config_reuses_personality(self):
        config=web.session_config();self.assertEqual(config['model'],'gpt-live-1')
        self.assertEqual(config['delegation'],{'type':'client'});self.assertEqual(config['audio'],{'output':{'voice':'marin'}})
        self.assertIn('The Other You',config['instructions']);self.assertIn('browser voice test',config['instructions'])
        self.assertNotIn('response.create',config['client']['data_channel']['allowed_client_events'])

    def test_valid_local_session_is_created_once_and_only_owned_lease_released(self):
        status,raw=self.request('/api/session',self.body());self.assertEqual(status,201);self.assertEqual(json.loads(raw),ANSWER)
        self.assertEqual(len(self.calls),1)
        status,_=self.request('/api/session',self.body('b'*32));self.assertEqual(status,502);self.assertEqual(len(self.calls),1)
        self.request('/api/release',{'csrf':self.app.csrf,'request_id':'b'*32});self.assertIsNotNone(self.app.active)
        self.request('/api/release',{'csrf':self.app.csrf,'request_id':'a'*32});self.assertIsNone(self.app.active)

    def test_foreign_origin_missing_nonce_and_form_post_are_denied_before_creation(self):
        for value,headers,expected in (
            (self.body(),{'Origin':'https://unrelated.example','Content-Type':'application/json'},403),
            ({**self.body(),'csrf':'wrong'},{'Origin':self.origin,'Content-Type':'application/json'},403),
            (self.body(),{'Origin':self.origin,'Content-Type':'text/plain'},415)):
            status,_=self.request('/api/session',value,headers);self.assertEqual(status,expected)
        self.assertEqual(self.calls,[])

    def test_extra_fields_and_non_sdp_input_are_refused(self):
        for value in ({**self.body(),'model':'other-model'},{**self.body(),'sdp':'not an SDP offer'},
                      {**self.body(),'request_id':'foreign-id'}):
            status,_=self.request('/api/session',value);self.assertEqual(status,400)
        self.assertEqual(self.calls,[])

    def test_bad_key_mode_reports_unavailable_without_provider_request(self):
        self.key_file.chmod(0o644)
        status,raw=self.request('/api/status');self.assertFalse(json.loads(raw)['key_ready'])
        status,raw=self.request('/api/session',self.body());self.assertEqual(status,503);self.assertEqual(self.calls,[])
        self.assertNotIn(b'private-fixture-not-a-real-key',raw)

    def test_unlisted_paths_never_serve_source_or_credentials(self):
        for path in ('/serve.py','/../private.env.local','/assets/SOURCE.json'):
            status,_=self.request(path);self.assertEqual(status,404)

    def test_origin_host_check_blocks_rebinding(self):
        status,_=self.request(headers={'Host':'unrelated.example'});self.assertEqual(status,403);self.assertEqual(self.calls,[])


class ProviderTests(unittest.TestCase):
    def test_request_keeps_key_in_authorization_header_and_strips_extra_response_fields(self):
        fake=Opener(value={**ANSWER,'untrusted_extra':'not forwarded'})
        result=web.create_remote(OFFER,'fixture-private-key',fake)
        self.assertEqual(result,ANSWER);request,timeout=fake.requests[0]
        self.assertEqual(request.full_url,web.ENDPOINT);self.assertEqual(timeout,25)
        self.assertNotIn('fixture-private-key',request.data.decode())
        self.assertEqual(json.loads(request.data)['transport'],{'type':'webrtc','sdp':OFFER})

    def test_provider_error_never_echoes_body_or_retries(self):
        error=urllib.error.HTTPError(web.ENDPOINT,403,'PRIVATE_TEST_MARKER',{},io.BytesIO(b'PRIVATE_TEST_MARKER'))
        fake=Opener(error=error)
        with self.assertRaises(web.AdapterError) as context:web.create_remote(OFFER,'PRIVATE_TEST_MARKER',fake)
        self.assertNotIn('PRIVATE_TEST_MARKER',str(context.exception));self.assertEqual(len(fake.requests),1)

    def test_redirect_is_refused(self):
        with self.assertRaises(web.AdapterError):web.NoRedirect().redirect_request(None,None,None,None,None,None)

    def test_release_during_creation_does_not_admit_another_creation(self):
        began=threading.Event();finish=threading.Event()
        def create(*_):began.set();finish.wait(3);return ANSWER
        clock=[10.];app=web.App(Path('/unused'),create=create,clock=lambda:clock[0])
        original=web.credentials.load_key;web.credentials.load_key=lambda _:'fixture-private-key'
        try:
            thread=threading.Thread(target=lambda:app.start('a'*32,OFFER));thread.start();self.assertTrue(began.wait(2))
            app.release('a'*32)
            with self.assertRaises(web.AdapterError):app.start('b'*32,OFFER)
            finish.set();thread.join();self.assertEqual(app.active['until'],40.)
        finally:web.credentials.load_key=original;finish.set()


if __name__=='__main__':unittest.main()
