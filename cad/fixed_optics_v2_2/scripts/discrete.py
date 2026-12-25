from search import *
from sensor_fit import check
def exact_rim(cam,L,rho,h,step,shape='circle'):
 # At each sampled angle, clip the ideal intersection line on the floor to the
 # physical opening and to the projections of mouth edges from light & camera.
 shifts=[0,step/2]
 result=[]
 for phase in shifts:
  t=np.radians(np.arange(0,360,step)+phase)
  q=np.zeros(len(t),bool);closest=1000
  for src in L:
   c=np.cos(t);s=np.sin(t);z=h-5
   def local(S):return np.array([S[0]*c+S[1]*s,S[1]*c-S[0]*s]).T
   u=local(src)/math.hypot(*src[:2]);ctr=np.array([rho,0])
   # floor point = b*u; aperture requires dot and perp constraints
   lo=np.full(len(t),-1000.);hi=-lo;good=np.ones(len(t),bool)
   for v,w in [(ctr,1),(ctr-5*local(cam)/(cam[2]-z),1-5/(cam[2]-z)),(ctr-5*local(src)/(src[2]-z),1-5/(src[2]-z))]:
    v=v/w;R=7.5/w
    if shape=='circle':
     m=(v*u).sum(axis=1);a=R**2-(np.sum(v*v,axis=-1)-m*m)
     good&=a>=0;length=np.sqrt(np.maximum(a,0))
     lo=np.maximum(lo,m-length);hi=np.minimum(hi,m+length)
    else:
     r1=(v-R)/np.where(abs(u)<1e-12,1e-12,u)
     r2=(v+R)/np.where(abs(u)<1e-12,1e-12,u)
     lo=np.maximum(lo,np.minimum(r1,r2).max(axis=1));hi=np.minimum(hi,np.maximum(r1,r2).min(axis=1))
   good&=hi>lo+1e-6
   q|=good
   if np.any(good):
    k=np.clip((ctr*u).sum(axis=1),lo,hi)
    closest=min(closest,np.min(np.linalg.norm(k[:,None]*u-ctr,axis=1)[good]))
  result.append([float(phase),int(q.sum()),float(closest) if closest!=1000 else None])
 return result
eye=camera(276,330,41.3)
lamps=[source(165,245,-60),source(120,295,40)]
res=[]
for d in (.25,.5,1):
 for rho in [0,12.5,20,50,74]:
  for kind in ['circle','slot']:
   for v in exact_rim(eye,lamps,rho,120,d,kind):
    res.append([d,rho,kind,*v])
with (out/'step_sampling.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['步长角','偏心','形状','相位','孔底存在有效线段的角位置数','最近可测点距中心mm']);w.writerows(res)
print('Worst closest sampled line mm:',max(r[-1] for r in res))
a=[]
for off,rad,f,tilt in itertools.product([15,30,47.53],[84.853,89.853],[6.,6.18],[40.8,41.3,41.8]):
 g=check(276,330,tilt,off,rad,np.array([[f/.00345,0,719.5],[0,f/.00345,539.5],[0,0,1]]),np.zeros(5))
 a.append([off,rad,f,tilt,g['minimum_px'],float(clearance(276,330,tilt,off))])
with (out/'sensitivity.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['入瞳前移mm','回转半径mm','焦距mm','俯角','最近画幅边距px','孔底中心视线距孔边mm']);w.writerows(a)
print('worst edges',min(a,key=lambda a:a[-2]))
