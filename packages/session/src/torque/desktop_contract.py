"""Versioned desktop model/tool contract. Model proposals never grant permission."""
import hashlib
import json
import math
import re
import string as ascii_text

SCHEMA_VERSION=1
ID=re.compile(r'^[a-f0-9]{32}$')

def string(limit=160):return {'type':'string','maxLength':limit}
def number(low=0,high=1):return {'type':'number','minimum':low,'maximum':high}
def array(items,low=0,high=64):return {'type':'array','items':items,'minItems':low,'maxItems':high}
def obj(properties):return {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}
POINT=array(number(),2,2)
KEY_NAMES=('Control_L','Shift_L','Return','Escape','Tab','BackSpace','Delete','Left','Right','Up','Down','Home','End','space')
KEY_SCHEMA={'type':'string','enum':[*KEY_NAMES,*ascii_text.ascii_letters,*ascii_text.digits]}
OBSERVATION_ID={**string(32),'pattern':'^[a-f0-9]{32}$'}
ELEMENT_REF={**string(96),'pattern':r'^@s[A-Za-z0-9]{1,64}:e[1-9][0-9]{0,8}$'}
SCHEMAS={
 'apps_list':obj({'query':string(120),'scope':{'type':'string','enum':['desktop','installed','all']}}),
 'windows_list':obj({}),
 'app_open':obj({'app_id':string(256)}),
 'window_observe':obj({'window_id':{'type':'integer','minimum':1,'maximum':2**53-1}}),
 'window_focus':obj({'window_id':{'type':'integer','minimum':1,'maximum':2**53-1}}),
 'window_close':obj({}),
 'window_fit':obj({}),
 'click':obj({'point':POINT}),
 'type_text':obj({'text':{**string(160),'minLength':1}}),
 'element_click':obj({'observation_id':dict(OBSERVATION_ID),'ref_id':dict(ELEMENT_REF)}),
 'element_type':obj({'observation_id':dict(OBSERVATION_ID),'ref_id':dict(ELEMENT_REF),'text':{**string(160),'minLength':1}}),
 'terminal_command':obj({'command':{**string(160),'minLength':1}}),
 'press_keys':obj({'keys':{**array(KEY_SCHEMA,1,4),'uniqueItems':True}}),
 'draw_path':obj({'points':array(POINT,2,64),'duration':number(.05,5),'region':{'type':'string','enum':['capture','page']}}),
 'paint_select':obj({}), 'paint_save':obj({}),
 'task_status':obj({}), 'task_cancel':obj({}),
 'session_end':obj({}), 'overlay_close':obj({}),
 'finish':obj({'summary':string(240)}),
 'clarify':obj({'question':string(240)})}
READS={'apps_list','windows_list','window_observe','task_status'}
LIFECYCLE={'session_end','overlay_close','task_cancel','finish','clarify'}
PROJECT_ROUTINE={'app_open','paint_select','paint_save','draw_path'}
DESCRIPTIONS={
 'apps_list':'Find registered installed apps, desktop shortcuts and project bundles. Empty query lists apps. Metadata only.',
 'windows_list':'List visible application windows, excluding the voice overlay. Metadata only.',
 'app_open':'Open one registered app by its exact app_id. Requires Torque authorization. Does not type commands.',
 'window_observe':'Select and inspect one application window. Requires focus and authorized capture; never captures the voice overlay.',
 'window_focus':'Focus a listed application window after Torque authorization; never selects the voice overlay.',
 'window_close':'Request normal close of the observed window. Never force-discard an unsaved document.',
 'window_fit':'Fit the observed authorized app window to the current display, then observe again.',
 'click':'Click one normalized point in the freshly observed authorized window.',
 'type_text':'Type printable ASCII text, up to 160 characters, in the authorized non-terminal window. No implicit Enter.',
 'element_click':'Activate one actionable accessibility ref from the current observation in the authorized window. Headless semantic delivery; verify the returned fresh state.',
 'element_type':'Insert bounded printable ASCII into one editable accessibility ref from the current observation. No implicit Enter or replacement; verify returned value/state.',
 'terminal_command':'At a visible ready shell prompt in the observed terminal, replace the current input line, type one printable ASCII command and press Enter. Uses Torque shell permissions for this exact command; never use in a running program, password prompt or draft input. Returns dispatch, not command success.',
 'press_keys':'Press distinct app-local keys using the exact enum names, e.g. ["Control_L","s"]. No Ctrl aliases, combined strings or global shortcuts. Control_L with m or j is forbidden.',
 'draw_path':'Draw a normalized path in the observed window or detected paper canvas. Each point is [x,y].',
 'paint_select':'Select the brush in the owned rgbPaint document.',
 'paint_save':'Save the owned new rgbPaint document. Returns independently checked file information.',
 'task_status':'Read the current desktop task state without cancelling it.',
 'task_cancel':'Cancel the active desktop task and release held input; keep voice connected.',
 'session_end':'End the voice conversation after a short goodbye; keep the overlay idle.',
 'overlay_close':'Say a short goodbye, cancel owned desktop work, then close Torque Desktop itself.',
 'finish':'Finish this task using only confirmed observations/results. Summary must distinguish dispatch from verification.',
 'clarify':'Ask one short question when the requested app, task or correction is ambiguous.'}

def validate_value(value,schema):
    kind=schema['type']
    if kind=='object':
        if not isinstance(value,dict) or set(value)!=set(schema['properties']):raise ValueError('Desktop fields differ from schema')
        for key,subschema in schema['properties'].items():validate_value(value[key],subschema)
    elif kind=='array':
        if not isinstance(value,list) or not schema['minItems']<=len(value)<=schema['maxItems']:raise ValueError('Desktop array exceeds bounds')
        if schema.get('uniqueItems') and any(item in value[:i] for i,item in enumerate(value)):raise ValueError('Desktop array requires distinct items')
        for item in value:validate_value(item,schema['items'])
    elif kind=='string':
        if not isinstance(value,str) or not schema.get('minLength',0)<=len(value)<=schema.get('maxLength',1024) or any(ord(c)<32 for c in value):raise ValueError('Invalid desktop text')
        if 'pattern' in schema and not re.fullmatch(schema['pattern'],value):raise ValueError('Desktop text differs from its required format')
    elif kind in ('number','integer'):
        if type(value) not in ((int,) if kind=='integer' else (int,float)) or not math.isfinite(value) or not schema['minimum']<=value<=schema['maximum']:raise ValueError('Invalid desktop number')
    if 'enum' in schema and value not in schema['enum']:raise ValueError('Unknown desktop enum')

def proposal(name,arguments):
    if name not in SCHEMAS:raise ValueError('Unknown desktop tool')
    validate_value(arguments,SCHEMAS[name])
    if name=='press_keys':
        keys=arguments['keys']
        if 'Control_L' in keys and any(key in keys for key in ('m','j')):raise ValueError('Control chord is outside the app-local contract')
    if name in ('type_text','element_type','terminal_command'):
        text=arguments['command' if name=='terminal_command' else 'text']
        if (name=='terminal_command' and not text) or any(not 32<=ord(c)<=126 for c in text):raise ValueError('Desktop typing is printable ASCII only')
    return {'tool':name,'arguments':arguments}

def command(task_id,revision,name,arguments,operation_id):
    result={'schema_version':SCHEMA_VERSION,'task_id':task_id,'task_revision':revision,'operation_id':operation_id,**proposal(name,arguments)}
    return validate_command(result)

def validate_command(value):
    fields={'schema_version','task_id','task_revision','operation_id','tool','arguments'}
    if not isinstance(value,dict) or set(value)!=fields or type(value['schema_version']) is not int or value['schema_version']!=SCHEMA_VERSION:raise ValueError('Unsupported desktop command schema')
    if not all(isinstance(value[key],str) and ID.fullmatch(value[key]) for key in ('task_id','operation_id')):raise ValueError('Invalid desktop operation identity')
    if type(value['task_revision']) is not int or not 1<=value['task_revision']<=1000:raise ValueError('Invalid desktop task revision')
    proposal(value['tool'],value['arguments']);return value

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def tools():return [{'type':'function','function':{'name':name,'description':DESCRIPTIONS[name],'parameters':schema}} for name,schema in SCHEMAS.items()]
