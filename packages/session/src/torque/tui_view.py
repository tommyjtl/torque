"""Conversation viewport, fixed composer and model picker; no IPC or effects."""
import time
import json
from prompt_toolkit import Application
from prompt_toolkit.data_structures import Point
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.layout import ConditionalContainer,HSplit,Layout,VSplit,Window
from prompt_toolkit.layout.controls import BufferControl,FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.processors import AfterInput,ConditionalProcessor
from prompt_toolkit.output import ColorDepth
from prompt_toolkit.styles import Style
from .activity import Activity,FRAMES
from .tui_format import STYLE,Message,wrapped,session_header,torque_banner
from .tui_voice import VoiceView,CAPTURE_PHASES,PAUSED_PHASES


class ConversationView(VoiceView):
    def setup_view(self,*,input,output,color):
        self.messages=[];self.assistant_message=None;self.trace_message=None
        self.trace=Activity();self.trace_id=None;self.trace_epoch=None
        self.turn_started=time.monotonic();self.scroll_cursor=None;self.line_count=1;self.trimmed=0
        self.state_data={'model':'Torque','workspace':'','device':{'ready':False,'error':'Connecting'}}
        self.show_header=True;self.model_items=[];self.model_index=0
        self.approval_action=None;self.approval_details=False;self.saved_scroll=None
        self.voice_enabled=False;self.voice_available=False;self.voice_detail='';self.voice_stop_reason=''
        self.voice_level={'fraction':0.,'clipped':False};self.voice_elapsed=0.;self.voice_limit=20.
        self.editor=BufferControl(buffer=self.draft,input_processors=[ConditionalProcessor(
            AfterInput(self.placeholder),filter=Condition(lambda:not self.draft.text))])
        self.chooser=BufferControl(buffer=self.choice)
        self.draft.on_text_changed+=lambda _:setattr(self,'notice','')
        self.model_control=FormattedTextControl(self.model_choices,focusable=True,
            get_cursor_position=lambda:Point(0,self.model_index))
        body_control=FormattedTextControl(self.conversation_text,show_cursor=False,
            get_cursor_position=lambda:Point(0,max(0,min(self.line_count-1,
                self.line_count-1 if self.scroll_cursor is None else self.scroll_cursor))))
        self.body=Window(body_control,wrap_lines=False,always_hide_cursor=True,get_vertical_scroll=self.scroll_position,
            ignore_content_width=True,ignore_content_height=True)
        model=Condition(lambda:self.kind=='models')
        choice=Condition(lambda:self.kind in ('approval','choice'))
        capturing=Condition(lambda:self.voice_panel_phase() in CAPTURE_PHASES)
        editor=Window(self.editor,height=Dimension(min=1,max=5),wrap_lines=True,dont_extend_height=True,
            style='class:composer',get_line_prefix=lambda line,wrap:[('class:composer-marker','> ' if line==0 and wrap==0 else '  ')])
        compose=HSplit([Window(height=1,style='class:composer'),
            Window(FormattedTextControl(self.voice_panel),height=self.voice_panel_height,
                wrap_lines=False,style='class:composer',always_hide_cursor=True),
            ConditionalContainer(editor,filter=~choice & ~capturing),
            ConditionalContainer(HSplit([
                Window(FormattedTextControl(lambda:self.choice_prompt),wrap_lines=True,dont_extend_height=True,style='class:composer'),
                Window(self.chooser,height=1,style='class:composer',get_line_prefix=lambda *_:[('class:composer-marker','> ')]),
            ]),filter=choice),Window(height=1,style='class:composer')])
        picker=HSplit([
            Window(FormattedTextControl([('class:muted',' Choose model')]),height=1,style='class:composer'),
            Window(self.model_control,height=lambda:Dimension(min=1,max=6,preferred=max(1,min(6,len(self.model_items)))),style='class:composer'),
        ])
        root=HSplit([VSplit([Window(width=1),self.body,Window(width=1)]),
            ConditionalContainer(compose,filter=~model),ConditionalContainer(picker,filter=model),
            Window(FormattedTextControl(self.footer),height=1)])
        keys=self.bindings();self.bind_view(keys,model)
        self.app=Application(layout=Layout(root,focused_element=self.editor),key_bindings=keys,
            full_screen=True,erase_when_done=True,mouse_support=False,refresh_interval=.125,
            style=STYLE if color else Style.from_dict({}),
            color_depth=ColorDepth.DEPTH_8_BIT if color else ColorDepth.DEPTH_1_BIT,input=input,output=output)

    def bind_view(self,keys,model):
        @keys.add('f2')
        def choose(event):
            if self.pending is not None and self.kind=='chat' and not self.pending.done():
                future,self.pending=self.pending,None;self.kind=None
                self.set_phase('working');future.set_result('/model')
            else:self.notice='Models are available at the typed prompt'
        @keys.add('up',filter=model)
        def previous(event):self.model_index=max(0,self.model_index-1)
        @keys.add('down',filter=model)
        def next_(event):self.model_index=min(len(self.model_items)-1,self.model_index+1)
        @keys.add('escape',filter=model)
        @keys.add('escape','enter',filter=model)
        def back(event):self.submit_model(False)
        @keys.add('tab',filter=Condition(lambda:self.kind=='approval'))
        def details(event):
            self.approval_details=not self.approval_details
            if self.approval_details:self.saved_scroll=self.scroll_cursor;self.scroll_cursor=0
            else:self.scroll_cursor=self.saved_scroll
        @keys.add('escape',filter=Condition(lambda:self.kind=='approval' and self.approval_details))
        def close_details(event):self.approval_details=False;self.scroll_cursor=self.saved_scroll
        for index in range(9):
            def number(event,index=index):
                if index<len(self.model_items):self.model_index=index
            keys.add(str(index+1),filter=model)(number)
        @keys.add('pageup')
        def up(event):
            height=self.body.render_info.window_height if self.body.render_info else 10
            self.scroll_cursor=max(0,(self.line_count-1 if self.scroll_cursor is None else self.scroll_cursor)-max(1,height-1))
        @keys.add('pagedown')
        def down(event):
            if self.scroll_cursor is not None:
                height=self.body.render_info.window_height if self.body.render_info else 10
                self.scroll_cursor+=max(1,height-1)
                if self.scroll_cursor>=self.line_count-1:self.scroll_cursor=None

    def submit_model(self,apply):
        if self.pending is None or self.pending.done():return
        answer=self.model_items[self.model_index]['id'] if apply and self.model_items else ''
        future,self.pending=self.pending,None;self.kind=None
        self.app.layout.focus(self.editor);self.set_phase('waiting');future.set_result(answer)

    def model_choices(self):
        width=max(1,self.app.output.get_size().columns);parts=[]
        for index,item in enumerate(self.model_items):
            identifier=item['id'];prefix=f'{">" if index==self.model_index else " "} {index+1}{"*" if item.get("selected") else " "} '
            label=identifier if len(prefix+identifier)<width else identifier.rsplit('/',1)[-1]
            label=wrapped(label,max(1,width-len(prefix)-1))[0]
            text=prefix+label
            parts.append(('class:selection' if index==self.model_index else 'class:composer',text+' '*max(0,width-len(text))))
            if index<len(self.model_items)-1:parts.append(('','\n'))
        return FormattedText(parts)

    def scroll_position(self,window):
        height=window.render_info.window_height if window.render_info else 1
        anchor=self.line_count-1 if self.scroll_cursor is None else self.scroll_cursor
        return max(0,min(self.line_count-1,anchor)-height+1)

    def placeholder(self):
        value=('Enter finishes recording' if self.phase=='listening' else 'Please wait…' if self.draft.read_only() else
               'Draft your next message' if self.pending is None else
               'Type a message, or Enter resumes voice' if self.voice_available and self.phase in PAUSED_PHASES else
               'Ask Torque to do something')
        return [('class:placeholder',value)]

    def footer(self):
        if self.kind=='models':text='↑↓ choose · Enter select · Esc back · * current'
        elif self.scroll_cursor is not None:text='History · PgDn returns to the latest message'
        elif self.phase=='stopping':text='Stopping · waiting for cleanup'
        elif self.kind=='approval':text='Approval · y/N · Enter decides · Tab details'
        elif self.kind=='review':text='Edit · Enter sends · Ctrl-C discards'
        elif self.voice_panel_phase()=='listening':text='Enter finishes · Ctrl-C pauses'
        elif self.voice_panel_phase() in CAPTURE_PHASES:text='Ctrl-C pauses'
        elif self.voice_available and self.phase in PAUSED_PHASES:text='Enter resumes · type to chat · /help'
        elif self.pending is not None:text='Ready · Enter sends · Alt-Enter newline · F2 models'
        else:text='Draft stays unsent · Ctrl-C stops'
        if self.notice and self.scroll_cursor is None:text=self.notice
        return [('class:muted',wrapped(text,max(1,self.app.output.get_size().columns-1))[0])]

    def remember(self,message):
        self.messages.append(message)
        while len(self.messages)>400 or sum(len(m.text) for m in self.messages)>256000:
            if len(self.messages)==1:
                self.messages[0].text='[Earlier display text trimmed]\n'+self.messages[0].text[-64000:];break
            self.messages.pop(0);self.trimmed+=1
        self.app.invalidate()

    async def display_text(self,text,*,accent=False,role=None):
        if role=='assistant':
            if self.assistant_message is None:
                self.assistant_message=Message('assistant','');self.remember(self.assistant_message)
            self.assistant_message.text+=text
        elif accent:
            self.assistant_message=None;self.turn_started=time.monotonic();self.scroll_cursor=None
            self.remember(Message('user',text.removeprefix('> ').rstrip('\n')))
        elif text.strip():self.remember(Message('note',text.rstrip('\n')))
        self.app.invalidate()

    def restore_activity(self,value):
        if value.get('schema')!=1 or value.get('epoch')!=self.state_data.get('epoch'):return
        identity=value.get('turn_id')
        if not identity:return
        if identity!=self.trace_id or value.get('epoch')!=self.trace_epoch:
            self.trace_id=identity;self.trace_epoch=value.get('epoch');self.trace=Activity()
            self.assistant_message=None
            self.trace_message=Message('activity','');self.remember(self.trace_message)
        self.trace.restore(value);self.trace_message.text=self.trace.text()
        if value.get('closed') and self.assistant_message is not None:
            self.assistant_message.elapsed=max(0,int(time.monotonic()-self.turn_started))
        self.app.invalidate()

    def conversation_text(self):
        width=max(4,self.app.output.get_size().columns-2);parts=[]
        if self.kind=='approval' and self.approval_details and self.approval_action:
            action=self.approval_action;args=action.get('arguments',{})
            text='Exact action · '+str(action.get('tool','tool'))+'\n'
            if action.get('tool')=='write_file' and isinstance(args.get('content'),str):
                content=''.join(c if c.isprintable() or c in '\n\t' else '\\u'+format(ord(c),'04x') for c in args['content'])
                text+='Path: '+json.dumps(args.get('path',''),ensure_ascii=False)+'\n\n'+content
            else:text+=json.dumps(args,ensure_ascii=False,indent=2)
            parts=[('class:muted',line+'\n') for line in wrapped(text,width)]
            self.line_count=sum(value.count('\n') for _,value in parts)+1
            return FormattedText(parts)
        if self.show_header:
            parts.extend(torque_banner(width,self.app.output.get_size().rows))
            state=self.state_data;path=state.get('workspace','')
            from pathlib import Path
            home=str(Path.home())
            if path==home or path.startswith(home+'/'):path='~'+path[len(home):]
            device=state.get('device',{})
            parts.extend(session_header(state.get('model','Torque'),path,
                'ready' if device.get('ready') else str(device.get('error') or 'unavailable'),width))
            parts.append(('','\n'))
        if self.trimmed:parts.append(('class:muted','Earlier display text trimmed; engine history is retained.\n\n'))
        if self.trace_message is not None:self.trace_message.text=self.trace.text()
        for message in self.messages:
            if message.role=='user':
                parts.append(('class:user',' '*width+'\n'))
                for index,line in enumerate(wrapped(message.text,max(1,width-4))):
                    from prompt_toolkit.utils import get_cwidth
                    parts.extend([('class:user',' '),('class:user-marker','> ' if index==0 else '  '),
                        ('class:user',line+' '*max(0,width-3-get_cwidth(line))+'\n')])
                parts.append(('class:user',' '*width+'\n'));parts.append(('','\n'))
            else:
                for index,line in enumerate(wrapped(message.text,max(1,width-2))):
                    style=('class:accent' if message.role=='activity' and line[:1] and line[0] in FRAMES else
                           'class:warning' if message.role=='activity' and line.startswith('✗') else
                           'class:muted' if message.role in ('note','activity') else '')
                    parts.extend([('class:muted','• ' if message.role=='assistant' and index==0 else '  '),(style,line+'\n')])
                if message.elapsed is not None:parts.append(('class:muted',f'\n  Worked for {message.elapsed}s\n'))
                parts.append(('','\n'))
        if self.live:parts.append(('',self.live+'\n'))
        active=any(row.status=='active' for row in self.trace.rows.values())
        if self.pending is None and self.phase not in ('receiving','streaming','waiting') and not active and not self.voice_panel_phase():
            labels={'working':'Working','loading':'Loading speech model','preparing':'Microphone preparing',
                'opening':'Opening sweep →','listening':'Listening · Enter finishes','closing':'Recording ended ←',
                'recognizing':'Recognizing speech','stopping':'Stopping · waiting for cleanup'}
            if self.phase in labels:
                elapsed=max(0,int(time.monotonic()-self.started));glyph=FRAMES[int(time.monotonic()*8)%len(FRAMES)]
                parts.append(('class:accent',f'  {glyph} {labels[self.phase]} · {elapsed}s\n'))
        self.line_count=max(1,sum(text.count('\n') for _,text in parts)+1)
        return FormattedText(parts)
