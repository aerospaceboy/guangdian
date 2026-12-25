"""Read the two printed STLs at their working cross sections and check eccentricity sensitivity."""
import sys, json
from pathlib import Path
import numpy as np, trimesh as tm
from shapely.geometry import Polygon
from shapely.affinity import rotate,translate
out=Path(sys.argv[1] if len(sys.argv)>1 else 'review')
from shapely.ops import polygonize
def section(k):
 m=tm.load(out/'mesh'/(k+'.stl'))
 c=tm.intersections.mesh_plane(m,plane_origin=[0,0,80],plane_normal=[0,0,1])
 shapes=list(polygonize(np.round(c[:,:,:2],6)))
 return max(shapes,key=lambda x:x.area).buffer(0)
seg=section('B01_Deck')
pin=section('C04_Pinion')
def gear_test(R):
 areas=[]
 for angle in np.linspace(0,60,601):
  p=translate(rotate(pin,-angle*12,origin=(0,0)),xoff=R)
  area=sum(rotate(seg,angle+i,origin=(0,0)).intersection(p).area for i in [0,-60])
  areas.append(area)
 lost=[]
 for angle in np.arange(0,60,.5):
  faces=[rotate(seg,angle+i,origin=(0,0)) for i in (0,-60)]
  span=0
  for sign in [-1,1]:
   lo,hi=0.,5.
   for _ in range(13):
    v=(lo+hi)/2
    p=translate(rotate(pin,-angle*12+sign*v,origin=(0,0)),xoff=R)
    if any(face.intersects(p) for face in faces):hi=v
    else:lo=v
   span+=hi
  lost.append(span/12)
 return dict(center=R,gear_only_reversal_est_deg=None if max(areas)>1e-5 else [min(lost),max(lost)],max_overlap_mm2=max(areas),samples_above_1e_5=sum(1 for a in areas if a>1e-5),samples=len(areas))
results=[gear_test(d) for d in [194.70,194.8,195.25,195.7]]
print(results)
(out/'drive_tolerance.json').write_text(json.dumps(results,indent=2))
