"""Compare the row-run detector with an independent pixel flood fill."""
import importlib.util
from pathlib import Path
import random
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]/'projects/desktop-control'
if not (ROOT/'scene.py').is_file():
    ROOT=next(p for p in Path(__file__).resolve().parents if (p/'scene.py').is_file())
sys.path.insert(0,str(ROOT))
from scene import Pixels,_white_regions,find_page

def reference(frame):
    white={index for index in range(frame.width*frame.height) if min(frame.rgb[index*3:index*3+3])>=248};regions=[]
    while white:
        first=white.pop();todo=[first];points=[]
        while todo:
            point=todo.pop();points.append(point);x=point%frame.width;y=point//frame.width
            for neighbor in (point-1 if x else -1,point+1 if x+1<frame.width else -1,point-frame.width if y else -1,point+frame.width if y+1<frame.height else -1):
                if neighbor in white:white.remove(neighbor);todo.append(neighbor)
        xs=[p%frame.width for p in points];ys=[p//frame.width for p in points]
        regions.append((min(xs),min(ys),max(xs)-min(xs)+1,max(ys)-min(ys)+1,len(points)))
    return sorted(regions)

class FastSceneTests(unittest.TestCase):
    def test_random_regions_match_pixel_flood_fill_including_channel_alignment(self):
        randomizer=random.Random(912)
        colors=[bytes(value) for value in ((0,0,0),(255,255,255),(248,248,248),(247,255,255),(255,247,255),(255,255,247),(249,251,248))]
        for _ in range(100):
            width=randomizer.randrange(1,45);height=randomizer.randrange(1,30)
            frame=Pixels(width,height,b''.join(randomizer.choice(colors) for _ in range(width*height)))
            self.assertEqual(sorted(_white_regions(frame)),reference(frame))
    def test_diagonal_pixels_are_not_connected(self):
        frame=Pixels(2,2,bytes([255])*3+bytes(6)+bytes([255])*3)
        self.assertEqual(sorted(_white_regions(frame)),[(0,0,1,1,1),(1,1,1,1,1)])
    def test_disappearing_and_merging_runs_keep_exact_area(self):
        pattern=('110011','111111','001100','000000','111111')
        frame=Pixels(6,5,b''.join(bytes([255 if pixel=='1' else 0])*3 for row in pattern for pixel in row))
        self.assertEqual(sorted(_white_regions(frame)),reference(frame))
    def test_closed_outline_keeps_full_paper_bounds(self):
        width,height=400,300;raw=bytearray(bytes([180])*width*height*3)
        for y in range(20,280):raw[(y*width+20)*3:(y*width+380)*3]=bytes([255])*360*3
        for y in range(75,225):
            for x in range(100,300):
                if y in (75,224) or x in (100,299):raw[(y*width+x)*3:(y*width+x+1)*3]=bytes(3)
        frame=Pixels(width,height,bytes(raw));self.assertEqual(find_page(frame),(20,20,360,260))
    def test_fully_white_frame_keeps_clipping_rule(self):
        frame=Pixels(160,110,bytes([255])*160*110*3)
        with self.assertRaises(RuntimeError):find_page(frame)
        self.assertEqual(find_page(frame,allow_clipped=True),(0,0,160,110))

if __name__=='__main__':unittest.main()
