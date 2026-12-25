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
 path=Path('stl/FX22_'+k+'.STL')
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
# Guaranteed swept volume of any centred 120 x 120 mm footprint, independently of angle.
def sweep(radius):
 w=md.Manifold.cylinder(120,radius,radius,360)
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
 pts=np.array([[*xy0,z] for xy0 in circle(rad,720) for z in (0,120)])
 V,az,ph=layout['camera']
 cv=matrix(dict(rx=-ph,ry=0,rz=az,pos=V))
 xyz=(pts-cv[:3,3])@cv[:3,:3]
 half=np.max(abs(xyz[:,[0,2]]/xyz[:,1:2]),axis=0)
 return dict(hfov_vfov_deg=(np.degrees(2*np.arctan(half))).round(3).tolist(),f_max=float(min(np.array([3.726,4.968])/(2*half))),front_depth=[float(xyz[:,1].min()),float(xyz[:,1].max())])
print('fov',coverage(84.853),coverage(89.853))
notes={};planes={}
for n,(v,az,ph) in layout.items():
 a=np.array(v);u=rotmat(az,2)@rotmat(-ph,0)@np.array([0.,1.,0.])
 # Check from front of lens / module, not through the opaque placeholder itself.
 start=a+u*(47.54 if n=='camera' else cfg['laser_l']/2+.01)
 hits=[k for k,g,s,b in records if g not in ['envelope'] and rayhit(start,a+u*(hypot(*v[:2])/cos(radians(ph))),s)]
 normal=[cos(radians(az)),sin(radians(az)),0.]
 notes[n]=dict(center=v,pitch=ph,yaw=az,direction=u.tolist(),blocked=hits)
 if n!='camera':
  dist=abs(np.dot(layout['camera'][0],normal));ang=degrees(math.asin(dist/np.linalg.norm(np.array(layout['camera'][0])-origin)))
  planes[n]=normal
  fan=[]
  v=(a+20*u).tolist();h=hypot(*v[:2])
  for rr in [0,84.853]:
   angles=[degrees(atan2(v[2]-z,h+x)) for z in [0,120] for x in [-rr,rr]]
   fan.append(round(2*max(abs(ph-t) for t in angles),3))
  notes[n].update(normal=normal,distance_camera_mm=dist,triangulation_deg=ang,fan_axial_and_full_deg=fan)
# Line of sight to all sampled boundary points. Exclude physical target, and own lens. 
rays={}
for n in ['camera','A','B']:
 v=notes[n];O=np.array(v['center']);u=np.array(v['direction'])
 if n=='camera':pts=[np.array([*pt,z]) for pt in circle(84.853,120) for z in [0,30,60,90,120]]
 else:
  e=O[:2]/np.linalg.norm(O[:2])
  pts=[np.array([*(e*rr),z]) for rr in np.linspace(-84.853,84.853,35) for z in (0,30,60,90,120)]
 O=O+u*(30 if n=='camera' else 20)
 hs=Counter()
 for Q in pts:
  unit=Q-O;v0=O+unit*((17.55 if n=='camera' else .01)/np.dot(unit,u))
  for k,g,s,b in records:
   if g not in ('frame','optic','bolt','cover','electric'):continue
   if np.any(np.maximum(v0,Q)<s.bounds[0]-.001) or np.any(np.minimum(v0,Q)>s.bounds[1]+.001):continue
   if rayhit(v0,Q,s):hs[k]+=1
 rays[n]=dict(samples=len(pts),hits=hs)
print('rays',rays)
report=dict(missing=skipped,mesh_overlaps=errors,normal_R85=sweep(84.87),offset5_R90=sweep(89.87),optics=notes,principal_plane_angle=degrees(math.acos(abs(np.dot(*planes.values())))),cover85=coverage(84.853),cover90=coverage(89.853),sight=rays)
print('sweep',report['normal_R85'],report['offset5_R90'])
Path('evidence/analysis.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')

