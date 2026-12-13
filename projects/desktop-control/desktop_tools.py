"""Standalone, scoped Linux desktop tools behind Torque permission leases."""
import base64
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import threading
import time
import uuid
from functools import wraps
from backend import Backend,ROOT,environment,content_json
from registry import AppRegistry
from desktop_runtime import DesktopSession,InputLease,WindowIdentity,process_identity,InputCancelled,StaleObservation
from x11_executor import X11
from window_capture import WindowCapture,png
from paint_documents import PaintDocuments,DesktopPreconditionError
from torque.desktop_authority import DesktopAuthority
from torque.desktop_contract import proposal,command,digest,READS
from desktop_backend import DesktopBackend,SEMANTIC_TOOLS
from launch_recipes import MAC_ID,mac_recipe,require_unused_port,descendants


class WindowGone(RuntimeError):pass

def timed_stage(key):
    def decorate(function):
        @wraps(function)
        def measured(self,*args,**kwargs):
            began=time.perf_counter()
            try:return function(self,*args,**kwargs)
            finally:self.last_metrics[key]=self.last_metrics.get(key,0.)+(time.perf_counter()-began)*1000
        return measured
    return decorate

def decode_frame(path):
    # Same installed Python 3.13 ABI as the GTK voice frontend; no package install.
    if sys.platform=='linux' and '/usr/lib/python3/dist-packages' not in sys.path:sys.path.append('/usr/lib/python3/dist-packages')
    from scene import decode
    return decode(path)

def private_write(path,data):
    temporary=path.with_name('.'+path.name+'-'+uuid.uuid4().hex)
    try:
        with os.fdopen(os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
    finally:temporary.unlink(missing_ok=True)

def reap_drawing(process,folder):
    code=process.wait()
    try:private_write(folder/'exit.json',json.dumps({'pid':process.pid,'return_code':code,
        'signal':-code if code<0 else None,'exited_at':time.time()}).encode())
    except OSError:pass

def launcher_arguments(path):
    import configparser
    parser=configparser.ConfigParser(interpolation=None);parser.read_string(Path(path).read_text())
    entry=parser['Desktop Entry'];parts=shlex.split(entry['Exec']);result=[]
    for part in parts:
        if part in ('%f','%F','%u','%U'):continue
        if part=='%c':result.append(entry['Name']);continue
        if part=='%k':result.append(str(path));continue
        if part=='%i':
            if entry.get('Icon'):result+=['--icon',entry['Icon']]
            continue
        part=part.replace('%%','\0')
        if '%' in part:raise RuntimeError('Unsupported launcher field code')
        result.append(part.replace('\0','%'))
    if not result:raise RuntimeError('Launcher has no application command')
    names={Path(value).name for value in result}
    if names&{'sudo','su','arduino-cli','arduino-app-cli','systemctl','shutdown','reboot'}:raise RuntimeError('System/Arduino lifecycle commands require their separate Torque workflow')
    if Path(result[0]).name in ('sh','bash','zsh','dash','fish'):raise RuntimeError('Shell launchers require the existing Torque shell approval workflow')
    if any('terminal' in name or name in ('xterm','konsole') for name in names) and any(value in result for value in ('-e','-x','--command','--execute')):raise RuntimeError('Terminal command launchers require Torque shell approval')
    return result

def launch_drawing(task_id):
    from launch_rgbpaint import blank_png
    binary=ROOT/'vendor/rgbpaint/root/usr/bin/rgbpaint'
    if not binary.is_file():raise RuntimeError('The registered rgbPaint bundle is unavailable')
    folder=ROOT/'runtime/desktop-documents'/task_id;folder.mkdir(parents=True,mode=0o700)
    for name in ('home','config','data','cache'):(folder/name).mkdir(mode=0o700)
    document=folder/'drawing.png';document.write_bytes(blank_png());document.chmod(0o600)
    env=environment();env['HOME']=str(folder/'home')
    for key,name in (('XDG_CONFIG_HOME','config'),('XDG_DATA_HOME','data'),('XDG_CACHE_HOME','cache')):env[key]=str(folder/name)
    with open(os.devnull,'wb') as output:process=subprocess.Popen([str(binary),'-u','8',str(document)],env=env,stdin=subprocess.DEVNULL,stdout=output,stderr=output,start_new_session=True)
    tick,boot=process_identity(process.pid)
    record={'pid':process.pid,'start_tick':tick,'boot_id':boot,'input_png':str(document),'task_id':task_id,'parent_pid':os.getpid()}
    (folder/'owner.json').write_text(json.dumps(record));(folder/'owner.json').chmod(0o600)
    threading.Thread(target=reap_drawing,args=(process,folder),name='desktop-owned-app-reaper',daemon=True).start()
    return record


class DesktopTools:
    def __init__(self,task_id,revision,purpose,*,authority_factory=DesktopAuthority,permissions=None,documents=None,backend_mode='legacy',accessibility_factory=DesktopBackend):
        self.task_id=task_id;self.revision=revision;self.purpose=purpose[:240]
        self.authority_factory=authority_factory;self.authority=None;self.scope=None
        self.permissions=permissions
        self.documents=documents or PaintDocuments();self.created_document_id=None
        self.last_metrics={}
        self.recovery=None
        self.last_operation=None
        self.dispatch_guard=lambda:True
        self.stack=ExitStack();self.desktop=None;self.owner=None;self.window=None;self.last_observation=None
        self.cancelled=threading.Event();self.started=time.monotonic();self.calls=0;self.saved=None
        self.launches=set();self.guard_lock=threading.Lock()
        self.window_apps={}
        self.app_processes={}
        self.accessibility=accessibility_factory(task_id,mode=backend_mode)
    def __enter__(self):
        self.registry=AppRegistry();self.registry.scan()
        self.backend=self.stack.enter_context(Backend())
        for key in ('DISPLAY','XAUTHORITY'):os.environ[key]=environment()[key]
        self.driver=self.stack.enter_context(X11());self.lease=self.stack.enter_context(InputLease(ROOT))
        self.stack.enter_context(self.accessibility)
        return self
    def check(self):
        if self.cancelled.is_set() or time.monotonic()-self.started>180:raise InputCancelled('Desktop task cancelled or expired')
        if self.desktop:self.desktop._human_guard()
    def authorize(self,name,args,scope=None):
        self.check();scope=scope or self.scope or 'metadata'
        if self.authority is None or scope!=self.scope:
            if self.authority:self.authority.close()
            extra={'permissions':self.permissions} if self.permissions else {}
            self.authority=self.authority_factory(self.task_id,self.revision,self.purpose,scope,**extra);self.scope=scope
        wire=command(self.task_id,self.revision,name,args,uuid.uuid4().hex)
        began=time.perf_counter()
        try:answer=self.authority.authorize(wire)
        finally:self.last_metrics['permission_ms']=self.last_metrics.get('permission_ms',0.)+(time.perf_counter()-began)*1000
        if answer.get('fresh_approval') and self.desktop:
            previous=self.desktop.current
            deadline=time.monotonic()+.5
            while self.driver.buttons()&0x1f00 or self.driver.pressed_keys():
                if time.monotonic()>deadline:raise InputCancelled('Release physical input before continuing the approved desktop task')
                time.sleep(.02)
            self.driver.expected_pointer=self.driver.pointer()[:2]
            current=self.desktop.observe(paper=bool(previous and previous.page))
            self.last_observation=current
            if previous and (current.image_digest!=previous.image_digest or current.window_geometry!=previous.window_geometry):raise StaleObservation('The app changed during human approval; replan using the fresh frame')
        self.check()
        if name not in READS and not self.dispatch_guard():raise StaleObservation('The spoken request changed before dispatch; classify the follow-up first')
        self.last_operation=wire;return wire
    @timed_stage('window_metadata_ms')
    def windows(self):
        rows=content_json(self.backend.call('list_windows'))[0].get('windows',[])
        for app_id,owner in self.app_processes.items():
            owned=descendants(owner)
            for row in rows:
                if row.get('pid') in owned:self.window_apps[row['window_id']]=app_id
        return [w for w in rows if not w.get('hidden') and w.get('pid')!=os.getpid()
            and 'torquevoiceoverlay' not in str(w.get('wm_class','')).casefold()
            and 'torque-voice-overlay' not in str(w.get('wm_class','')).casefold()][:80]
    def initial_context(self):
        result=self.call('windows_list',{});rows=result['windows'];active=self.driver.active()
        result['windows']=sorted(rows,key=lambda row:row['window_id']!=active)[:12]
        result.update(windows_complete=len(rows)<=12 and len(rows)<80,active_window_id=active if any(row['window_id']==active for row in rows) else None,context_prefilled=True)
        return result
    def app_list(self,query,scope):
        entries=self.registry.scan();tokens=query.casefold().split()
        def matches(app):return all(token in (app['name']+' '+' '.join(app.get('categories',[]))).casefold() for token in tokens)
        selected=[a for a in entries if (scope=='all' or (a['id'].startswith('shortcut:') if scope=='desktop' else not a['id'].startswith('shortcut:'))) and (not tokens or matches(a))]
        return {'source':'registered-application-metadata','apps':[{k:a[k] for k in ('id','name','available','source')} for a in selected[:80]],
            'total_matches':len(selected),'complete':len(selected)<=80,'scope':scope,'query':query,'note':'Registered launchers and project bundles; not every package/executable on disk.'}
    def _window(self,identity):
        rows=[w for w in self.windows() if w['window_id']==identity]
        if not rows:raise WindowGone('Application window is no longer listed')
        if len(rows)!=1 or not rows[0].get('pid'):raise RuntimeError('Application window is unavailable or ambiguous')
        return rows[0]
    def _scope(self,window):
        if self.managed_paint(window):
            if self.owner['task_id']==self.created_document_id:return 'project:rgbpaint'
            return 'window:'+str(window['window_id'])
        scope=self.window_apps.get(window['window_id'])
        return scope if scope and scope!='project:rgbpaint' else 'window:'+str(window['window_id'])
    def managed_paint(self,window=None):return self.documents.matches(window or self.window,self.owner)
    def attach_document(self,window):
        owner=self.documents.resolve(window)
        previous=tuple(self.owner.get(k) for k in ('task_id','pid','start_tick','boot_id')) if self.owner else None
        current=tuple(owner.get(k) for k in ('task_id','pid','start_tick','boot_id')) if owner else None
        if previous!=current:self.saved=None;self.recovery=None
        self.owner=owner
    def require_paint_document(self):
        window=self._window(self.window['window_id'])
        if not self.managed_paint(window):raise DesktopPreconditionError()
        self.window=window
    def release_selection(self):
        self.accessibility.selection=None
        if self.desktop:self.desktop.close();self.desktop=None;self.last_observation=None;self.window=None
    def select(self,window):
        self.check()
        self.attach_document(window)
        if self.desktop and self.desktop.identity.window_id==window['window_id']:return
        if self.desktop:self.desktop.close();self.desktop=None
        tick,boot=process_identity(window['pid']);identity=WindowIdentity(window['window_id'],window['pid'],tick,boot)
        self.driver.expected_pointer=None
        self.desktop=DesktopSession(identity,driver=self.driver,backend=WindowCapture(self.driver),lease=self.lease,
            decoder=decode_frame,authorize=lambda kind,target:target==identity,max_age=30,seconds=max(1,180-(time.monotonic()-self.started))).__enter__()
        self.window=window
    def observe(self):
        if not self.desktop:return {'windows':self.windows(),'saved_document':self.saved}
        self.check()
        try:self.window=self._window(self.desktop.identity.window_id)
        except WindowGone:
            self.release_selection()
            return {'windows':self.windows(),'requires_new_observation':True,'source_window_absent':True}
        if self.window['pid']!=self.desktop.identity.pid:raise InputCancelled('Selected window process identity changed')
        if self.driver.active()!=self.desktop.identity.window_id:
            transition=self.owned_focus_transition(self.desktop.identity.window_id)
            if transition is not None:return transition
        self.attach_document(self.window);is_paint=self.managed_paint()
        obs=self.desktop.observe(paper=bool(is_paint));self.last_observation=obs
        raw=Path(obs.image_path).read_bytes()
        if len(raw)>2*1024*1024:raise RuntimeError('Window image exceeds the planning budget')
        recovery=self.checkpoint() if is_paint else None
        accessibility=self.accessibility.observe(self.window,self.desktop.identity,self.windows(),self.driver,obs.id) if self.accessibility.mode!='legacy' else None
        if accessibility is not None:
            self.desktop._target_geometry(obs.window_geometry);self.desktop._human_guard()
        return {'window':{k:self.window.get(k) for k in ('window_id','pid','title','wm_class')},
            'observation_id':obs.id,'capture_size':obs.capture_size,'canvas':obs.page,'canvas_clipped':obs.page_clipped,
            'image_base64':base64.b64encode(raw).decode(),'image_sha256':hashlib.sha256(raw).hexdigest(),
            'overlay_excluded':True,'saved_document':self.saved,'recovery_checkpoint':recovery,
            'paint_tools_available':bool(is_paint),'paint_document_reused':bool(is_paint and self.owner['task_id']!=self.created_document_id),
            'requires_new_observation':False,**({'accessibility':accessibility} if accessibility is not None else {})}
    @timed_stage('checkpoint_ms')
    def checkpoint(self):
        """Keep only this task's fully visible paint canvas, without GUI Save."""
        owner=self.owner;obs=self.last_observation
        if not self.managed_paint():return None
        if not obs or not obs.page or obs.page_clipped:
            return {'available':bool(self.recovery),'current_observation_checkpointed':False}
        try:
            frame=self.desktop.frame if self.desktop and getattr(self.desktop,'current',None) is obs else decode_frame(obs.image_path)
            left,top,width,height=obs.page
            if not (0<=left<left+width<=frame.width and 0<=top<top+height<=frame.height):raise ValueError('Canvas crop is outside the observation')
            pixels=b''.join(frame.rgb[((top+y)*frame.width+left)*3:((top+y)*frame.width+left+width)*3] for y in range(height))
            raw=png(width,height,pixels);sha=hashlib.sha256(raw).hexdigest();folder=Path(owner['input_png']).parent
            if not self.recovery or self.recovery['sha256']!=sha:
                private_write(folder/'recovery.png',raw)
                record={'task_id':self.task_id,'document_id':owner['task_id'],'pid':owner['pid'],'observed_at':time.time(),'width':width,'height':height,
                    'sha256':sha,'source':'isolated-owned-paint-canvas','user_save_verified':False}
                private_write(folder/'recovery.json',json.dumps(record).encode());self.recovery=record
            return {'available':True,'current_observation_checkpointed':True}
        except (OSError,ValueError,RuntimeError) as error:
            return {'available':bool(self.recovery),'current_observation_checkpointed':False,'error_type':type(error).__name__}
    def _input(self,allow_terminal=False):
        if not self.desktop or not self.last_observation:raise RuntimeError('Observe a focused application window before input')
        label=str(self.window.get('wm_class','')).casefold()
        terminal=any(word in label for word in ('terminal','xterm','konsole','console','rxvt','ghostty'))
        if not allow_terminal and terminal:raise RuntimeError('Use terminal_command through Torque shell policy for terminal input')
        return terminal
    def semantic_observation(self,result):
        selected=self.window['window_id']
        try:return {**result,**self.observe()}
        except WindowGone:
            rows=self.windows()
            if any(row['window_id']==selected for row in rows):raise RuntimeError('Selected window absence is unproven after input')
            self.release_selection()
            return {**result,'windows':rows,'requires_new_observation':True,'source_window_absent':True}
        except InputCancelled:
            transition=self.owned_focus_transition(selected)
            if transition is None:raise
            return {**result,**transition}
    def owned_focus_transition(self,selected):
        """Read-only handoff within a verified launched recipe; never refocus/replay."""
        app_id=self.window_apps.get(selected);owner=self.app_processes.get(app_id)
        if not owner or self.cancelled.is_set() or not self.dispatch_guard():return None
        active=self.driver.active()
        if active==selected or self.driver.pid(active) not in descendants(owner):return None
        pointer=self.driver.pointer()[:2];expected=self.driver.expected_pointer
        if expected is not None and any(abs(a-b)>2 for a,b in zip(pointer,expected)):return None
        if self.driver.buttons()&0x1f00 or self.driver.pressed_keys():return None
        rows=self.windows()
        if not any(row['window_id']==active for row in rows):return None
        self.release_selection()
        return {'windows':rows,'active_window_id':active,'requires_new_observation':True,'owned_app_focus_transition':True}
    def call(self,name,args):
        self.last_operation=None;self.last_metrics={};began=time.perf_counter();previous=self.desktop
        adapter=self.accessibility.adapter
        accessibility_before=adapter.metrics.get('accessibility_ms',0.) if adapter else 0.
        baseline=dict(getattr(previous,'metrics',{}))
        try:
            result=self._call(name,args);wire=self.last_operation
            if wire is None:raise RuntimeError('Desktop result has no authorization receipt')
            status='read' if name in READS else 'file_verified' if result.get('saved_document') and name=='paint_save' else 'window_verified' if result.get('window_verified') else 'dispatched'
            return {**result,'receipt':{k:wire[k] for k in ('schema_version','task_id','task_revision','operation_id','tool')}|{
                'status':status,'command_digest':digest(wire)}}
        finally:
            if adapter:self.last_metrics['accessibility_ms']=round(adapter.metrics.get('accessibility_ms',0.)-accessibility_before,3)
            self.last_metrics.update({key:round(value-(baseline.get(key,0.) if self.desktop is previous else 0.),3) for key,value in getattr(self.desktop,'metrics',{}).items()})
            self.last_metrics['tool_total_ms']=round((time.perf_counter()-began)*1000,3)
    def _call(self,name,args):
        proposal(name,args);self.check();self.calls+=1
        if self.calls>32:raise RuntimeError('Desktop task action budget exhausted')
        if name=='apps_list':self.authorize(name,args);return self.app_list(args['query'],args['scope'])
        if name=='windows_list':self.authorize(name,args);return {'windows':self.windows()}
        if name=='app_open':
            identity=args['app_id'];app=self.registry.validate_launcher(identity)
            recipe=mac_recipe(ROOT) if app.get('recipe_id')==MAC_ID else None
            if recipe:require_unused_port(recipe['port'])
            if identity in self.launches:raise RuntimeError('This task already dispatched that app launch; inspect windows instead of replaying it')
            self.authorize(name,args,identity);self.launches.add(identity)
            self.release_selection()
            if identity=='project:rgbpaint':
                from inkscape_workflow import wait_window
                self.owner=launch_drawing(self.task_id);self.created_document_id=self.owner['task_id'];window=wait_window(self.backend,self.owner['pid'])
            else:
                if not recipe and app['source']!='xdg-desktop-entry':raise RuntimeError('This project bundle has no integrated launch adapter')
                argv=recipe['argv'] if recipe else launcher_arguments(app['launcher']);before={w['window_id'] for w in self.windows()}
                with open(os.devnull,'wb') as output:process=subprocess.Popen(argv,cwd=recipe['cwd'] if recipe else None,env=environment(),stdin=subprocess.DEVNULL,stdout=output,stderr=output,start_new_session=True)
                if recipe:
                    tick,boot=process_identity(process.pid);self.app_processes[identity]={'pid':process.pid,'start_tick':tick,'boot_id':boot}
                    threading.Thread(target=process.wait,name='desktop-recipe-reaper',daemon=True).start()
                expected=(app.get('window_class') or Path(argv[0]).name).casefold();deadline=time.monotonic()+12;window=None
                while time.monotonic()<deadline:
                    self.check();rows=self.windows()
                    owned=descendants(self.app_processes[identity]) if recipe else {process.pid}
                    matches=[w for w in rows if w.get('pid') in owned or (not recipe and expected in str(w.get('wm_class','')).casefold())]
                    fresh=[w for w in matches if w['window_id'] not in before];matches=fresh or matches
                    if len(matches)==1:window=matches[0];break
                    time.sleep(.1)
                if not window:return {'launch_dispatched':True,'window_verified':False,'app_id':identity}
            self.window_apps[window['window_id']]=identity;self.select(window)
            if identity=='project:rgbpaint':
                first=self.desktop.observe();self.desktop.execute(first.id,{'kind':'fit_window'});time.sleep(.25)
            return {'launch_dispatched':True,'window_verified':True,'app_id':identity,**self.observe()}
        if name in ('window_focus','window_observe'):
            try:window=self._window(args['window_id'])
            except WindowGone:
                if name!='window_observe':raise
                self.authorize(name,args,'metadata');self.release_selection()
                return {'windows':self.windows(),'requires_new_observation':True,'source_window_absent':True}
            self.attach_document(window);scope=self._scope(window);self.authorize(name,args,scope)
            if name=='window_focus':
                self.release_selection()
                subprocess.run([str(ROOT/'vendor/debian/root/usr/bin/wmctrl'),'-ia',hex(window['window_id'])],env=environment(),check=True,timeout=3)
                time.sleep(.15)
            self.select(window);return self.observe()
        terminal=self._input(allow_terminal=name in ('window_close','terminal_command'))
        if name=='terminal_command' and not terminal:raise RuntimeError('terminal_command requires an observed terminal window')
        self.window=self._window(self.window['window_id']);self.attach_document(self.window)
        if name.startswith('paint_'):self.require_paint_document()
        self.authorize(name,args,self._scope(self.window));obs=self.last_observation
        if name in SEMANTIC_TOOLS:
            if args['observation_id']!=obs.id:raise StaleObservation('The semantic action needs the current observation')
            result=self.desktop.execute_semantic(obs.id,name,lambda:self.accessibility.execute(
                name,args,self.window,self.desktop.identity,self.windows(),self.driver))
            consumed=result.pop('observation_consumed',False);result.pop('requires_new_observation',None)
            return {**self.semantic_observation(result),'input_observation_consumed':consumed}
        actions={'click':lambda:{'kind':'click','point':args['point']},
            'type_text':lambda:{'kind':'type_text','text':args['text']},
            'terminal_command':lambda:{'kind':'terminal_command','command':args['command']},
            'press_keys':lambda:{'kind':'hotkey','keys':args['keys']},
            'draw_path':lambda:{'kind':'draw_path',**args},
            'paint_select':lambda:{'kind':'hotkey','keys':['p']},
            'paint_save':lambda:{'kind':'hotkey','keys':['Control_L','s']},
            'window_fit':lambda:{'kind':'fit_window'},
            'window_close':lambda:{'kind':'close_window'}}
        if name not in actions:raise ValueError('This tool is not a desktop execution action')
        if name.startswith('paint_'):self.require_paint_document()
        result=self.desktop.execute(obs.id,actions[name]());time.sleep(.12)
        if name=='window_close':return {'close_requested':True,'unsaved_changes_may_require_user_input':True}
        if name=='paint_save':
            source=Path(self.owner['input_png']);deadline=time.monotonic()+3
            while True:
                frame=decode_frame(source);ink=sum(min(frame.rgb[i:i+3])<180 for i in range(0,len(frame.rgb),3))
                if ink>0:break
                if time.monotonic()>deadline:raise RuntimeError('Saved drawing has no independently detectable ink')
                time.sleep(.1)
            output=ROOT/'outputs'/('drawing-'+self.task_id[:12]+'.png');output.parent.mkdir(mode=0o700,exist_ok=True)
            raw=source.read_bytes();output.write_bytes(raw);output.chmod(0o600)
            self.saved={'path':str(output.relative_to(ROOT.parent.parent)),'sha256':hashlib.sha256(raw).hexdigest(),
                'bytes':len(raw),'ink_pixels':ink,'file_verified':True,'semantic_shape_verified':False}
        consumed=result.pop('observation_consumed',False);result.pop('requires_new_observation',None)
        return {**result,**self.observe(),'input_observation_consumed':consumed}
    def cancel(self):
        self.cancelled.set()
        self.accessibility.cancel()
        if self.desktop:self.desktop.cancel()
        if self.authority:
            try:self.authority.cancel()
            except (RuntimeError,OSError):pass
    def close(self):
        try:
            if self.desktop:self.desktop.close()
        finally:
            try:
                if self.authority:self.authority.close()
            finally:
                self.stack.close()
                if self.owner:
                    try:
                        try:alive=process_identity(self.owner['pid'])==(self.owner['start_tick'],self.owner['boot_id'])
                        except (OSError,RuntimeError):alive=False
                        private_write(Path(self.owner['input_png']).with_name('detached.json'),json.dumps({
                            'pid':self.owner['pid'],'task_id':self.task_id,'document_id':self.owner['task_id'],'task_cleanup_at':time.time(),'app_running':alive}).encode())
                    except OSError:pass
    def __exit__(self,*_):self.close()
