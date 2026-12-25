from core import *
import trimesh as tm, manifold3d as md
from collections import Counter

src=root.parent/'fixed_optics_v2_2'
model=json.loads((src/'evidence/model.json').read_text(encoding='utf8'))
inst=model['instances']
assert inst[34]['key']==inst[59]['key']==inst[90]['key']=='P03E_Fork'
meshes={k:tm.load(src/'stl'/('FX22_'+k+'.STL')) for k in model['parts']}
def trans(p):
 r,h,delta,tilt=p;a=rad(delta-30)
 M=tm.transformations.rotation_matrix(a,[0,0,1])
 M[:3,3]=[r*sin(a),-r*cos(a),h]
 return M
def Q(p):
 return trans(p)@tm.transformations.rotation_matrix(-rad(p[3]),[1,0,0])
def toMD(s):
 return md.Manifold(md.Mesh(np.ascontiguousarray(s.vertices,dtype=np.float32),np.ascontiguousarray(s.faces,dtype=np.uint32)))
def rayhit(pt,q,mesh):
 t=mesh.triangles
 e=t[:,1]-t[:,0];f=t[:,2]-t[:,0];h=np.cross(q-pt,f)
 det=np.einsum('ij,ij->i',e,h)
 ix=np.abs(det)>1e-7
 if not any(ix):return False
 e,f,h,det,t=e[ix],f[ix],h[ix],det[ix],t[ix]
 v=pt-t[:,0];u=(v*h).sum(axis=1)/det;r=np.cross(v,e)
 b=(r@(q-pt))/det;a=(r*f).sum(axis=1)/det
 return bool(np.any((a>1e-4)&(a<.99999)&(u>=0)&(b>=0)&(u+b<=1)))

def validate(L,mode='slide',cam=cam0,tag='',count=120):
 srcpose=[(*cam0[:2],0,cam0[2]),*v22]
 poses=[(*cam[:2],0,cam[2]),*L]
 mlist=[];tmap={};changed=set();kinds={}
 for i,r in enumerate(inst):
  if r['group']=='gauge':continue
  key=r['key'];T=np.array(r['T'])
  j=0 if 34<=i<=58 else 1 if 59<=i<=89 else 2 if 90<=i<=120 else -1
  if j>=0:
   a=srcpose[j];b=poses[j]
   tr=trans(b)@np.linalg.inv(trans(a))
   if key.startswith('P03'):T=tr@T
   elif key.startswith(('S04','S07','S10')):
    if mode=='slide' or j==0:T[2,3]+=b[1]-a[1]
    else:T=tr@T
   else:T=Q(b)@np.linalg.inv(Q(a))@T
   changed.add(i)
  if i in (31,32) and mode=='overhead':
   keep=meshes[key].copy().apply_transform(T);mlist.append((i+1000,'old_'+key,keep,keep.bounds,toMD(keep)))
   k=i-30
   T=trans(poses[k])@np.linalg.inv(trans(srcpose[k]))@T
   T[2,3]=poses[k][1]-33
   # use same post cross-section as a conservative box from bottom of the fork to underside of upper tie
   H=364-T[2,3]
   mesh=tm.creation.box([20,40,H]).apply_translation([0,0,H*.5])
   # mounting T nuts and screws intentionally engage the simplified support.
   changed.add(i)

  else:mesh=meshes[key].copy()
  if mode=='overhead' and i in [31,32]:key='post_stub_'+str(i)
  mesh.apply_transform(T);tmap[i]=T
  kinds[i]=key;mlist.append((i,key,mesh,mesh.bounds,toMD(mesh)))
 pairs=[]
 for (i,a,s,p,h),(j,b,t,q,l) in itertools.combinations(mlist,2):
  if i not in changed and j not in changed:continue
  if not np.all(np.minimum(p[1],q[1])-np.maximum(p[0],q[0])>.001):continue
  if a.startswith('post_stub') and b.startswith(('S04','S10')):continue
  if {a[:3],b[:3]} in [{'S04','S10'},{'O01','S01'},{'P01','S06'},{'P02','S06'},{'P02','S03'}]:continue
  vol=(h^l).volume()
  if vol>.1:pairs.append([i,a,j,b,round(vol,3)])
 rays={}
 for j,b in enumerate(poses):
  r,z,az,t=b;M=Q(b);O=M[:3,3];u=M[:3,1];O=O+u*(cam[3] if j==0 else 20)
  if j==0:
   pts=[np.array([rr*cos(a),rr*sin(a),z]) for rr in (84.853,42.4) for a in np.arange(count)*2*np.pi/count for z in range(0,121,20)]
  else:
   e=O[:2]/np.linalg.norm(O[:2])
   pts=[np.array([*(e*rr),z]) for rr in np.linspace(-84.853,84.853,51) for z in range(0,121,20)]
  hs=Counter()
  obs=[row for row in mlist if row[3][1,2]>0 and row[1]!='X01_Sweep']
  for pt in pts:
   vec=pt-O
   v=O+vec*((47.55-cam[3] if j==0 else .01)/np.dot(vec,u))
   mi=np.minimum(v,pt);ma=np.maximum(v,pt)
   for i,k,s,box,_ in obs:
    if (ma<box[0]-.001).any() or (mi>box[1]+.001).any():continue
    if rayhit(v,pt,s):hs[str(i)+k]+=1
  rays[['camera','A','B'][j]]={'samples':len(pts),'hits':dict(hs)}
 data=dict(tag=tag,mode=mode,poses=poses,mesh_overlaps=pairs,rays=rays)
 print(tag, len(pairs),pairs[:5],[(x['samples'],x['hits']) for x in rays.values()],flush=True)
 if tag:(out/('clearance_'+tag+'.json')).write_text(json.dumps(data,indent=2))
 return data

if __name__=='__main__':
 from coverage import options
 for k in ['balanced','near','side','free']:
  validate(options[k],'overhead',tag=k+'_retained')
