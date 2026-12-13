"""Bounded XTEST input for the Phase 0 operator-controlled experiment."""
import ctypes as c
import ctypes.util
import math
import time


def checked_wait(seconds,guard=None):
    end=time.monotonic()+seconds
    while True:
        if guard:guard()
        remaining=end-time.monotonic()
        if remaining<=0:return
        time.sleep(min(.01,remaining))


def interpolate(points,duration,hz=60):
    if not 2<=len(points)<=256 or not .05<=duration<=5 or not 10<=hz<=120:
        raise ValueError('Use 2..256 points, 0.05..5 seconds and 10..120 Hz')
    if any(len(p)!=2 or any(not math.isfinite(v) for v in p) for p in points):raise ValueError('Invalid path')
    lengths=[math.dist(a,b) for a,b in zip(points,points[1:])];total=sum(lengths)
    if total<=0:raise ValueError('Path has no length')
    count=max(1,math.ceil(duration*hz));segment=0;before=0.
    for i in range(count+1):
        distance=total*i/count
        while segment<len(lengths)-1 and distance>before+lengths[segment]:
            before+=lengths[segment];segment+=1
        fraction=(distance-before)/lengths[segment] if lengths[segment] else 0.
        a,b=points[segment],points[segment+1]
        yield duration*i/count,tuple(round(a[j]+(b[j]-a[j])*fraction) for j in (0,1))


class X11:
    def __init__(self):
        self.x=c.CDLL(ctypes.util.find_library('X11'));self.t=c.CDLL(ctypes.util.find_library('Xtst'))
        signatures={
            'XOpenDisplay':([c.c_char_p],c.c_void_p),'XDefaultRootWindow':([c.c_void_p],c.c_ulong),
            'XCloseDisplay':([c.c_void_p],c.c_int),'XFlush':([c.c_void_p],c.c_int),
            'XInternAtom':([c.c_void_p,c.c_char_p,c.c_int],c.c_ulong),
            'XStringToKeysym':([c.c_char_p],c.c_ulong),
            'XKeysymToKeycode':([c.c_void_p,c.c_ulong],c.c_ubyte),
            'XGetWindowProperty':([c.c_void_p,c.c_ulong,c.c_ulong,c.c_long,c.c_long,c.c_int,c.c_ulong,
                c.POINTER(c.c_ulong),c.POINTER(c.c_int),c.POINTER(c.c_ulong),c.POINTER(c.c_ulong),c.POINTER(c.POINTER(c.c_ubyte))],c.c_int),
            'XFree':([c.c_void_p],c.c_int),
            'XGetGeometry':([c.c_void_p,c.c_ulong,c.POINTER(c.c_ulong),c.POINTER(c.c_int),c.POINTER(c.c_int),
                c.POINTER(c.c_uint),c.POINTER(c.c_uint),c.POINTER(c.c_uint),c.POINTER(c.c_uint)],c.c_int),
            'XTranslateCoordinates':([c.c_void_p,c.c_ulong,c.c_ulong,c.c_int,c.c_int,c.POINTER(c.c_int),c.POINTER(c.c_int),c.POINTER(c.c_ulong)],c.c_int),
            'XQueryPointer':([c.c_void_p,c.c_ulong,c.POINTER(c.c_ulong),c.POINTER(c.c_ulong),c.POINTER(c.c_int),c.POINTER(c.c_int),c.POINTER(c.c_int),c.POINTER(c.c_int),c.POINTER(c.c_uint)],c.c_int),
            'XQueryKeymap':([c.c_void_p,c.c_void_p],c.c_int),
            'XDisplayKeycodes':([c.c_void_p,c.POINTER(c.c_int),c.POINTER(c.c_int)],c.c_int),
            'XGetKeyboardMapping':([c.c_void_p,c.c_ubyte,c.c_int,c.POINTER(c.c_int)],c.POINTER(c.c_ulong)),
        }
        for name,(args,result) in signatures.items():
            fn=getattr(self.x,name);fn.argtypes=args;fn.restype=result
        self.t.XTestFakeMotionEvent.argtypes=[c.c_void_p,c.c_int,c.c_int,c.c_int,c.c_ulong]
        self.t.XTestFakeButtonEvent.argtypes=[c.c_void_p,c.c_uint,c.c_int,c.c_ulong]
        self.t.XTestFakeKeyEvent.argtypes=[c.c_void_p,c.c_uint,c.c_int,c.c_ulong]
        self.x.XSetErrorHandler.argtypes=[c.c_void_p];self.x.XSetErrorHandler.restype=c.c_void_p
        self.error_handler=c.CFUNCTYPE(c.c_int,c.c_void_p,c.c_void_p)(lambda *_:0)
        self.previous_handler=self.x.XSetErrorHandler(c.cast(self.error_handler,c.c_void_p))
        self.display=self.x.XOpenDisplay(None)
        if not self.display:raise RuntimeError('Cannot connect to the authorized X11 display')
        self.root=self.x.XDefaultRootWindow(self.display);self.held=False;self.keys=[];self.expected_pointer=None
    def active(self):
        atom=self.x.XInternAtom(self.display,b'_NET_ACTIVE_WINDOW',False)
        actual=c.c_ulong();format_=c.c_int();count=c.c_ulong();remaining=c.c_ulong();data=c.POINTER(c.c_ubyte)()
        status=self.x.XGetWindowProperty(self.display,self.root,atom,0,1,False,0,
            c.byref(actual),c.byref(format_),c.byref(count),c.byref(remaining),c.byref(data))
        try:return c.cast(data,c.POINTER(c.c_ulong))[0] if status==0 and count.value and format_.value==32 else 0
        finally:
            if data:self.x.XFree(data)
    def cardinals(self,window,name,count):
        atom=self.x.XInternAtom(self.display,name.encode('ascii'),False)
        actual=c.c_ulong();format_=c.c_int();length=c.c_ulong();remaining=c.c_ulong();data=c.POINTER(c.c_ubyte)()
        status=self.x.XGetWindowProperty(self.display,window,atom,0,count,False,0,
            c.byref(actual),c.byref(format_),c.byref(length),c.byref(remaining),c.byref(data))
        try:
            cardinal=self.x.XInternAtom(self.display,b'CARDINAL',False)
            if status or actual.value!=cardinal or format_.value!=32 or length.value!=count or remaining.value:return None
            return tuple(c.cast(data,c.POINTER(c.c_ulong))[i] for i in range(count))
        finally:
            if data:self.x.XFree(data)
    def pid(self,window):
        values=self.cardinals(window,'_NET_WM_PID',1)
        return values[0] if values and 0<values[0]<2**31 else None
    def frame_geometry(self,window):
        extents=self.cardinals(window,'_NET_FRAME_EXTENTS',4)
        if extents is None or any(value>256 for value in extents):return None
        x,y,width,height=self.geometry(window);left,right,top,bottom=extents
        return x-left,y-top,width+left+right,height+top+bottom
    def geometry(self,window):
        root=c.c_ulong();x=c.c_int();y=c.c_int();w=c.c_uint();h=c.c_uint();border=c.c_uint();depth=c.c_uint()
        if not self.x.XGetGeometry(self.display,window,c.byref(root),c.byref(x),c.byref(y),c.byref(w),c.byref(h),c.byref(border),c.byref(depth)):
            raise RuntimeError('Target window disappeared')
        child=c.c_ulong()
        if window!=self.root:self.x.XTranslateCoordinates(self.display,window,self.root,0,0,c.byref(x),c.byref(y),c.byref(child))
        return x.value,y.value,w.value,h.value
    def pointer(self):
        root=c.c_ulong();child=c.c_ulong();rx=c.c_int();ry=c.c_int();wx=c.c_int();wy=c.c_int();mask=c.c_uint()
        self.x.XQueryPointer(self.display,self.root,c.byref(root),c.byref(child),c.byref(rx),c.byref(ry),c.byref(wx),c.byref(wy),c.byref(mask))
        return rx.value,ry.value,mask.value
    def buttons(self):return self.pointer()[2]
    def pressed_keys(self):
        data=(c.c_ubyte*32)();self.x.XQueryKeymap(self.display,data)
        return {i*8+bit for i,byte in enumerate(data) for bit in range(8) if byte&(1<<bit)}
    def require_target(self,window,geometry):
        if self.active()!=window:raise RuntimeError('Focus changed; input stopped')
        if self.geometry(window)!=geometry:raise RuntimeError('Window geometry changed; input stopped')
    def motion(self,x,y):
        if not self.t.XTestFakeMotionEvent(self.display,-1,x,y,0):raise RuntimeError('XTEST motion was refused')
        self.x.XFlush(self.display)
        self.expected_pointer=(x,y)
    def release(self):
        if self.held:
            self.t.XTestFakeButtonEvent(self.display,1,False,0);self.x.XFlush(self.display);self.held=False
        for code in reversed(self.keys):self.t.XTestFakeKeyEvent(self.display,code,False,0)
        if self.keys:self.x.XFlush(self.display);self.keys.clear()
    def draw(self,window,points,duration,guard=None):
        geometry=self.geometry(window);self.require_target(window,geometry)
        if guard:guard()
        if self.buttons() & (0x1f00|1|4|8|64):raise RuntimeError('User is holding input; no gesture started')
        screen=self.geometry(self.root);x,y,w,h=geometry
        if any(not(x<=px<x+w and y<=py<y+h and 0<=px<screen[2] and 0<=py<screen[3]) for px,py in points):
            raise ValueError('Path is outside the target window or screen')
        trajectory=list(interpolate(points,duration));steps=0
        try:
            # Give an emulated app a frame to consume the start position and
            # button-down before streaming motion. No model is in this loop.
            self.motion(*trajectory[0][1]);checked_wait(.08,guard)
            self.require_target(window,geometry);self.held=True
            if not self.t.XTestFakeButtonEvent(self.display,1,True,0):raise RuntimeError('XTEST button was refused')
            self.x.XFlush(self.display);checked_wait(.08,guard);started=time.monotonic()
            for at,point in trajectory:
                delay=started+at-time.monotonic()
                if delay>0:checked_wait(delay,guard)
                if guard:guard()
                self.require_target(window,geometry);self.motion(*point);steps+=1
            return {'elapsed_ms':round((time.monotonic()-started)*1000,2),'motion_events':steps,'requested_ms':duration*1000}
        finally:self.release()
    def click(self,window,x,y,modifiers=(),guard=None):
        geometry=self.geometry(window);self.require_target(window,geometry)
        left,top,width,height=geometry
        if not(left<=x<left+width and top<=y<top+height):raise ValueError('Click is outside the target window')
        if self.buttons() & (0x1f00|1|4|8|32|64|128):raise RuntimeError('User is holding input; no click started')
        if guard:guard()
        if len(modifiers)>3:raise ValueError('At most three click modifiers')
        codes=[self.x.XKeysymToKeycode(self.display,self.x.XStringToKeysym(name.encode('ascii'))) for name in modifiers]
        if any(not code for code in codes) or len(set(codes))!=len(codes):raise ValueError('Unknown or repeated modifier')
        try:
            self.motion(x,y);checked_wait(.06,guard);self.require_target(window,geometry)
            for code in codes:
                self.keys.append(code)
                if not self.t.XTestFakeKeyEvent(self.display,code,True,0):raise RuntimeError('XTEST modifier was refused')
            self.held=True
            if not self.t.XTestFakeButtonEvent(self.display,1,True,0):raise RuntimeError('XTEST button was refused')
            self.x.XFlush(self.display);checked_wait(.15,guard)
            return {'clicked':True,'x':x,'y':y}
        finally:self.release()
    def hotkey(self,window,names,guard=None):
        if not 1<=len(names)<=4:raise ValueError('Use one key or a chord of at most four keys')
        codes=[self.x.XKeysymToKeycode(self.display,self.x.XStringToKeysym(name.encode('ascii'))) for name in names]
        if not all(codes) or len(set(codes))!=len(codes):raise ValueError('Unknown or repeated key')
        self.require_target(window,self.geometry(window))
        if self.buttons() & (0x1f00|1|4|8|32|64|128):raise RuntimeError('User is holding input; no key sent')
        if guard:guard()
        try:
            for code in codes:
                self.keys.append(code)
                if not self.t.XTestFakeKeyEvent(self.display,code,True,0):raise RuntimeError('XTEST key was refused')
            self.x.XFlush(self.display);checked_wait(.08,guard)
            return {'key_events':len(codes)*2}
        finally:self.release()
    def ascii_mapping(self):
        # Only the single US group is accepted in this first text adapter.
        atom=self.x.XInternAtom(self.display,b'_XKB_RULES_NAMES',False)
        actual=c.c_ulong();format_=c.c_int();count=c.c_ulong();remaining=c.c_ulong();data=c.POINTER(c.c_ubyte)()
        self.x.XGetWindowProperty(self.display,self.root,atom,0,1024,False,0,
            c.byref(actual),c.byref(format_),c.byref(count),c.byref(remaining),c.byref(data))
        try:rules=c.string_at(data,count.value).split(b'\0') if data and format_.value==8 else []
        finally:
            if data:self.x.XFree(data)
        if len(rules)<3 or rules[2]!=b'us':raise RuntimeError('Text adapter requires a verified single US keyboard layout')
        low=c.c_int();high=c.c_int();columns=c.c_int();self.x.XDisplayKeycodes(self.display,c.byref(low),c.byref(high))
        values=self.x.XGetKeyboardMapping(self.display,low.value,high.value-low.value+1,c.byref(columns))
        try:
            raw=tuple(values[i] for i in range((high.value-low.value+1)*columns.value))
            mapping={}
            for code in range(low.value,high.value+1):
                for level in (0,1):
                    if level>=columns.value:continue
                    symbol=raw[(code-low.value)*columns.value+level]
                    if 32<=symbol<=126:mapping.setdefault(chr(symbol),(code,bool(level)))
            return mapping,raw
        finally:self.x.XFree(values)
    def type_text(self,window,text,guard=None):
        if not isinstance(text,str) or not 0<len(text)<=160 or any(not 32<=ord(ch)<=126 for ch in text):
            raise ValueError('Text must contain 1..160 printable ASCII characters; no implicit Enter')
        mapping,signature=self.ascii_mapping()
        if any(ch not in mapping for ch in text):raise RuntimeError('Text is not represented in the active keymap')
        if self.buttons()&2:raise RuntimeError('Caps Lock is active; no text sent')
        shift=self.x.XKeysymToKeycode(self.display,self.x.XStringToKeysym(b'Shift_L'))
        geometry=self.geometry(window)
        try:
            for char in text:
                self.require_target(window,geometry)
                if guard:guard()
                if self.ascii_mapping()[1]!=signature:raise RuntimeError('Keyboard mapping changed; text may be partial')
                code,shifted=mapping[char]
                for key in ([shift,code] if shifted else [code]):
                    self.keys.append(key)
                    if not self.t.XTestFakeKeyEvent(self.display,key,True,0):raise RuntimeError('XTEST text key was refused')
                self.x.XFlush(self.display);checked_wait(.008,guard);self.release()
            return {'characters_dispatched':len(text),'verified':False}
        finally:self.release()
    def close(self):
        self.release()
        if self.display:self.x.XCloseDisplay(self.display);self.display=None
        self.x.XSetErrorHandler(self.previous_handler)
    def __enter__(self):return self
    def __exit__(self,*_):self.close()
