"""Quasistatic compliance only. A tied/untied comparison on identical geometry."""
from layout import *
import trimesh as tm
from shapely.ops import polygonize
E=69000.
def inertias(points):
 x,y=np.array(points).T
 a=x[:-1]*y[1:]-x[1:]*y[:-1]
 return np.abs([np.sum(a*(q[:-1]**2+q[:-1]*q[1:]+q[1:]**2))/12 for q in (x,y)])
s=tm.load('stl/FX21_A05D_2040.STL')
w=max(polygonize(np.round(tm.intersections.mesh_plane(s,plane_normal=[0,0,1],plane_origin=[0,0,200])[:,:,:2],6)),key=lambda g:g.area)
I=inertias(w.exterior.coords)
for p1 in w.interiors:I-=inertias(p1.coords)
H=424.
blocks=np.zeros((6,6));Q=[];A=[]
for i,(v,az,pitch) in enumerate(layout.values()):
 R0=rotmat(az,2)[:2,:2]
 Q.append(R0@np.diag(1/(I*E))@R0.T)
 blocks[2*i:2*i+2,2*i:2*i+2]=np.linalg.inv(Q[-1]*H**3/3)
 A.append(v[2]+112)
def tip_k(k,section):
 for i,j in ((0,1),(1,2),(2,0)):
  xy1=np.array(centers[i])-centers[j];l=np.linalg.norm(xy1)
  a=np.zeros(6);a[2*i:2*i+2]=xy1/l;a[2*j:2*j+2]=-xy1/l
  k+=E*section/l*np.outer(a,a)
 return k
def f(a,b):
 m=min(a,b);return m*m*(3*max(a,b)-m)/6
def run(ix,F,area):
 b=np.zeros(6);b[2*ix:2*ix+2]=Q[ix]@F*f(A[ix],H)
 u=np.linalg.solve(tip_k(blocks.copy(),area),blocks@b)
 force=blocks@(u-b)
 shift=np.array([f(H,A[i])*(Q[i]@force[i*2:i*2+2]) for i in range(3)])
 shift[ix]+=Q[ix]@F*f(A[ix],A[ix])
 return 1000*max(np.linalg.norm(shift[i]-shift[j]) for i,j in ((0,1),(1,2),(2,0)))
data={}
for i,n in enumerate(layout):
 f0=rotmat(layout[n][1],2)[:2,:2]
 for ax,v in zip(('tangent','radial'),f0.T):
  data[n+'_'+ax]=[round(run(i,v,x),4) for x in (0,111)]
result=dict(assumptions='1N lateral load at one post, fixed supports, 3 bars 37x3 pin joints, no joint compliance, no dynamics',I_mm4=I.tolist(),relative_motion_um_before_after=data)
print(result)
Path('evidence/stiffness.json').write_text(json.dumps(result,indent=2))
