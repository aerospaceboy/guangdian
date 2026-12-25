"""Offline mesh cross-check, full revolution envelope, optics and mass ranges."""
from layout import *
import csv,itertools,trimesh as tm, manifold3d as md
from collections import Counter
def matrix(a):
 X,Y,Z=[tm.transformations.rotation_matrix(radians(a[k]),axis) for k,axis in zip(('rx','ry','rz'),np.eye(3))]
 m=Z@Y@X;m[:3,3]=a['pos'];return m
def toMD(s):
 return md.Manifold(md.Mesh(np.ascontiguousarray(s.vertices,dtype='float32'),np.ascontiguousarray(s.faces,dtype='uint32')))
def intersects(a,b):
 a=np.array(a.bounding_box()).reshape(2,3);b=np.array(b.bounding_box()).reshape(2,3)
 return min(np.minimum(a[1],b[1])-np.maximum(a[0],b[0]))>.001
M={};records=[];skipped=[]
for k in spec:
 path=Path('stl/FX2_'+k+'.STL')
 if not path.exists():skipped.append(k);continue
 s=tm.load(path)
 if not s.is_volume:print('mesh issue',k)
 M[k]=s
for it in items:
 k=it['k']
 if k in M:
  m=matrix(it);s=M[k].copy().apply_transform(m)
  records.append((k,it['g'],s,toMD(s)))
errors=[]
for (k,h,a,b),(l,g,c,d) in itertools.combinations(records,2):
 if intersects(b,d):
  vol=(b^d).volume()
  if vol>.1:errors.append([k,l,round(vol,4)])
print('missing',skipped,'mesh suspects',len(errors),flush=True)
# Guaranteed swept volume of any centred 200 x 200 mm footprint, independently of angle.
def sweep(radius):
 w=md.Manifold.cylinder(200,radius,radius,360)
 return [(k,round((m^w).volume(),2)) for k,g,s,m in records if g not in ['envelope'] and intersects(w,m) and (m^w).volume()>.01]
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
def coverage(rad):
 pts=np.array([[*xy0,z] for xy0 in circle(rad,720) for z in (0,200)])
 V,az,ph=layout['camera']
 cv=matrix(dict(rx=-ph,ry=0,rz=az,pos=V))
 xyz=(pts-cv[:3,3])@cv[:3,:3]
 half=np.max(abs(xyz[:,[0,2]]/xyz[:,1:2]),axis=0)
 return dict(hfov_vfov_deg=(np.degrees(2*np.arctan(half))).round(3).tolist(),f_max=float(min(np.array([4.968,3.726])/(2*half))),front_depth=[float(xyz[:,1].min()),float(xyz[:,1].max())])
print('fov',coverage(100),coverage(141.422))
notes={};planes={}
for n,(v,az,ph) in layout.items():
 a=np.array(v);u=(origin-a)/np.linalg.norm(origin-a)
 # Check from front of lens / module, not through the opaque placeholder itself.
 start=a+u*(53.01 if n=='camera' else cfg['laser_l']/2+.01)
 hits=[k for k,g,s,b in records if g not in ['envelope'] and rayhit(start,origin,s)]
 normal=[cos(radians(az)),sin(radians(az)),0.]
 notes[n]=dict(center=v,pitch=ph,yaw=az,direction=u.tolist(),blocked=hits)
 if n!='camera':
  dist=abs(np.dot(layout['camera'][0],normal));ang=degrees(math.asin(dist/np.linalg.norm(np.array(layout['camera'][0])-origin)))
  planes[n]=normal
  fan=[]
  h=hypot(*v[:2])
  for rr in [0,100]:
   angles=[degrees(atan2(v[2]-z,h+x)) for z in [0,200] for x in [-rr,rr]]
   fan.append(round(2*max(abs(ph-t) for t in angles),3))
  notes[n].update(normal=normal,distance_camera_mm=dist,triangulation_deg=ang,fan_axial_and_full_deg=fan)
# Line of sight to all sampled boundary points. Exclude physical target, and own lens. 
rays={}
for n in ['camera','A','B']:
 v=notes[n];O=np.array(v['center']);u=np.array(v['direction'])
 if n=='camera':pts=[np.array([*pt,z]) for pt in circle(100,36) for z in [0,100,200]]
 else:
  e=O[:2]/np.linalg.norm(O[:2])
  pts=[np.array([*(e*rr),z]) for rr in np.arange(-100,101,10) for z in (0,100,200)]
 hs=Counter()
 for Q in pts:
  unit=Q-O;v0=O+unit*((53.02 if n=='camera' else cfg['laser_l']/2+.01)/np.dot(unit,u))
  for k,g,s,b in records:
   if g not in ('frame','optic','bolt','cover','electric'):continue
   if np.any(np.maximum(v0,Q)<s.bounds[0]-.001) or np.any(np.minimum(v0,Q)>s.bounds[1]+.001):continue
   if rayhit(v0,Q,s):hs[k]+=1
 rays[n]=dict(samples=len(pts),hits=hs)
print('rays',rays)
report=dict(missing=skipped,mesh_overlaps=errors,normal_R100=sweep(100.01),square_R141=sweep(141.43),optics=notes,principal_plane_angle=degrees(math.acos(abs(np.dot(*planes.values())))),cover100=coverage(100),cover141=coverage(141.43),sight=rays)
print('sweep',report['normal_R100'],report['square_R141'])
Path('evidence/analysis.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
# Sweep only the pivoted module and the lock screw, relative to its fixed arm.
# STLs: lateral nominal contact meshes at bolted faces are checked in SolidWorks.
results={}
for device,(v,az,deg) in layout.items():
 p0=np.array(v)
 def members(idx):
  k=items[idx]['k']
  return k.startswith(('O','P01R','P02R','S01','S02','S03','S06','S05','S08'))
 near=[i for i,it in enumerate(items) if members(i) and np.linalg.norm(np.array(it['pos'])-p0)<80]
 outside=[i for i,it in enumerate(items) if i not in near and not(it['k']=='P03R_Fork' and np.linalg.norm(np.array(it['pos'])-p0)<1)]
 res={}
 for a in range(35,71):
  tf=tm.transformations.rotation_matrix(radians(deg-a),[cos(radians(az)),sin(radians(az)),0],point=p0)
  for i in near:
   if items[i]['k'].startswith('S05') and np.linalg.norm(np.array(items[i]['pos'])-p0)<34.1:pass
   b=records[i][-1].transform(tf[:3])
   for j in outside:
    d=records[j][-1]
    if intersects(b,d):
     vol=(b^d).volume()
     if vol>.1:res.setdefault(a,[]).append([items[i]['k'],items[j]['k'],round(vol,3)])
 results[device]=res
print('angle collision',str(results)[:300])
Path('evidence/pitch_sweep.json').write_text(json.dumps(results,indent=1))
