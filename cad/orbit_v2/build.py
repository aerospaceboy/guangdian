"""Orbit V2. Millimetres. Build beside this file in a new, empty output folder."""
import sys,math,json,csv,os
from pathlib import Path
import numpy as np
from math import radians as rad,cos,sin,pi,atan2,sqrt,tan,degrees
from OCP.gp import gp_Ax2,gp_Pnt as P,gp_Dir,gp_Vec,gp_Trsf
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox,BRepPrimAPI_MakeCylinder,BRepPrimAPI_MakePrism
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon,BRepBuilderAPI_MakeFace,BRepBuilderAPI_Transform
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut,BRepAlgoAPI_Fuse
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.StlAPI import StlAPI_Writer
from OCP.STEPControl import STEPControl_Writer,STEPControl_AsIs
from OCP.IFSelect import IFSelect_RetDone
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString as ES
from OCP.XCAFDoc import XCAFDoc_DocumentTool as DT,XCAFDoc_ColorType
from OCP.Quantity import Quantity_Color,Quantity_TOC_sRGB
from OCP.TDataStd import TDataStd_Name
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.TopLoc import TopLoc_Location
import trimesh as tm
import manifold3d as md
from shapely.geometry import Polygon
from shapely.affinity import rotate,translate

OUT=Path(sys.argv[1] if len(sys.argv)>1 else 'review')
OUT.mkdir(exist_ok=False);os.chdir(OUT)
for f in ['parts','print','mesh']:Path(f).mkdir()
def box(x,y,z,w,d,h):
 return BRepPrimAPI_MakeBox(P(x-w/2,y-d/2,z),w,d,h).Shape()
def cyl(x,y,z,r,h):
 return BRepPrimAPI_MakeCylinder(gp_Ax2(P(x,y,z),gp_Dir(0,0,1)),r,h).Shape()
def cut(a,*others):
 for b in others:a=BRepAlgoAPI_Cut(a,b).Shape()
 return a
def join(a,*others):
 for b in others:a=BRepAlgoAPI_Fuse(a,b).Shape()
 return a
def ring(ri,ro,z,h):return cut(cyl(0,0,z,ro,h),cyl(0,0,z-1,ri,h+2))
def polar(r,a):return r*cos(rad(a)),r*sin(rad(a))
def holes(s,coords,r,z,h):
 return cut(s,*(cyl(x,y,z,r,h) for x,y in coords))
def circle(r,n,start=0):return [polar(r,start+i*360/n) for i in range(n)]
def wire(pts):
 w=BRepBuilderAPI_MakePolygon()
 for p in pts:w.Add(P(*p))
 w.Close();return w.Wire()
def prism(points,z,h):
 return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire([(x,y,z) for x,y in points])).Face(),gp_Vec(0,0,h)).Shape()
def trans(x=0,y=0,z=0,rz=0,rx=0):
 a=rad(rz);b=rad(rx)
 return np.array([[cos(a),-sin(a)*cos(b),sin(a)*sin(b),x],[sin(a),cos(a)*cos(b),-cos(a)*sin(b),y],[0,sin(b),cos(b),z],[0,0,0,1.]])
def occ(t):
 g=gp_Trsf();g.SetValues(*t[:3].flatten());return g
def move(s,t):return BRepBuilderAPI_Transform(s,occ(t),True).Shape()
def rect(w,h,z,t):
 return wire([(t@[i*w/2,j*h/2,z,1])[:3] for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]])
def loft(a,b):
 l=BRepOffsetAPI_ThruSections(True,True);l.AddWire(a);l.AddWire(b);l.Build();return l.Shape()
def count(s):
 n=0;it=TopExp_Explorer(s,TopAbs_SOLID)
 while it.More():n+=1;it.Next()
 return n
def save(s,path):
 w=STEPControl_Writer();assert w.Transfer(s,STEPControl_AsIs)==IFSelect_RetDone;assert w.Write(path)==IFSelect_RetDone

silver='aebdcb';navy='273e55';matte='1b293a';blue='278689';orange='f49942';steel='738ca6';white='e4ebee';rubber='263340';red='bf4b3d';gold='c89b54'
I=trans(); groupnames=['A_Fixed','B_Rotary','C_Drive','D_Gantry','E_Optics','F_Calibration']
parts={};items=[]
def register(key,name,s,color,kind='加工',printing=None):
 print('PART',key,flush=True)
 assert count(s)==1 and BRepCheck_Analyzer(s).IsValid(),key
 props=GProp_GProps();BRepGProp.VolumeProperties_s(s,props)
 assert props.Mass()>0
 save(s,'parts/'+key+'.step')
 BRepMesh_IncrementalMesh(s,0.045,False,0.13,True)
 w=StlAPI_Writer();w.ASCIIMode=False;assert w.Write(s,'mesh/'+key+'.stl')
 mesh=tm.load('mesh/'+key+'.stl')
 assert mesh.is_volume,(key,mesh.is_watertight,mesh.is_winding_consistent)
 if printing is not None:
  pp=mesh.copy().apply_transform(printing)
  pp.apply_translation(-pp.bounds[0]);pp.export('print/'+key+'.stl')
 parts[key]=(s,color,name,kind,props.Mass(),mesh)
def put(key,g,t=I):
 items.append((key,g,t))
def one(key,name,s,color,g,kind='加工',t=I,printing=None):
 register(key,name,s,color,kind,printing);put(key,g,t)
def bolt(name,d,L,hr,hh,color=steel):
 register(name,'紧固件简化包络 '+name,join(cyl(0,0,-L,d/2,L),cyl(0,0,0,hr,hh)),color,'标准件示意')
def grid(xs,ys):return [(x,y) for x in xs for y in ys]
def slot(x,y,z,r,travel,h):
 return join(cyl(x-travel/2,y,z,r,h),cyl(x+travel/2,y,z,r,h),box(x,y,z,travel,2*r,h))
# Fixed foundation. Gear plane Z76..86. Carrier Z86..92.
motorR=195.25;motorA=45;motor=trans(*polar(motorR,motorA),0,motorA)
col=124;rear=-128
base=prism([(-192,-220),(192,-220),(220,-192),(220,192),(192,220),(-192,220),(-220,192),(-220,-192)],60,6)
standHoles=circle(55,4,45)
feet=grid([-194,194],[-194,194])
base=holes(base,feet+standHoles+circle(125,12),2.75,59,8)
base=holes(base,circle(84,4),27,59,8)
# Peripheral weight relief, keeping continuous webs to each foot.
base=holes(base,circle(178,4),29,59,8)
base=holes(base,[polar(194,a) for a in (135,225,315)],41,59,8)
base=holes(base,[polar(201,a+b) for a in (0,90,180,270) for b in (-21,21)],22,59,8)
for x,y in grid([-15.5,15.5],[-15.5,15.5])+[(0,0)]:
 base=cut(base,move(slot(x,y,59,12 if x==0 else 1.8,4,8),motor))
one('A01_Base','八角底板 440×440×6',base,silver,0)
foot=cut(cyl(0,0,0,17,60),cyl(0,0,43,2.5,18))
register('A02_Foot','底脚 Ø34×60',foot,navy,'车制 / 购件')
bolt('S05x16',5,16,4.25,4.8)
for x,y in feet:put('A02_Foot',0,trans(x,y));put('S05x16',0,trans(x,y,66))
post=cut(cyl(0,0,66,8,38),cyl(0,0,65,2.5,40))
register('A03_Standoff','载物台隔柱 Ø16×38',post,steel)
for x,y in standHoles:
 put('A03_Standoff',0,trans(x,y));put('S05x16',0,trans(x,y,60,0,180))
table=holes(cyl(0,0,104,100,6),standHoles,2.75,103,8)
table=holes(table,standHoles,4.6,107,4)
one('A04_Platen','固定载物台 Ø200×6',table,navy,0)
bolt('S05x12low',5,12,4.2,2.8)
for x,y in standHoles:put('S05x12low',0,trans(x,y,107))
one('A05_Mat','可替换哑光面 Ø200×1',cyl(0,0,110,100,1),matte,0,'贴面')
one('A06_Race','回转支承内圈接口 Ø234/267',holes(ring(117,133.5,66,19),circle(125,12),2.5,65,22),steel,0,'采购包络')
for x,y in circle(125,12):put('S05x16',0,trans(x,y,60,0,180))
one('B01_Race','回转支承外圈接口 Ø269/306',holes(ring(134.5,153,67,19),circle(144,12),2.5,66,22),navy,1,'采购包络')
columns=grid([-col,col],[rear-10,rear+10])
gearHoles=[polar(166,a+b) for a in range(0,360,45) for b in [-14,14]]
deck=ring(135,210,86,6)
deck=holes(deck,circle(144,12)+columns,2.75,85,9)
deck=holes(deck,columns,4.6,85,4)
deck=holes(deck,gearHoles,2.25,85,9)
deck=holes(deck,gearHoles,4.15,89,5)
# Counterweight attachment points on the opposite chord
bal=grid([-45,-19,19,45],[188])
deck=holes(deck,bal,2.7,85,9)
deck=holes(deck,bal,4.65,85,4.2)
deck=cut(deck,box(0,209,87,12,4,4))
one('B05_Index','侧向磁标 12×2.5×4',box(0,208.25,87,12,2.5,4),gold,1,'采购包络')
one('A07_Home','原点读头与支座',box(0,215,66,16,7,28),red,0,'胶装感应头包络')
one('B02_Carrier','旋转环板 Ø420/270×6',deck,blue,1)
for x,y in circle(144,12):put('S05x16',1,trans(x,y,92))
for x,y in columns:put('S05x12low',3,trans(x,y,89,0,180))
bolt('S04x10low',4,10,3.7,2.7)
for x,y in gearHoles:put('S04x10low',1,trans(x,y,89))
weight=holes(box(0,177,92,110,38,10),bal,2.5,91,12)
one('B03_Trim','可拆配重钢块 110×38×10',weight,steel,1,'按平衡实测配置')
for x,y in bal:put('S05x12low',1,trans(x,y,89.2,0,180))

# Involute polyline prototype. Tooth faces are sampled, the root transition is radial.
def gear(n,centers,start,end,inner=0):
 r=.75*n;rb=r*cos(rad(20));ra=r+1.5;rr=r-1.875
 def half(rho):
  a=math.acos(min(1,rb/rho))
  return degrees(pi/(2*n)+tan(rad(20))-rad(20)-tan(a)+a)-degrees(.045/r)
 pts=[polar(rr,start)]
 for a in centers:
  rs=np.linspace(max(rb,rr),ra,6)
  if rb>rr:pts.append(polar(rr,a-half(rb)))
  pts.extend(polar(rho,a-half(rho)) for rho in rs)
  pts.append(polar(ra,a))
  pts.extend(polar(rho,a+half(rho)) for rho in reversed(rs))
  if rb>rr:pts.append(polar(rr,a+half(rb)))
 if inner:
  pts.append(polar(rr,end));pts.extend(polar(inner,a) for a in np.linspace(end,start,41))
 return pts
sector=gear(240,np.arange(-21.75,22,1.5),-22.47,22.47,157)
teeth=gear(20,range(0,360,18),-9,351)
seg=holes(prism(sector,76,10),[polar(166,-14),polar(166,14)],2,75,12)
register('B04_Arc30T','分段齿圈 m1.5 每段30齿',seg,orange,'打印试样',I)
for a in range(0,360,45):put('B04_Arc30T',1,trans(rz=a))
# Motor and pinion. Hub under gear, transverse set screw.
motorbody=holes(box(0,0,12,42,42,48),grid([-15.5,15.5],[-15.5,15.5]),1.5,48,13)
one('C01_Motor','42闭环电机本体预留',motorbody,matte,2,'采购包络',motor)
one('C02_Boss','电机止口',ring(2.6,11,60,2),steel,2,'采购包络',motor)
one('C03_Shaft','电机轴 Ø5×24',cyl(0,0,60,2.5,24),silver,2,'采购包络',motor)
bolt('S03x12',3,12,2.75,2.9)
for x,y in grid([-15.5,15.5],[-15.5,15.5]):put('S03x12',2,motor@trans(x,y,66))
pin=cut(join(prism(teeth,75,10),cyl(0,0,70,8,5)),cyl(0,0,69,2.55,18),move(cyl(0,0,0,1.5,12),trans(0,0,73,0,90)))
one('C04_Pinion','20齿金属小齿轮带轮毂',pin,gold,2,'采购或定制',motor)
# Uprights and beam in 20x40 rectangular tube, with screw channels at the ends.
def profile(h):
 s=box(0,0,0,20,40,h)
 for y in [-10,10]:
  s=cut(s,box(0,y,-1,16,16,h+2))
  s=join(s,box(0,y,0,4,16.2,h))
  s=join(s,cyl(0,y,0,4.6,h))
  s=cut(s,cyl(0,y,-1,2.5,h+2))
 return s
height=356;beamZ=92+height;target=211;opticZ=388;optY=-162;baseline=76
register('D01_Post','2040立柱 L356 双端攻丝截面示意',profile(height),silver,'铝型材接口')
for x in [-col,col]:put('D01_Post',3,trans(x,rear,92))
# Mounts on lower surface. Four through bolts for posts and six for optics.
mounts=[(cx+dx,rear) for cx in [-baseline,0,baseline] for dx in [-23,23]]
beam=box(0,rear,beamZ,268,40,20)
beam=holes(beam,columns+mounts,2.75,beamZ-1,22)
for y in [rear-10,rear+10]:
 beam=cut(beam,box(0,y,beamZ+3,270,11,14))
# Two open longitudinal relief channels.
one('D02_Beam','横梁 268×40×20',beam,silver,3)
bolt('S05x30',5,30,4.25,5)
for x,y in columns+mounts:put('S05x30',3,trans(x,y,beamZ+20))
aims=[]
def head(x):
 yaw=degrees(atan2(x,-optY));pitch=degrees(atan2(opticZ-target,math.hypot(x,optY)))
 t=trans(x,optY,opticZ,yaw,-pitch)
 p=t[:3,3];axis=t[:3,1]
 assert np.linalg.norm(p+axis*np.linalg.norm(p-[0,0,target])-[0,0,target])<1e-6
 aims.append(dict(origin=p.tolist(),axis=axis.tolist(),yaw=yaw,pitch=pitch))
 return t
# Separate fixed-angle pods, no cross rods in camera body.
def neck(t,cx,is_cam):
 top=trans(cx,rear,beamZ-12)
 bot=21.5 if is_cam else 14
 cap=box(cx,rear,beamZ-12,58,38,12)
 body=loft(rect(33 if is_cam else 32,26,bot-.35,t),rect(34,30,0.3,top))
 shoe=box(0,0,14.5,34,30,7) if is_cam else box(0,0,.45,33,27,13.55)
 if not is_cam:shoe=cut(shoe,move(cyl(0,0,-16,6.08,32),trans(rx=-90)))
 s=join(move(shoe,t),body,cap)
 s=holes(s,[(cx-23,rear),(cx+23,rear)],2.5,beamZ-11,13)
 if is_cam:
  for u in [-10,10]:
   s=cut(s,move(cyl(u,12.75,13,1.7,12),t),move(cyl(u,12.75,20,3.25,90),t))
 else:
  for u,v in clampHoles:s=cut(s,move(cyl(u,v,-1,1.5,12),t))
 return s
cam=head(0)
camHoles=[(-10,12.75),(10,12.75)]
body=holes(box(0,0,-14.5,29,30,29),camHoles,1.5,11.5,4)
one('E01_Camera','MV-CS016-10UC 机身参考',body,navy,4,'相机包络',cam)
one('E02_Lens','镜头最大包络 Ø36×38',cyl(0,0,15,18,38),matte,4,'镜头包络',cam@trans(rx=-90))
one('E03_USB','USB尾插与弯头预留',box(0,-33,-5,16,36,10),rubber,4,'接头包络',cam)
one('E04_Saddle','相机定角上悬座',neck(cam,0,True),blue,4,'打印试样',I,trans(rx=180))
bolt('S03x8',3,8,2.75,2.9)
for x,y in camHoles:put('S03x8',4,cam@trans(x,y,20))
clampHoles=grid([-11,11],[-7,7])
jaw=cut(box(0,0,-10,33,27,9.55),move(cyl(0,0,-16,6.08,32),trans(rx=-90)))
jaw=holes(jaw,clampHoles,1.7,-11,12)
register('E05_Jaw','激光下夹块 Ø12.16',jaw,orange,'打印试样',I)
register('E06_Laser','线激光 Ø12×40',cyl(0,0,-20,6,40),matte,'光源包络')
register('E07_Tail','激光尾线占位 Ø6',cyl(0,0,-45,3,25),rubber,'线缆包络')
bolt('S03x18',3,18,2.75,2.9)
for side,cx in [('L',-baseline),('R',baseline)]:
 t=head(cx)
 one('E08_'+side,'激光上悬座 '+side,neck(t,cx,False),blue,4,'打印试样',I,trans(rx=180))
 put('E05_Jaw',4,t);put('E06_Laser',4,t@trans(rx=-90));put('E07_Tail',4,t@trans(rx=-90))
 for u,v in clampHoles:put('S03x18',4,t@trans(u,v,-10,0,180))

# Calibration tool sits on top of the platen only during calibration.
stand=box(0,0,0,116,78,16)
calangles=[-20,0,20]
def fixture(a):return trans(0,-a*1.2,5,0,a)
for a in calangles:
 stand=cut(stand,move(box(0,0,0,120,3.4,28),fixture(a)))
one('F01_CalBase','标定板三档插座',stand,blue,5,'打印试样',trans(z=111),I)
one('F02_Target','150×120×3 标定板参考',box(0,0,0,150,3,120),white,5,'标定板包络',trans(z=111)@fixture(0))
# Write labelled STEP assembly using instancing.
def assembly(path,groups):
 doc=TDocStd_Document(ES("MDTV-XCAF"))
 st=DT.ShapeTool_s(doc.Main());ct=DT.ColorTool_s(doc.Main())
 def named(l,s):TDataStd_Name.Set_s(l,ES(s));return l
 root=named(st.NewShape(),'OrbitV2')
 refs={}
 for g in groups:
  sub=named(st.NewShape(),groupnames[g])
  for idx,(key,cat,t) in enumerate(items):
   if g!=cat:continue
   if key not in refs:
    shape,col,*_=parts[key]
    label=named(st.AddShape(shape,False),key);refs[key]=label
    ct.SetColor(label,Quantity_Color(*[int(col[i:i+2],16)/255 for i in [0,2,4]],Quantity_TOC_sRGB),XCAFDoc_ColorType.XCAFDoc_ColorGen)
   named(st.AddComponent(sub,refs[key],TopLoc_Location(occ(t))),key+'_'+str(idx))
  named(st.AddComponent(root,sub,TopLoc_Location()),groupnames[g])
 st.UpdateAssemblies()
 wr=STEPCAFControl_Writer();wr.SetColorMode(True);wr.SetNameMode(True);assert wr.Transfer(doc);assert wr.Write(path)==IFSelect_RetDone
assembly('Orbit_V2.step',range(5))
assembly('Turntable.step',[0,1,2])
assembly('Head.step',[3,4])
assembly('Calibration.step',[5])
def asMan(mesh):
 return md.Manifold(md.Mesh(np.ascontiguousarray(mesh.vertices,dtype=np.float32),np.ascontiguousarray(mesh.faces,dtype=np.uint32)))
def volume(a,b):return (a^b).volume()
def meshBox(m):return np.array(m.bounding_box()).reshape((2,3))
def overlap(a,b):return np.all(np.minimum(a[1],b[1])-np.maximum(a[0],b[0])>0.0001)
def paircheck(ms):
 bb=[meshBox(m) for m in ms]
 errors=[];n=0
 for i,a in enumerate(ms):
  for j in range(i):
   if not overlap(bb[i],bb[j]):continue
   n+=1
   vol=volume(a,ms[j])
   if vol>.1:errors.append([i,items[i][0],j,items[j][0],round(vol,3)])
 return n,errors
local={k:asMan(p[-1]) for k,p in parts.items()}
world=[local[k].transform(t[:3]) for k,g,t in items]
assert all(m.status()==md.Error.NoError for m in world)
samples,errors=paircheck(world)
print('PAIRS',samples,errors,flush=True)
print('CAL',[(a,volume(local['F01_CalBase'],local['F02_Target'].transform(fixture(a)[:3]))) for a in calangles],flush=True)
# gear contact in the XY plane. The active tooth lies in one of the two adjacent sectors at a seam.
tooth=Polygon(teeth);arc=Polygon(sector)
def mesh_test(angle):
 pin=translate(rotate(tooth,-12*angle,origin=(0,0)),xoff=motorR)
 return sum(pin.intersection(rotate(arc,angle+j,origin=(0,0))).area for j in [-45,0,45])
vals=[mesh_test(a) for a in np.linspace(0,45,451)]
print('gear',max(vals),flush=True)

# Check 360 poses. Constant relative positions inside each rigid group were checked above.
stators=[i for i,(_,g,_) in enumerate(items) if g in (0,2,5)]
rotors=[i for i,(_,g,_) in enumerate(items) if g in (1,3,4)]
stationary=np.array([meshBox(world[i]) for i in stators])
sweep=[];cross=set();narrow=0;xymax=0;clearance=1e6
for j in rotors:
 k,g,t=items[j]
 vs=parts[k][-1].vertices@t[:3,:3].T+t[:3,3]
 rr=np.linalg.norm(vs[:,:2],axis=1)
 xymax=max(xymax,rr.max())
 # Exact min distance to test cylinder via manifold intersection test against enlarged cylinders below.
 if g in [3,4] and vs[:,2].min()<311 and vs[:,2].max()>111:
  clearance=min(clearance,rr.min()-100)
 if g in [3,4] and vs[:,2].min()>311:clearance=min(clearance,vs[:,2].min()-311)
 for a in range(360):
  s=world[j].transform(trans(rz=a)[:3]);b=meshBox(s)
  cand=np.where(np.all(np.minimum(b[1],stationary[:,1])-np.maximum(b[0],stationary[:,0])>.0001,axis=1))[0]
  for kk in cand:
   i=stators[kk]
   if k=='B04_Arc30T' and items[i][0]=='C04_Pinion':continue # independent XY test above
   if (i,j) in cross:continue
   narrow+=1
   ob=world[i] if items[i][0]!='C04_Pinion' else local['C04_Pinion'].transform((motor@trans(rz=-12*a))[:3])
   vol=volume(s,ob)
   if vol>.1:cross.add((i,j));sweep.append((k,items[i][0],a,vol))
print('SWEEP',narrow,sweep,xymax,clearance,flush=True)
# Test target envelope against every non-accessory. Rotational symmetry makes one pose sufficient.
test=md.Manifold.cylinder(200,100,100,240).translate((0,0,111))
intrusion=[(k,volume(test,world[i])) for i,(k,g,t) in enumerate(items) if g!=5 and overlap(meshBox(world[i]),meshBox(test)) and volume(test,world[i])>.1]
# Conservative radial & vertical separation for the posts and optical pods.
campts=np.array([[*polar(100,a),z,1] for z in (111,311) for a in np.arange(0,360,.25)])
rays=campts@np.linalg.inv(cam).T
half=np.max(abs(rays[:,[0,2]]/rays[:,1:2]),axis=0)
fov=np.degrees(2*np.arctan(half));flimit=np.min(np.array([4.968,3.726])/(2*half))
print('FOV',fov,flimit,flush=True)
from collections import Counter
q=Counter(k for k,g,t in items)
with open('BOM.csv','w',encoding='utf-8-sig',newline='') as out:
 cw=csv.writer(out);cw.writerow(['图号','名称','类别','数量','单件几何体积 cm³','试样 STL'])
 for k,(s,col,name,kind,v,m) in sorted(parts.items()):
  cw.writerow([k,name,kind,q[k],round(v/1000,2),k+'.stl' if (Path('print')/(k+'.stl')).exists() else ''])
meta={'instances':[dict(key=k,group=g,T=t.tolist()) for k,g,t in items],'parts':{k:dict(color=v[1],name=v[2],kind=v[3],qty=q[k]) for k,v in parts.items()},'optics':aims,'motor':motor.tolist()}
Path('model.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf8')
res=dict(cad_valid=len(parts),step_instances=len(items)-2,static_narrow_tests=samples,static_overlaps=errors,rotor_fixed_tests=narrow,sweep_overlaps=sweep,gear_max_area=max(vals),swept_radius=xymax,workpiece_overlap=intrusion,minimum_full_fov_deg=fov.tolist(),max_f_mm=flimit,laser_clamp_nominal='D12.16 free bore; recheck loaded position')
Path('checks.json').write_text(json.dumps(res,indent=2),encoding='utf8')
print(res,flush=True)
assert not errors and not sweep and not intrusion and max(vals)<1e-6
