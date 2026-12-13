// Local UI host with opt-in read-only source tools. Pinned libfx is unmodified.
import {readFile, stat} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
import {createInterface} from 'node:readline';

const config=JSON.parse(await readFile(process.argv[2],'utf8'));
const info=await stat(config.key_file);
if(!info.isFile() || info.uid!==process.getuid() || (info.mode&0o777)!==0o600)throw Error('Unsafe credential file');
const key=(await readFile(config.key_file,'utf8')).trim();
if(!key || /\s/.test(key))throw Error('Invalid credential');
const send=value=>process.stdout.write(JSON.stringify(value).replaceAll(key,'[REDACTED]')+'\n');
const load=path=>import(pathToFileURL(join(config.libfx_path,path)).href);
const {createFxAgent,getBackendInfo}=await load('node.js');
const {local}=await load('durable/local.mjs');
const backend=await getBackendInfo({surface:'agent',backend:'native'});
if(backend.backend!=='native')throw Error('Native backend unavailable');
let active=false,current,serial=0,modelSequence=0;
const pendingTools=new Map();
const activity=event=>send({type:'activity',event});
function observe(event){
  if(!active)return;
  const data=event.data || {};
  const execution=String(event.executionId || 'current').slice(0,120);
  if(event.type.startsWith('model.') && Number.isSafeInteger(data.modelCallId)){
    const id=`model:${execution}:${data.modelCallId}`;
    if(event.type==='model.start')activity({id,kind:'model',phase:'start',
      label:`Model request ${++modelSequence} · ${config.model}`,
      detail:Number.isSafeInteger(data.messageCount)?`${data.messageCount} context messages`:''});
    else if(event.type==='model.output_start')activity({id,phase:'update',detail:'Model output started'});
    else if(event.type==='model.end'){
      const usage=data.usage || {};
      const counts=[['inputTokens','in'],['outputTokens','out']].filter(([key])=>Number.isSafeInteger(usage[key]) && usage[key]>=0)
        .map(([key,label])=>`${usage[key]} ${label}`).join(' / ');
      activity({id,phase:'end',status:data.cancelled?'cancelled':data.error?'failure':'success',detail:counts?`${counts} tokens`:''});
    }
  }else if(event.type==='wait.start')activity({id:`wait:${execution}:${data.requestId}`,kind:'wait',phase:'start',
    label:data.kind==='approval'?'Waiting for approval':'Waiting for input'});
  else if(event.type==='wait.end')activity({id:`wait:${execution}:${data.requestId}`,phase:'end',
    status:data.outcome==='accepted'?'success':data.outcome==='cancelled'?'cancelled':'failure'});
}
const tools=config.read_only_tools?['list_directory','read_file'].map(name=>({
  name,idempotent:true,
  description:name==='list_directory'?'List up to 100 non-hidden workspace entries. Read-only.':'Read a workspace UTF-8 source file up to 32 KiB. Hidden files and credentials are unavailable.',
  inputSchema:{type:'object',properties:{path:{type:'string'}},required:['path'],additionalProperties:false},
  async execute(input,ctx){
    const requestId=`read-${++serial}`;
    const result=await new Promise((resolve,reject)=>{
      const abort=()=>{pendingTools.delete(requestId);reject(Error('Read cancelled'));};
      if(ctx.signal.aborted)return abort();
      ctx.signal.addEventListener('abort',abort,{once:true});
      pendingTools.set(requestId,value=>{ctx.signal.removeEventListener('abort',abort);resolve(value);});
      send({type:'tool.request',request_id:requestId,tool:name,arguments:input});
    });
    if(result.outcome!=='accepted' || result.error)throw Error(result.error || 'Workspace policy denied this read');
    return result.value;
  },
})):[];
const agent=createFxAgent({
  name:'torque-local-ui',backend:'native',model:config.model,
  provider:{name:'modular',baseUrl:'https://api.modular.com/v1',models:config.models},
  credentials:()=>({apiKey:key}),durability:local({dir:config.sessions_dir}),
  instructions:[
    'You are Torque in a local, text-only terminal preview. Answer helpfully and concisely.',
    config.read_only_tools?'You may inspect this workspace using list_directory and read_file. These are read-only and do not allow hidden files, credentials, writes, shell commands or hardware actions. Never claim to have written or run anything.':
      'This preview has no tools or hardware connection. Provide explanations or code when asked; never claim to have executed actions.',
    'Do not request or reveal credentials.',
  ],
  tools,hooks:{captureContent:false,onEvent:observe},
});
async function dispatch(message){
  if(message.op==='tool.result'){
    const resolve=pendingTools.get(message.request_id);
    if(resolve){pendingTools.delete(message.request_id);resolve(message.result);}
    return;
  }
  if(message.op==='cancel'){await current?.cancel();return;}
  if(message.op!=='prompt' || active)throw Error('Invalid operation or turn already active');
  active=true;
  modelSequence=0;
  try{
    current=agent.session(message.session_id || undefined,{model:config.model});
    const turn=current.prompt(message.prompt,{messageId:message.message_id});
    send({type:'turn.accepted',...(await turn.accepted)});
    for await(const event of turn){
      if(event.type==='text_delta')send({type:'engine.output',event});
    }
    send({type:'turn.result',result:await turn.result});
  }finally{active=false;}
}
const input=createInterface({input:process.stdin,crlfDelay:Infinity});
input.on('line',line=>{
  if(Buffer.byteLength(line)>256*1024){send({type:'worker.error',error:'Input too large'});return;}
  try{Promise.resolve(dispatch(JSON.parse(line))).catch(error=>send({type:'worker.error',error:String(error)}));}
  catch(error){send({type:'worker.error',error:String(error)});}
});
input.on('close',async()=>{await current?.cancel();await agent.close();process.exit(0);});
send({type:'worker.ready',backend:backend.backend,model:config.model});
