from pathlib import Path
import math
from shapely.geometry import MultiPoint
from layout import *
charts=[]
for i,(note,d,h,ang,shift,portrait) in enumerate([('V2.0 横装',150,270,54.46,0,False),('V2.1 竖装',408,265,21.95,30,True)]):
 dims=(3.726,4.968) if portrait else (4.968,3.726)
 c,s=cos(radians(ang)),sin(radians(ang))
 pts=[]
 for z in [0,200]:
  p=[]
  for a in np.arange(0,360,.25):
   x=100*sin(radians(a));y=d+100*cos(radians(a))
   dist=y*c+(h-z)*s-shift
   p.append((6*x/dist,6*((h-z)*c-y*s)/dist))
  pts.append(p)
 hull=MultiPoint(pts[0]+pts[1]).convex_hull
 col='#ae3927' if i==0 else '#126a65'
 scale=[12.8,30][i];rx,ry=np.array(dims)*scale/2
 def chain(c):return ' '.join(f'{x*scale:.2f},{y*scale:.2f}' for x,y in c[::4])
 v=f'<svg viewBox="-148 -98 296 196" style="width:100%;height:189px;background:#f3f7f9"><polygon fill="{col}" opacity=".13" points="{chain(list(hull.exterior.coords))}"/><rect fill="white" opacity=".8" x="{-rx}" y="{-ry}" width="{2*rx}" height="{2*ry}"/>'
 v+=f'<polygon stroke="{col}" stroke-width="1" fill="none" points="{chain(list(hull.exterior.coords))}"/>'
 for p in pts:v+=f'<polygon fill="none" stroke-width=".6" stroke="{col}" points="{chain(p)}"/>'
 v+=f'<rect stroke="#122e45" stroke-width="1.7" fill="none" x="{-rx}" y="{-ry}" width="{2*rx}" height="{2*ry}"/><path d="M-4 0H4 M0 -4V4" stroke="#122e45" stroke-width=".7"/></svg>'
 charts.append(v)
Path('study/diagrams.json').write_text(json.dumps(charts))
