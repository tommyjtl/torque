"""Small Cairo presentation of the existing Thinking Orbs geometry and mic level."""
import math


class MiniOrb:
    def __init__(self,orb_factory):
        self.factory=orb_factory;self.engines={};self.mode=None;self.previous=None;self.changed=0.
        self.level=0.;self.last=None
    def update(self,mode,level,now):
        if self.mode!=mode:self.previous=self.mode;self.mode=mode;self.changed=now
        level=max(0.,min(1.,level)) if math.isfinite(level) else 0.
        # This changes the visual envelope only. It does not alter audio gain,
        # voice turn detection, playback or the model's interruption behavior.
        target=max(0.,min(1.,(level-.1)/.72))
        dt=1/30 if self.last is None else max(0.,min(.2,now-self.last));self.last=now
        tau=.045 if target>self.level else .18
        self.level+=(target-self.level)*(1-math.exp(-dt/tau))
    def frames(self,now):
        blend=max(0.,min(1.,(now-self.changed)/.22))
        modes=[(self.mode,blend if self.previous else 1.)]
        if self.previous and blend<1:modes.insert(0,(self.previous,1-blend))
        for mode,alpha in modes:
            if not mode or alpha<=0:continue
            if mode not in self.engines:self.engines[mode]=self.factory(mode,20)
            engine=self.engines[mode]
            yield engine.frame(now*engine.speed),alpha
    def paint(self,cr,cx,cy,now,color,show_microphone):
        cr.save();cr.rectangle(cx-22,cy-22,44,44);cr.clip()
        energy=self.level if show_microphone else 0.
        sx=1.85*(.88+.2*energy);sy=1.85*(.88+.34*energy)
        def point(x,y):return cx+(x-10)*sx,cy+(y-10)*sy
        for frame,opacity in self.frames(now):
            for x1,y1,x2,y2,white,alpha,width in frame.lines:
                cr.set_source_rgba(*color,min(1.,alpha*opacity*(1-white)*.85));cr.set_line_width(max(.5,width*1.7))
                cr.move_to(*point(x1,y1));cr.line_to(*point(x2,y2));cr.stroke()
            for x,y,_z,radius,white,alpha in frame.dots:
                brightness=max(.2,min(1.,1-white))
                cr.set_source_rgba(*(c*brightness for c in color),min(1.,alpha*opacity*(.68+.32*energy)))
                px,py=point(x,y);cr.arc(px,py,max(.45,radius*1.85*(1+.4*energy)),0,math.tau);cr.fill()
        cr.restore()
