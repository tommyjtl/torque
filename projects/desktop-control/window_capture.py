"""Focused client backing-pixmap capture; overlays are absent, not painted over."""
import binascii
import ctypes as c
import ctypes.util
import struct
import zlib
from x11_executor import X11


class XImage(c.Structure):
    _fields_=[('width',c.c_int),('height',c.c_int),('xoffset',c.c_int),('format',c.c_int),
        ('data',c.c_void_p),('byte_order',c.c_int),('bitmap_unit',c.c_int),('bitmap_bit_order',c.c_int),
        ('bitmap_pad',c.c_int),('depth',c.c_int),('bytes_per_line',c.c_int),('bits_per_pixel',c.c_int),
        ('red_mask',c.c_ulong),('green_mask',c.c_ulong),('blue_mask',c.c_ulong)]

class Visual(c.Structure):
    _fields_=[('ext_data',c.c_void_p),('visual_id',c.c_ulong),('visual_class',c.c_int),
        ('red_mask',c.c_ulong),('green_mask',c.c_ulong),('blue_mask',c.c_ulong),('bits_per_rgb',c.c_int),('map_entries',c.c_int)]

class Attributes(c.Structure):
    _fields_=[('x',c.c_int),('y',c.c_int),('width',c.c_int),('height',c.c_int),('border_width',c.c_int),('depth',c.c_int),
        ('visual',c.POINTER(Visual)),('root',c.c_ulong),('window_class',c.c_int),('bit_gravity',c.c_int),('win_gravity',c.c_int),
        ('backing_store',c.c_int),('backing_planes',c.c_ulong),('backing_pixel',c.c_ulong),('save_under',c.c_int),
        ('colormap',c.c_ulong),('map_installed',c.c_int),('map_state',c.c_int),('all_event_masks',c.c_long),
        ('your_event_mask',c.c_long),('do_not_propagate_mask',c.c_long),('override_redirect',c.c_int),('screen',c.c_void_p)]


def png(width,height,rgb):
    def chunk(kind,data):return struct.pack('>I',len(data))+kind+data+struct.pack('>I',binascii.crc32(kind+data)&0xffffffff)
    rows=b''.join(b'\0'+rgb[y*width*3:(y+1)*width*3] for y in range(height))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(rows,3))+chunk(b'IEND',b'')


class WindowCapture:
    def __init__(self,driver):self.driver=driver
    def screenshot(self,window_id,path):
        driver=self.driver
        if driver.active()!=window_id:raise RuntimeError('Capture target is not focused')
        x,y,w,h=driver.geometry(window_id);_,_,sw,sh=driver.geometry(driver.root)
        left,top=max(0,x),max(0,y);width,height=min(sw,x+w)-left,min(sh,y+h)-top
        if not 0<width<=1280 or not 0<height<=1280:raise RuntimeError('Window capture is outside the size budget')
        composite=c.CDLL(ctypes.util.find_library('Xcomposite'))
        composite.XCompositeQueryVersion.argtypes=[c.c_void_p,c.POINTER(c.c_int),c.POINTER(c.c_int)]
        composite.XCompositeQueryVersion.restype=c.c_int
        major=c.c_int();minor=c.c_int()
        if not composite.XCompositeQueryVersion(driver.display,c.byref(major),c.byref(minor)) or (major.value,minor.value)<(0,2):raise RuntimeError('Isolated XComposite window capture is unsupported')
        composite.XCompositeNameWindowPixmap.argtypes=[c.c_void_p,c.c_ulong];composite.XCompositeNameWindowPixmap.restype=c.c_ulong
        composite.XCompositeRedirectWindow.argtypes=[c.c_void_p,c.c_ulong,c.c_int]
        composite.XCompositeUnredirectWindow.argtypes=[c.c_void_p,c.c_ulong,c.c_int]
        driver.x.XSync.argtypes=[c.c_void_p,c.c_int]
        driver.x.XGetImage.argtypes=[c.c_void_p,c.c_ulong,c.c_int,c.c_int,c.c_uint,c.c_uint,c.c_ulong,c.c_int]
        driver.x.XGetImage.restype=c.POINTER(XImage)
        driver.x.XGetWindowAttributes.argtypes=[c.c_void_p,c.c_ulong,c.POINTER(Attributes)]
        attributes=Attributes()
        if not driver.x.XGetWindowAttributes(driver.display,window_id,c.byref(attributes)) or not attributes.visual:raise RuntimeError('Capture window visual is unavailable')
        visual=attributes.visual.contents
        driver.x.XDestroyImage.argtypes=[c.c_void_p];driver.x.XFreePixmap.argtypes=[c.c_void_p,c.c_ulong]
        # Xfce may redirect the frame rather than this client child. Request
        # automatic backing storage for this window only, and release our own
        # request afterward. Never alter the compositor or root redirection.
        composite.XCompositeRedirectWindow(driver.display,window_id,0);driver.x.XSync(driver.display,False)
        pixmap=composite.XCompositeNameWindowPixmap(driver.display,window_id);image=None
        try:
            image=driver.x.XGetImage(driver.display,pixmap,left-x,top-y,width,height,c.c_ulong(-1).value,2)
            if not image:raise RuntimeError('Isolated window capture unavailable; no desktop screenshot was substituted')
            value=image.contents
            # A pixmap has no visual: XGetImage legitimately returns zero RGB
            # masks. Use the source window's verified Visual instead.
            if value.bits_per_pixel!=32 or value.byte_order!=0 or (visual.red_mask,visual.green_mask,visual.blue_mask)!=(0xff0000,0xff00,0xff):raise RuntimeError('Unsupported isolated window pixel format')
            raw=c.string_at(value.data,value.bytes_per_line*height);rgb=bytearray(width*height*3)
            for row in range(height):
                pixels=raw[row*value.bytes_per_line:row*value.bytes_per_line+width*4]
                begin=row*width*3;end=begin+width*3
                rgb[begin:end:3]=pixels[2::4];rgb[begin+1:end:3]=pixels[1::4];rgb[begin+2:end:3]=pixels[0::4]
            if driver.active()!=window_id or driver.geometry(window_id)!=(x,y,w,h):raise RuntimeError('Window changed during isolated capture')
            data=png(width,height,rgb);path.write_bytes(data);path.chmod(0o600)
            return {'bytes':len(data),'overlay_excluded':True,'capture_source':'xcomposite-client-pixmap'}
        finally:
            if image:driver.x.XDestroyImage(image)
            if pixmap:driver.x.XFreePixmap(driver.display,pixmap)
            composite.XCompositeUnredirectWindow(driver.display,window_id,0);driver.x.XSync(driver.display,False)
