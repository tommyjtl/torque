"""Local-only GPT-Live 1 WebRTC adapter for the existing browser canvas UI."""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import re
import secrets
import threading
import time
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parent
PROJECT=ROOT.parent
VOICE=PROJECT.parent/'live-voice-orb-2026-11-06'
MODEL='gpt-live-1'
ENDPOINT='https://api.openai.com/v1/live/sessions'
SECONDS=300


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result


credentials=module('torque_web_live_credentials',VOICE/'credentials.py')
personality=module('torque_web_live_personality',VOICE/'personality.py')


class AdapterError(RuntimeError):pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*_args,**_kwargs):raise AdapterError('OpenAI redirected the request; credentials were not forwarded.')


def session_config():
    instructions,_=personality.load_instructions('live',automatic=True)
    instructions=instructions.replace('You are a conversational AI in a voice app on an Arduino UNO Q.',
        'You are Torque in a local browser voice test. The browser canvas is manual; you have no drawing or desktop tools.')
    return {'model':MODEL,'instructions':instructions,'delegation':{'type':'client'},
            'audio':{'output':{'voice':'marin'}},
            'client':{'data_channel':{'allowed_client_events':[
                'session.close','session.input_audio.mute','session.input_audio.unmute',
                'session.commentary.append','session.thinking.append']}}}


def create_remote(sdp,key,opener=None):
    payload={'session':session_config(),'transport':{'type':'webrtc','sdp':sdp}}
    request=urllib.request.Request(ENDPOINT,data=json.dumps(payload).encode(),method='POST',
        headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    try:
        with (opener or urllib.request.build_opener(NoRedirect())).open(request,timeout=25) as response:
            raw=response.read(1024*1024+1)
        if len(raw)>1024*1024:raise AdapterError('OpenAI session response was too large.')
        value=json.loads(raw);identity=value['session']['id'];answer=value['transport']['sdp']
        if (not isinstance(identity,str) or not 1<=len(identity)<=256 or not identity.isprintable()
            or value['transport']['type']!='webrtc' or not isinstance(answer,str)
            or not answer.startswith('v=0') or len(answer)>65536 or key in identity or key in answer):
            raise AdapterError('OpenAI returned an invalid session answer.')
        return {'session':{'id':identity},'transport':{'type':'webrtc','sdp':answer}}
    except urllib.error.HTTPError as error:
        code=error.code;error.close()
        raise AdapterError(f'OpenAI session creation failed (HTTP {code}). No automatic retry was made.') from None
    except (urllib.error.URLError,TimeoutError,OSError):
        raise AdapterError('OpenAI could not be reached. Tap the dots to try again.') from None
    except (KeyError,ValueError,TypeError,UnicodeError):
        raise AdapterError('OpenAI returned an invalid session response.') from None


class App:
    def __init__(self,key_file,*,create=create_remote,clock=time.monotonic):
        self.key_file=Path(key_file);self.create=create;self.clock=clock
        self.csrf=secrets.token_urlsafe(32);self.lock=threading.Lock();self.active=None

    def status(self):
        try:credentials.load_key(self.key_file);ready=True
        except credentials.CredentialError:ready=False
        return {'model':MODEL,'key_ready':ready,'session_limit_seconds':SECONDS,'canvas_tools':False}

    def start(self,request_id,sdp):
        with self.lock:
            if self.active and self.clock()<self.active['until']:
                raise AdapterError('A conversation is already connecting or active. End it before starting another.')
            self.active={'id':request_id,'until':self.clock()+SECONDS+45,'creating':True,'released':False}
        try:
            key=credentials.load_key(self.key_file)
            result=self.create(sdp,key)
            with self.lock:
                if self.active and self.active['id']==request_id:
                    self.active['creating']=False
                    # A lost page cannot acknowledge the late SDP answer. Keep
                    # a short admission guard; do not retry a session creation.
                    if self.active['released']:self.active['until']=self.clock()+30
            return result
        except BaseException:
            with self.lock:
                if self.active and self.active['id']==request_id:self.active=None
            raise

    def release(self,request_id):
        with self.lock:
            if not self.active or self.active['id']!=request_id:return
            if self.active['creating']:self.active['released']=True
            else:self.active=None

    def live_html(self):
        fragment=(PROJECT/'ui-preview/torque-desktop-overlay.html').read_text()
        config=json.dumps({'csrf':self.csrf,'seconds':SECONDS,'greeting':personality.GREETING}).replace('<','\\u003c')
        return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Torque · Live voice</title>
<style>:root{{color-scheme:light dark}}body{{margin:0;padding:16px;background:light-dark(#fff,#181818)}}
#torque-overlay-preview[data-live="true"] .tp-preview-mode,
#torque-overlay-preview[data-live="true"] .tp-preview-state{{display:none}}
#torque-overlay-preview[data-live="true"] .tp-copy{{max-height:260px;overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin}}
</style><script>window.TORQUE_WEB_CONFIG={config};</script>
<script src="/icons.js"></script><script src="/live-adapter.js"></script></head>
<body>{fragment}</body></html>'''.encode()


def handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass  # No request bodies, SDP or caption logs.
        def host_ok(self):
            return self.headers.get('Host') in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}')
        def reply(self,status,value,content_type='application/json'):
            raw=json.dumps(value).encode() if isinstance(value,dict) else value
            self.send_response(status);self.send_header('Content-Type',content_type)
            self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Permissions-Policy','microphone=(self), camera=(), display-capture=()')
            self.send_header('X-Frame-Options','DENY')
            if content_type.startswith('text/html') and self.path in ('/','/live'):
                self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; font-src data:; img-src 'self' data:; connect-src 'self'; media-src 'self' blob: mediastream:; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            try:self.wfile.write(raw)
            except (BrokenPipeError,ConnectionResetError):pass

        def do_GET(self):
            if not self.host_ok():return self.reply(403,{'error':'Unexpected host.'})
            if self.path in ('/','/live'):return self.reply(200,app.live_html(),'text/html; charset=utf-8')
            if self.path=='/preview':return self.reply(200,(PROJECT/'ui-preview/index.html').read_bytes(),'text/html; charset=utf-8')
            if self.path=='/live-adapter.js':return self.reply(200,(ROOT/'live-adapter.js').read_bytes(),'text/javascript; charset=utf-8')
            if self.path=='/icons.js':return self.reply(200,(ROOT/'assets/lucide.js').read_bytes(),'text/javascript; charset=utf-8')
            if self.path=='/api/status':return self.reply(200,app.status())
            self.reply(404,{'error':'Not found.'})

        def do_POST(self):
            if not self.host_ok() or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):
                return self.reply(403,{'error':'Unexpected request origin.'})
            if self.path not in ('/api/session','/api/release'):return self.reply(404,{'error':'Not found.'})
            if self.headers.get_content_type()!='application/json':return self.reply(415,{'error':'Expected JSON.'})
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=65536:return self.reply(413,{'error':'Request exceeds the limit.'})
                value=json.loads(self.rfile.read(length))
                if not isinstance(value,dict) or not isinstance(value.get('csrf'),str) or not hmac.compare_digest(value['csrf'],app.csrf):
                    return self.reply(403,{'error':'Invalid request token.'})
                request_id=value.get('request_id','')
                if not isinstance(request_id,str) or not re.fullmatch('[a-f0-9-]{32,36}',request_id):raise ValueError
                if self.path=='/api/release':
                    if set(value)!={'csrf','request_id'}:raise ValueError
                    app.release(request_id);return self.reply(200,{'released':True})
                if set(value)!={'csrf','request_id','sdp'}:raise ValueError
                sdp=value['sdp']
                if not isinstance(sdp,str) or not sdp.startswith('v=0') or len(sdp)>60000 or 'm=audio' not in sdp or 'm=application' not in sdp:raise ValueError
                return self.reply(201,app.start(request_id,sdp))
            except (ValueError,TypeError,UnicodeError):return self.reply(400,{'error':'Invalid session request.'})
            except credentials.CredentialError as error:return self.reply(503,{'error':str(error)})
            except AdapterError as error:return self.reply(502,{'error':str(error)})

    return Handler


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8875)
    parser.add_argument('--key-file',type=Path,default=Path.home()/'.config/torque/openai-live.env.local')
    args=parser.parse_args()
    if not 1024<=args.port<=65535:parser.error('Use an unprivileged local port.')
    app=App(args.key_file);server=ThreadingHTTPServer(('127.0.0.1',args.port),handler(app))
    server.daemon_threads=True
    print(f'Live voice: http://127.0.0.1:{args.port}/ · microphone/session starts only on a tap',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()


if __name__=='__main__':main()
