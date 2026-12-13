"""Small deterministic image checks for the known blank-document benchmark."""
from dataclasses import dataclass
import hashlib
import re

_WHITE_TABLE=bytes(1 if value>=248 else 0 for value in range(256))
_WHITE_RUN=re.compile(b'\x01\x01\x01+')

class _Region:
    __slots__=('parent','left','top','right','bottom','count')
    def __init__(self,left,right,y):
        self.parent=None;self.left=left;self.right=right;self.top=self.bottom=y;self.count=right-left+1
    def root(self):
        node=self
        while node.parent is not None:
            if node.parent.parent is not None:node.parent=node.parent.parent
            node=node.parent
        return node
    def join(self,other):
        root=self.root();other=other.root()
        if root is other:return
        other.parent=root;root.left=min(root.left,other.left);root.right=max(root.right,other.right)
        root.top=min(root.top,other.top);root.bottom=max(root.bottom,other.bottom);root.count+=other.count

def _white_regions(frame):
    """Four-connected components, with memory bounded by active row runs."""
    previous=[];stride=frame.width*3
    for y in range(frame.height):
        row=frame.rgb[y*stride:(y+1)*stride].translate(_WHITE_TABLE);current=[];cursor=0
        for match in _WHITE_RUN.finditer(row):
            left=(match.start()+2)//3;end=match.end()//3
            if left>=end:continue
            region=_Region(left,end-1,y)
            while cursor<len(previous) and previous[cursor][1]<left:cursor+=1
            index=cursor
            while index<len(previous) and previous[index][0]<end:
                region.join(previous[index][2]);index+=1
            current.append((left,end-1,region))
        live={region.root() for _,_,region in current}
        for region in {region.root() for _,_,region in previous}-live:
            yield region.left,region.top,region.right-region.left+1,region.bottom-region.top+1,region.count
        previous=[(left,right,region.root()) for left,right,region in current]
    for region in {region.root() for _,_,region in previous}:
        yield region.left,region.top,region.right-region.left+1,region.bottom-region.top+1,region.count


@dataclass(frozen=True)
class Pixels:
    width:int
    height:int
    rgb:bytes

    def __post_init__(self):
        if not 0<self.width<=1280 or not 0<self.height<=1280 or len(self.rgb)!=self.width*self.height*3:
            raise ValueError('Invalid bounded RGB frame')

    @property
    def digest(self):return hashlib.sha256(self.rgb).hexdigest()


def decode(path):
    import gi
    gi.require_version('GdkPixbuf','2.0')
    from gi.repository import GdkPixbuf
    image=GdkPixbuf.Pixbuf.new_from_file(str(path));w=image.get_width();h=image.get_height()
    if w>1280 or h>1280:raise ValueError('Capture exceeds the frame budget')
    channels=image.get_n_channels();stride=image.get_rowstride();raw=image.get_pixels();rgb=bytearray(w*h*3)
    for y in range(h):
        row=raw[y*stride:y*stride+w*channels]
        if channels==3:rgb[y*w*3:(y+1)*w*3]=row
        else:
            for x in range(w):rgb[(y*w+x)*3:(y*w+x+1)*3]=row[x*channels:x*channels+3]
    return Pixels(w,h,bytes(rgb))


def find_page(frame,allow_clipped=False):
    """Largest connected white region; refuse ambiguous or clipped paper.

    This is a fixture-specific check, not general UI grounding. A closed outline
    can split the paper; its outside component still spans the page bounds.
    """
    candidates=[]
    for left,top,width,height,count in _white_regions(frame):
        if width>=140 and height>=100 and count>=12000 and count/(width*height)>.35:
            if allow_clipped or (left>0 and top>0 and left+width<frame.width and top+height<frame.height):candidates.append((width*height,(left,top,width,height)))
    candidates.sort(reverse=True)
    if not candidates:raise RuntimeError('No fully visible paper region found; observe the layout again')
    if len(candidates)>1 and candidates[1][0]>candidates[0][0]*.85:raise RuntimeError('Paper detection is ambiguous')
    return candidates[0][1]


def drawing_patch(region,aspect=4/3):
    """Fit a drawing coordinate frame inside the visible paper, not off-screen."""
    x,y,w,h=region
    if w/h>aspect:
        width=max(1,int(h*aspect));return (x+(w-width)//2,y,width,h)
    height=max(1,int(w/aspect));return (x,y+(h-height)//2,w,height)


def workspace_point(frame):
    """A fixture-specific neutral canvas point, excluding white paper/toolbars."""
    best=None;w,h=frame.width,frame.height
    for y in range(int(h*.4),int(h*.72),max(1,h//20)):
        start=None
        for x in range(20,w-10):
            pixel=frame.rgb[(y*w+x)*3:(y*w+x+1)*3]
            neutral=180<=min(pixel) and max(pixel)<=230 and max(pixel)-min(pixel)<=3
            if neutral and start is None:start=x
            if start is not None and (not neutral or x==w-11):
                end=x if not neutral else x+1
                if end-start>=80 and (best is None or end-start>best[0]):best=(end-start,(start+end)//2,y)
                start=None
    if best is None:raise RuntimeError('No safe neutral workspace patch found')
    return best[1]/(w-1),best[2]/(h-1)


def normalized_points(region,points):
    import math
    if not 2<=len(points)<=256:raise ValueError('A path needs 2..256 points')
    x,y,w,h=region
    result=[]
    for point in points:
        if len(point)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in point):
            raise ValueError('Coordinates must be normalized finite pairs')
        result.append((round(x+point[0]*(w-1)),round(y+point[1]*(h-1))))
    return result
