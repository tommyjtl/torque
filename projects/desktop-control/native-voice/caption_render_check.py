"""Headless native caption rendering. Synthetic text; no window/audio/model."""
import argparse
import json
from pathlib import Path
from overlay_state import view,geometry,text_layout


def run(output):
    import cairo
    import gi
    gi.require_version('Pango','1.0');gi.require_version('PangoCairo','1.0')
    from gi.repository import Pango,PangoCairo
    output.mkdir(parents=True,exist_ok=True,mode=0o700)
    reports=[]
    for label,screen in [('wide',640),('narrow',320),('unicode',640)]:
        user=('Earlier request. '*60)+'Please draw a circle in the canvas.'
        assistant=('Earlier response. '*60)+'The action stopped before any stroke was sent.'
        if label=='unicode':
            user=('以前のメッセージ\n'*60)+'最新の依頼です。'
            assistant=('Réponse précédente.\n'*60)+'最新の結果: no stroke was sent.'
        scratch=cairo.ImageSurface(cairo.FORMAT_ARGB32,1,1);context=cairo.Context(scratch)
        def layout(value,width,size,max_lines=None):
            result=PangoCairo.create_layout(context);result.set_text(value,-1)
            return text_layout(result,Pango,width,size,max_lines)
        def measure(value,width,size):return layout(value,width,size).get_pixel_size()[1]
        value=view({'phase':'ready','input_text':user,'output_text':assistant},True,10)
        plan=geometry(value,screen,480,measure)
        surface=cairo.ImageSurface(cairo.FORMAT_ARGB32,plan['width'],plan['height']);cr=cairo.Context(surface)
        cr.set_source_rgb(25/255,26/255,35/255);cr.paint()
        cr.set_source_rgb(.68,.53,1);cr.set_line_width(3);cr.arc(32,plan['height']/2,18,0,6.283);cr.stroke()
        rows=[];top=max(11,(plan['height']-plan['content_height'])/2)
        for row in plan['rows']:
            item=layout(row['display_text'],plan['text_width'],row['size'],row['max_lines'])
            lines=item.get_line_count();assert lines<=2 and item.get_pixel_size()[1]<=row['height']
            for text,x,size,color in [(row['label'],68,11,(.59,.57,.66)),(row['display_text'],110,row['size'],(.89,.87,.92))]:
                painted=layout(text,40 if x==68 else plan['text_width'],size,None if x==68 else 2)
                cr.set_source_rgb(*color);cr.move_to(x,top+row['y']);PangoCairo.show_layout(cr,painted)
            rows.append({'key':row['key'],'line_count':lines,'display_ellipsized':row['display_text'].startswith('… '),'height':row['height']})
        path=output/(label+'.png');surface.write_to_png(str(path));path.chmod(0o600)
        assert value['user']==user and value['assistant']==assistant and plan['scroll_max']==0
        reports.append({'case':label,'width':plan['width'],'height':plan['height'],'rows':rows,'full_context_retained':True,'caption_scrolling':False})
    report={'headless':True,'synthetic_text':True,'voice_or_model_started':False,'cases':reports}
    (output/'render.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();run(args.output)
