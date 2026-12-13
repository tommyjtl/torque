"""Explicit, narrow operator grant for the Phase 2 triangle experiment."""
import math
from scene import normalized_points


KINDS={'launch_app','select_paint','draw_path','save_document','finish','abort'}
FIELDS={'observation_id','kind','app_id','points','duration','note'}


def decision(value):
    """Treat provider output as untrusted data, with no coercion or extra fields."""
    if not isinstance(value,dict) or set(value)!=FIELDS:raise ValueError('Decision fields differ from the allowed schema')
    if not isinstance(value['observation_id'],str) or len(value['observation_id'])!=32:raise ValueError('Invalid observation ID')
    if value['kind'] not in KINDS:raise PermissionError('Desktop operation is outside this experiment')
    if not isinstance(value['note'],str) or len(value['note'])>160 or any(ord(c)<32 for c in value['note']):raise ValueError('Invalid short decision note')
    kind=value['kind']
    if kind=='launch_app':
        if value['app_id']!='project:rgbpaint':raise PermissionError('Only the private rgbPaint bundle is authorized')
    elif value['app_id'] is not None:raise ValueError('App ID is only valid for launch_app')
    if kind=='draw_path':
        points=value['points'];duration=value['duration']
        if not isinstance(points,list) or not 4<=len(points)<=64:raise ValueError('A bounded closed path is required')
        normalized_points((0,0,360,240),points)
        if any(not .08<=p<=.92 for point in points for p in point):raise PermissionError('Drawing must stay inside the canvas margin')
        if type(duration) not in (int,float) or not math.isfinite(duration) or not .3<=duration<=3:raise ValueError('Stroke duration must be 0.3..3 seconds')
    elif value['points'] is not None or value['duration'] is not None:raise ValueError('Path parameters are only valid for draw_path')
    return value


def triangle(points):
    """Independently check the generated path describes a non-degenerate triangle."""
    if len(points)!=4 or math.dist(points[0],points[-1])>.012:raise ValueError('The task requires one closed triangle with three corners')
    a,b,c=points[:3]
    area=abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2
    if area<.035 or min(math.dist(a,b),math.dist(b,c),math.dist(c,a))<.15:raise ValueError('Triangle is too small or degenerate')
    return area


class PaintTaskPolicy:
    """A user --execute grant, not an fx/production permission replacement."""
    def __init__(self,authorized=False):
        self.authorized=authorized;self.launched=False;self.paint_selected=False
        self.path=None;self.saved=False;self.finished=False;self.accepted=0

    def check(self,value):
        decision(value)
        if not self.authorized:raise PermissionError('The operator has not authorized desktop execution')
        if self.finished or self.accepted>=8:raise PermissionError('The bounded task grant has ended')
        kind=value['kind']
        if kind=='abort':return
        if kind=='launch_app':
            if self.launched:raise PermissionError('This grant can launch one new app only')
            return
        if not self.launched:raise PermissionError('Launch the registered app first')
        if kind=='select_paint' and self.path is not None:raise PermissionError('Tool changes after drawing are outside this task')
        if kind=='draw_path':
            if not self.paint_selected or self.path is not None:raise PermissionError('Select paint before the single authorized stroke')
            triangle(value['points'])
        if kind=='save_document' and (self.path is None or self.saved):raise PermissionError('Save is allowed once after drawing')
        if kind=='finish' and not self.saved:raise PermissionError('Finish requires a verified saved drawing')

    def commit(self,value):
        """Advance only after dispatch/verification succeeds; never replay partial input."""
        self.accepted+=1;kind=value['kind']
        if kind=='launch_app':self.launched=True
        elif kind=='select_paint':self.paint_selected=True
        elif kind=='draw_path':self.path=value['points']
        elif kind=='save_document':self.saved=True
        elif kind in ('finish','abort'):self.finished=True


def verify_triangle(frame,points):
    """Check saved ink against independently validated model-generated geometry."""
    triangle(points)
    if (frame.width,frame.height)!=(360,240):raise RuntimeError('Saved canvas dimensions changed')
    raw=frame.rgb;width=frame.width;height=frame.height
    ink={(x,y) for y in range(height) for x in range(width)
         if min(raw[(y*width+x)*3:(y*width+x+1)*3])<180}
    if not 100<=len(ink)<=width*height*.12:raise RuntimeError('Saved triangle is empty or overfilled')
    path=normalized_points((0,0,width,height),points);samples=[]
    for (ax,ay),(bx,by) in zip(path,path[1:]):
        length=max(abs(ax-bx),abs(ay-by))
        samples.extend((round(ax+(bx-ax)*i/length),round(ay+(by-ay)*i/length)) for i in range(length+1))
    def nearby(point,candidates,radius):
        x,y=point
        return any((xx,yy) in candidates for yy in range(y-radius,y+radius+1) for xx in range(x-radius,x+radius+1))
    coverage=sum(nearby(p,ink,5) for p in samples)/len(samples)
    expected=set(samples);precision=sum(nearby(p,expected,5) for p in ink)/len(ink)
    if coverage<.95 or precision<.95:raise RuntimeError('Saved ink does not match the generated triangle')
    return {'ink_pixels':len(ink),'path_coverage':round(coverage,4),'ink_precision':round(precision,4),
            'normalized_area':round(triangle(points),4),'width':width,'height':height}
