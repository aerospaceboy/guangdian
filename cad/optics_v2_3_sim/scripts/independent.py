from roll import *
plans=json.loads((out/'roll_plan.json').read_text())
rows=[['design','sh','height','radius','direction','A','B','fixed','supplement','worst_line_gap_mm']]
def check(name,sh,h,r,dir,step=.25):
 # Independent finite-angle check. Intersect each physical laser fan with plane Z=h-5,
 # then clip line segment at camera aperture, emitting aperture and region of interest.
 Z=h-5; R=7.5
 cam=np.array(eye(*cam0))
 a=np.deg2rad(np.arange(step/2,360,step)+dir)
 u0=np.column_stack([np.cos(a),np.sin(a)])
 v0=np.column_stack([-np.sin(a),np.cos(a)])
 ctr=r*np.c_[np.cos(a-rad(dir)),np.sin(a-rad(dir))]
 centre_gap=1000;hits=[]
 for src in options[name]:
  S,az=source(src)
  earth=np.array([cos(az),sin(az)])
  lo=np.full(len(a),-1000.);hi=-lo
  for o in (None,S,cam):
   # floor point = X*earth; into local frame of recess
   frac=0 if o is None else 5/(o[2]-Z)
   shift=-ctr if o is None else o[:2]*frac-ctr
   P=earth*(1-frac)
   if sh==0:
    dot=(shift@P)/(P@P)
    r2=(R*R-(shift*shift).sum(1))/(P@P)+dot**2
    lo=np.maximum(lo,np.where(r2<0,1e3,-dot-np.sqrt(np.maximum(r2,0))))
    hi=np.minimum(hi,-dot+np.sqrt(np.maximum(r2,0)))
   else:
    for e in [u0,v0]:
     slope=e@P;delta=(e*shift).sum(1)
     left=(-R-delta)/slope;right=(R-delta)/slope
     lo=np.maximum(lo,np.minimum(left,right));hi=np.minimum(hi,np.maximum(left,right))
  ok=hi>lo+1e-6
  if ok.any():
   pts=np.clip(ctr@earth,lo,hi)[:,None]*earth
   centre_gap=min(centre_gap,float(min(np.linalg.norm(pts[ok]-ctr[ok],axis=1))))
  hits.append(ok)
 return int(hits[0].sum()),int(hits[1].sum()),int((hits[0]|hits[1]).sum()),centre_gap if centre_gap<999 else None
tab=[['name','shape','r','square_deg','step','A_angles','B_angles','union_angles','closest_mm']]
for name in ['old','rails','mixed2','near']:
 for sh,r,d in [(0,0,0),(0,12.5,0),(0,15,0),(0,20,0),(1,10,0),(1,12.5,0),(1,20,0),(1,60,45),(1,74,15)]:
  for st in [.25,.5,1]:
   v=check(name,sh,120,r,d,st);tab.append([name,sh,r,d,st,*v])
write_csv('angular_samples.csv',tab)
print([r for r in tab if r[0] in ('rails','mixed2') and r[2] in (12.5,74) and r[4]==.25])
# Dense interior test points, including boundary samples.
for name in ['rails','mixed2','near']:
 for sh in (0,1):
  g=Points([(sh,120,r,0) for r in [8,10,12,12.5,15,20]],301)
  L=options[name]
  m=g.scan(L)
  res=Residual(g,m)
  a,b=plans[name][0]
  best=res.stat(~(roll_mask(res,L[0],a)|roll_mask(res,L[1],b)))
  print(name,sh,'dense',m.mean(1).min()*100,best.min())
