"""Normal-user desktop permission leases in Torque's existing approval flow."""
import asyncio
import time
import uuid
from . import policy
from .desktop_contract import ID,READS,LIFECYCLE,PROJECT_ROUTINE,validate_command,digest,SCHEMA_VERSION


class DesktopBroker:
    def __init__(self,host,clock=time.monotonic):self.host=host;self.clock=clock;self.leases={}
    def active(self):return any(v['until']>self.clock() for v in self.leases.values())
    def status(self):return {'schema_version':SCHEMA_VERSION,'active_tasks':sum(v['until']>self.clock() for v in self.leases.values()),
        'stopped_tasks':[task_id for task_id,v in self.leases.items() if v['cancelled'] or v['until']<=self.clock()][:64]}
    def disconnect(self,client):
        for task_id,value in list(self.leases.items()):
            if value['client']==client:self.cancel(task_id);self.leases.pop(task_id,None)
    def cancel(self,task_id):
        value=self.leases.get(task_id)
        if value:value['cancelled']=True
        for pending in self.host.pending.values():
            if pending['public']['session_id']==task_id and not pending['future'].done():pending['future'].set_result(False)
    def cancel_all(self):
        for task_id in list(self.leases):self.cancel(task_id)
    async def approval(self,tool,args,task_id,permissions=None):
        policy.validate(tool,args)
        if not policy.needs_approval(tool,permissions or self.host.default_permissions):return True
        request_id='desktop-'+uuid.uuid4().hex;future=asyncio.get_running_loop().create_future()
        public={'request_id':request_id,'session_id':task_id,'tool':tool,'arguments':args}
        self.host.pending[request_id]={'future':future,'public':public}
        self.host.publish({'type':'approval.required',**public})
        try:return await asyncio.wait_for(future,120)
        except asyncio.TimeoutError:return False
        finally:self.host.pending.pop(request_id,None)
    async def request(self,client,request):
        action=request.get('action')
        if action=='capabilities':return self.status()
        if action=='begin':
            if self.host.maintenance or self.host.cancelling or self.host.turn_active or (self.host.probe_task and not self.host.probe_task.done()):raise RuntimeError('Torque is busy; desktop task was not started')
            task_id=request.get('task_id');revision=request.get('task_revision');purpose=request.get('purpose');scope=request.get('app_id')
            if not isinstance(task_id,str) or not ID.fullmatch(task_id) or task_id in self.leases:raise ValueError('Invalid or repeated desktop task')
            if type(revision) is not int or not 1<=revision<=1000:raise ValueError('Invalid desktop revision')
            args={'app_id':scope,'purpose':purpose,'seconds':180};policy.validate('desktop_control',args)
            if self.active():raise RuntimeError('Another desktop task is active')
            if len(self.leases)>=64:raise RuntimeError('Desktop lease history is full; close expired clients')
            token=uuid.uuid4().hex
            permissions=policy.mode(request.get('permissions') or self.host.default_permissions)
            self.leases[task_id]={'client':client,'token':token,'revision':revision,'purpose':purpose,'scope':scope,'permissions':permissions,
                'until':self.clock()+180,'cancelled':False,'broad':False,'operations':set()}
            return {'task_id':task_id,'token':token,'epoch':self.host.epoch,'task_revision':revision,'seconds':180}
        task_id=request.get('task_id');value=self.leases.get(task_id)
        if not value or request.get('token')!=value['token'] or (value['client']!=client and action!='cancel'):raise RuntimeError('Desktop task lease is unavailable')
        if action=='finish':self.cancel(task_id);self.leases.pop(task_id);return {'finished':True}
        if action=='cancel':self.cancel(task_id);return {'cancelled':True}
        if value['cancelled'] or self.clock()>=value['until'] or self.host.maintenance or self.host.cancelling:raise RuntimeError('Desktop task was cancelled or expired')
        if action=='authorize':
            cmd=validate_command(request.get('command'))
            if cmd['task_id']!=task_id or cmd['task_revision']!=value['revision']:raise RuntimeError('Desktop task revision changed')
            identity=cmd['operation_id']
            if identity in value['operations'] or len(value['operations'])>=32:raise RuntimeError('Desktop operation is repeated or exceeds the task budget')
            name=cmd['tool'];args=cmd['arguments']
            if name=='app_open' and args['app_id']!=value['scope']:raise RuntimeError('App differs from the authorized task scope')
            routine=(value['scope']=='project:rgbpaint' and name in PROJECT_ROUTINE and (name!='draw_path' or args['region']=='page'))
            fresh_approval=False
            if name=='terminal_command':
                fresh_approval=policy.needs_approval('shell',value['permissions'])
                if not await self.approval('shell',{'command':args['command']},task_id,value['permissions']):raise RuntimeError('Terminal command was not approved')
            elif name not in READS|LIFECYCLE and not routine and not value['broad']:
                fresh_approval=policy.needs_approval('desktop_control',value['permissions'])
                allowed=await self.approval('desktop_control',{'app_id':value['scope'],'purpose':value['purpose'],'seconds':180},task_id,value['permissions'])
                if not allowed:raise RuntimeError('Desktop task was not approved')
                value['broad']=True
            elif routine:
                fresh_approval=policy.needs_approval('desktop_project',value['permissions'])
                if not await self.approval('desktop_project',{'app_id':value['scope'],'purpose':value['purpose'],'seconds':180},task_id,value['permissions']):raise RuntimeError('Desktop project task was not approved')
            if value['cancelled'] or self.clock()>=value['until']:raise RuntimeError('Desktop task ended while waiting for approval')
            value['operations'].add(identity)
            return {'authorized':True,'operation_id':identity,'command_digest':digest(cmd),'epoch':self.host.epoch,'fresh_approval':fresh_approval}
        raise ValueError('Unknown desktop authority operation')


class DesktopAuthority:
    """Trusted runtime client. The planner never receives the private lease token."""
    def __init__(self,task_id,revision,purpose,app_id,connection=None,permissions=None):
        from .protocol import Connection
        self.connection=connection or Connection();self.connection.socket.settimeout(130)
        try:self.lease=self.connection.request('desktop',action='begin',task_id=task_id,task_revision=revision,purpose=purpose[:240],app_id=app_id,permissions=permissions)
        except BaseException:self.connection.close();raise
        self.task_id=task_id;self.closed=False
    def authorize(self,cmd):
        validate_command(cmd)
        answer=self.connection.request('desktop',action='authorize',task_id=self.task_id,token=self.lease['token'],command=cmd)
        if not answer.get('authorized') or answer.get('command_digest')!=digest(cmd) or answer.get('epoch')!=self.lease['epoch']:raise RuntimeError('Desktop permission response did not match this action')
        return answer
    def close(self):
        if self.closed:return
        self.closed=True
        try:self.connection.request('desktop',action='finish',task_id=self.task_id,token=self.lease['token'])
        finally:self.connection.close()
    def cancel(self):
        from .protocol import Connection
        with Connection() as control:return control.request('desktop',action='cancel',task_id=self.task_id,token=self.lease['token'])
