"""Presentation-only state and bounds; no audio, model or hardware operations."""
import math


def text(value):
    return ''.join(c for c in str(value or '') if c.isprintable() or c=='\n')[-4096:]


def caption_text(value,width,size,measure):
    """Show the newest two wrapped lines; keep full text out of this display cut."""
    value=' '.join(value.split())
    limit=2*max(16,measure('Ag',width,size))
    if measure(value,width,size)<=limit:return value
    low,high=0,len(value)
    while low<high:
        middle=(low+high)//2
        if measure('… '+value[middle:],width,size)<=limit:high=middle
        else:low=middle+1
    if low and low<len(value) and not value[low-1].isspace():
        boundary=value.find(' ',low)
        if boundary!=-1:low=boundary+1
    return '… '+value[low:]


def text_layout(layout,pango,width,size,max_lines=None):
    """Shared native layout configuration, also usable on a headless surface."""
    font=pango.FontDescription('Stack Sans Text');font.set_absolute_size(size*pango.SCALE)
    layout.set_font_description(font);layout.set_width(int(width*pango.SCALE));layout.set_wrap(pango.WrapMode.WORD_CHAR)
    layout.set_ellipsize(pango.EllipsizeMode.END if max_lines else pango.EllipsizeMode.NONE)
    if max_lines:layout.set_height(-max_lines)
    return layout


def view(state,running,now):
    phase=state.get('phase','idle')
    inactive=not running and phase in ('idle','expired')
    user='' if inactive else text(state.get('input_text'))
    assistant='' if inactive else text(state.get('output_text'))
    error=text(state.get('message')) if phase=='error' else ''
    approval=state.get('desktop_approval')
    approval_text=(('Run this command in '+text(approval.get('app_name','the terminal'))+'?\n'+text(approval['arguments']['command']))
        if approval.get('tool')=='shell' else ('Allow control of '+text(approval.get('app_name','this app'))+' for this task?\n'+text(approval['arguments']['purpose']))) if approval else ''
    energy=state.get('sent',0.)
    energy=max(0.,min(1.,float(energy))) if type(energy) in (int,float) and math.isfinite(energy) else 0.
    if not running:energy=0.
    input_active=bool(running and state.get('speech_active',False))
    mood='error' if error else 'busy' if phase in ('connecting','preparing','opening','processing','closing') or (state.get('desktop_working') and not state.get('speech_active')) else (
        'listening' if running and input_active else 'speaking' if running and state.get('speaking_until',0)>now else 'listening' if running else 'idle')
    orb_mode='connecting' if phase in ('connecting','preparing','opening') else 'working' if mood=='busy' else (
        'weaving' if mood=='speaking' else 'listening' if mood=='listening' else 'breathing')
    return {'phase':phase,'mood':mood,'user':user,'assistant':assistant,'error':error,'approval_text':approval_text,'approval':approval,
            'energy':energy,'input_active':input_active,'orb_mode':orb_mode,
            'compact':not (user or assistant or error or approval),'running':bool(running)}


def geometry(state,screen_width,screen_height,measure):
    """Clamp both caption rows; consent/error text keeps its readable viewport."""
    if screen_width<240 or screen_height<200:raise ValueError('Display is too small for the voice overlay')
    width=104 if state['compact'] else min(480,screen_width-24)
    rows=[];offset=0;text_width=max(50,width-168)
    for key,label,size in (('user','You',12),('assistant','Torque',14),('error','',13),('approval_text','',12)):
        if key not in state:continue
        if not state[key]:continue
        caption=key in ('user','assistant')
        displayed=caption_text(state[key],text_width,size,measure) if caption else state[key]
        height=max(16,measure(displayed,text_width,size))
        rows.append({'key':key,'label':label,'size':size,'y':offset,'height':height,
                     'display_text':displayed,'max_lines':2 if caption else None})
        offset+=height+4
    content_height=max(0,offset-4)
    extra=60 if state.get('approval') else 0
    height=56 if state['compact'] else min(max(68,content_height+22+extra),min(252+extra,screen_height-24))
    button_left=110 if width>=400 else 64;button_width=max(55,(width-button_left-64)//2)
    return {'width':width,'height':height,'content_height':content_height,'text_width':text_width,
            'rows':rows,'scroll_max':max(0,content_height-(height-22-extra)),'footer_height':extra,
            'allow':(button_left,height-52,button_width,44) if extra else None,
            'deny':(button_left+button_width+8,height-52,button_width,44) if extra else None,
            'ring':(10,(height-44)//2,44,44),'close':(width-48,(height-44)//2,44,44),
            'x':(screen_width-width)//2,'y':screen_height-height-12}


def contains(rect,x,y):
    left,top,width,height=rect
    return left<=x<left+width and top<=y<top+height


class OutputClient:
    """Choose output before a paid session; preserve volume across conversations."""
    def __init__(self,factory,select,initial='line-out',conversation=None):
        self.factory=factory;self.select=select;self.output=initial;self.client=factory(initial);self.error='';self.conversation=conversation
    @property
    def playback(self):return self.client.playback
    @property
    def thread(self):return getattr(self.client,'thread',None)
    def running(self):return self.client.running()
    def snapshot(self):
        value={**self.client.snapshot(),'audio_output':self.output}
        if self.conversation:value.update(self.conversation.captions())
        if self.error:value.update(phase='error',message=self.error)
        return value
    def start(self):
        if self.running():return
        try:output=self.select()
        except Exception as error:self.error=str(error)[:240];return
        if output not in ('bluetooth','headset','line-out'):raise ValueError('Invalid selected output')
        self.error=''
        if output!=self.output:
            volume=self.playback;self.client=self.factory(output)
            self.client.playback=volume
            if hasattr(self.client,'engine'):self.client.engine.playback=volume
            self.output=output
        if self.conversation:self.conversation.reset()
        self.client.start()
    def request_stop(self):self.client.request_stop()
    def set_talking(self,value):self.client.set_talking(value)


def select_output(preference,check):
    if preference=='auto':
        preference='line-out'
    if preference not in ('headset','line-out','bluetooth'):raise ValueError('Unknown output preference')
    check(preference);return preference


def start_on_open(live,manual_start=False,demo_autostart=False):
    return (live and not manual_start) or demo_autostart
