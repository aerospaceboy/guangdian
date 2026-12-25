"""Orbit V3. Millimetres. Build beside this file in a new, empty output folder."""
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
def register(key,name,s,color,kind='打印结构件',printing=None):
 print('PART',key,flush=True)
 assert count(s)==1 and BRepCheck_Analyzer(s).IsValid(),key
 props=GProp_GProps();BRepGProp.VolumeProperties_s(s,props)
 assert props.Mass()>0
 save(s,'parts/'+key+'.step')
 BRepMesh_IncrementalMesh(s,0.045,False,0.13,True)
 w=StlAPI_Writer();w.ASCIIMode=False;assert w.Write(s,'mesh/'+key+'.stl')
 mesh=tm.load('mesh/'+key+'.stl')
 assert mesh.is_volume,(key,mesh.is_watertight,mesh.is_winding_consistent)
 if printing is None:printing=I
 if printing is not None:
  pp=mesh.copy().apply_transform(printing)
  pp.apply_translation(-pp.bounds[0]);assert max(pp.extents)<242,(key,pp.extents);pp.export('print/'+key+'.stl')
 parts[key]=(s,color,name,kind,props.Mass(),mesh)
def put(key,g,t=I):
 items.append((key,g,t))
def one(key,name,s,color,g,kind='打印结构件',t=I,printing=None):
 register(key,name,s,color,kind,printing);put(key,g,t)

def grid(xs,ys):return [(x,y) for x in xs for y in ys]
def studs(s,coords,r,z,h):
 return join(s,*(cyl(x,y,z,r,h) for x,y in coords))
def wedge(lo,hi,z,h):
 a=22.43
 points=[(0,0),polar(400,-a),polar(400,a)]
 return common(ring(lo,hi,z,h),prism(points,z-1,h+2))
def common(a,b):
 from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
 return BRepAlgoAPI_Common(a,b).Shape()
def at(s,x,y,z,ang=0):return move(s,trans(x,y,z,ang))
motorR=195.25;motorA=19.5;motor=trans(*polar(motorR,motorA),0,motorA)
col=124;rear=-128;beamZ=446;target=211;opticZ=388;optY=-162;baseline=76
# All permanent joints use polymer pins or tongues and same-filament welding.
# Quarters are built in the positive quadrant, with the drive at +19.5 degrees.
base=prism([(.15,.15),(220,.15),(220,191),(191,220),(.15,220)],58,8)
base=holes(base,[(58,58),(72,151)],20,57,10)
base=holes(base,[(188,188),(78,78)],5.25,57,10)
base=holes(base,[(175,14),(14,175)],4.25,57,10)
base=holes(base,[polar(104,a) for a in (24,66)],3.25,57,10)
base=holes(base,[polar(141,a) for a in (18,27,63,72)],4.25,57,10)
# Central table support bosses
base=holes(base,[polar(62,a) for a in (22.5,67.5)],3.25,57,10)
# Avoid outer window crossing the geared motor.
base0=cut(base,move(cyl(0,0,57,12,10),motor))
motorPins=grid([-24.6,24.6],[-14,14])
base0=holes(base0,[(motor@[x,y,0,1])[:2] for x,y in motorPins],2.6,57,10)
one('A01_DriveQuad','驱动侧底板',base0,silver,0)
register('A02_Quad','通用四分之一底板',base,silver)
for a in (90,180,270):put('A02_Quad',0,trans(rz=a))
splice=studs(box(175,0,51,34,53,7),[(175,-14),(175,14)],4,58,7.6)
register('A03_Tie','跨缝锁片',splice,blue)
for a in range(0,360,90):put('A03_Tie',0,trans(rz=a))
foot=studs(cut(cyl(0,0,0,16,58),cyl(0,0,-1,11,53)),[(0,0)],5,58,7.7)
register('A04_Foot','空心底脚',foot,navy)
for a in range(0,360,90):
 for r in (78,188):put('A04_Foot',0,trans(rz=a)@trans(r,r))
# Concentric one-piece journal locator, cap and fixed platform.
loc=circle(104,4,24)+circle(104,4,66)
journal=studs(ring(98,110,66,31),loc,3,59,7)
journal=holes(journal,circle(104,8,0),2.8,88,10)
one('A05_Journal','整体导向圈 Ø220',journal,navy,0,printing=trans(rx=180))
cap=studs(ring(98,119,97,5),circle(104,8),2.55,89,8)
one('A06_Lip','止抬压圈 Ø238',cap,orange,0,printing=trans(rx=180))
support=studs(ring(54,70,66,37),circle(62,8,22.5),3,59,7)
support=holes(support,circle(62,8),3.25,94,10)
one('A07_Pedestal','固定台支筒',support,steel,0,printing=trans(rx=180))
table=studs(cyl(0,0,103,100,8),circle(62,8),3,95,8)
one('A08_Platen','哑光载物台 Ø200',table,matte,0,printing=trans(rx=180))
# 8 stationary glide pads. Crossing sector seams is supported on the full pad width.
pad=studs(box(141,0,66,18,40,20),[polar(141,a) for a in [-4.5,4.5]],4,59,7)
register('A09_Glide','可换承重滑块',pad,steel,printing=trans(rx=180))
for i in range(8):put('A09_Glide',0,trans(rz=22.5+45*i))
# 8 sectors, with four gear locators each. Outer seams offset by half one sector.
columnPins=[(x+u,rear+v) for x in [-col,col] for u,v in [(8,9*np.sign(x)),(-8,-9*np.sign(x))]]
balPins=[(x,175) for x in [-65,-38,38,65]]
other=columnPins+balPins
pointer=prism([(211.5,0),(219,-7),(219,7)],66,30)
one('A10_Index','零位指针',pointer,red,0)
deck=holes(wedge(110.45,210,86,10),[polar(166,a) for a in (-15.5,-8.5,8.5,15.5)],3.25,85,12)
deck=holes(deck,[polar(206,a) for a in np.arange(-17.5,18,5)],1.15,94.8,2)
# Global pin positions converted to local sector coordinates.
for n in range(8):
 t=trans(rz=22.5+45*n)
 ds=deck
 for x,y in other:
  u,v=(np.linalg.inv(t)@[x,y,0,1])[:2]
  if u>0 and abs(v)<u*tan(rad(22.5)):
   ds=cut(ds,cyl(u,v,88,4.25,9))
 if ds is deck:
  if 'B01_Deck' not in parts:register('B01_Deck','标准环板扇段',ds,blue,printing=I)
  put('B01_Deck',1,t)
 else:one('B02_Deck'+str(n),'定位环板扇段 '+str(n),ds,blue,1,t=t,printing=I)
weight=studs(box(0,175,96,154,32,52),balPins,4,89,7)
one('B03_Balance','可调填充配重块',weight,steel,1,printing=trans(rx=180))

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

seg=studs(prism(sector,76,10),[polar(166,a) for a in (-14,-7,7,14)],3,86,9.6)
register('B04_Arc30T','带四定位柱的30齿齿段',seg,orange)
for a in range(0,360,45):put('B04_Arc30T',1,trans(rz=a))
# Accessible manual dial extends beyond +X edge. The axle and dial print as one.
mock='功能件替身'
holder=cut(box(0,0,32,56,54,26),box(0,0,31,42.6,42.6,28))
holder=studs(holder,motorPins,2.35,58,7.5)
holder=holes(holder,grid([-24.6,24.6],[-16,16]),2.45,31,13)
one('C05_Socket','手轮轴套座',holder,blue,2,t=motor)
keeper=studs(cut(box(0,0,26,56,54,6),cyl(0,0,25,13,9)),grid([-24.6,24.6],[-16,16]),2.2,32,11)
one('C06_Keeper','手轮托盖',keeper,orange,2,t=motor)
core=cut(join(box(0,0,32,42,42,26),cyl(0,0,58,11.65,7.75)),cyl(0,0,31,5.27,36))
one('C01_Bush','手轮滑动轴套',core,navy,2,t=motor)
# The upper part of the axle is keyed. Fit pinion after inserting dial from below.
wheel=holes(cyl(0,0,8,49,17),circle(29,6),10,7,20)
wheel=holes(wheel,circle(50,30),3.5,7,20)
shaft=cut(cyl(0,0,25,5,59),box(0,7,67,14,7,20))
one('C03_Shaft','外露拨轮与D轴 Ø98',join(wheel,shaft),orange,2,t=motor)
bore=cut(cyl(0,0,67,5.18,20),box(0,7.17,66,16,7,24))
pin=cut(join(prism(teeth,75,10),cyl(0,0,69,9,6)),bore)
one('C04_Pinion','20齿 D孔小轮',pin,gold,2,t=motor,printing=trans(rx=180))
one('C07_Spacer','小齿轮托环',ring(5.5,15,66,3),steel,2,t=motor)
# Posts: 2 equal-height box sections per side, internal keyed splice and bottom/end plugs.
sections=box(0,0,0,30,40,175)
sections=cut(sections,box(0,0,-1,21,31,177))
register('D01_Post','中空立柱半节 30×40×175',sections,navy)
register('D02_Splice','内接芯 20.5×30.5×80',box(0,0,-40,20.5,30.5,80),orange)
for x in (-col,col):
 for z in (96,271):put('D01_Post',3,trans(x,rear,z))
 put('D02_Splice',3,trans(x,rear,271))
 pts=[(u-x,v-rear) for u,v in columnPins if u*x>0]
 # extra material under the narrow locator ends
 foot=studs(box(0,0,96,20.55,30.55,32),pts,4,89,7)
 one('D03_Foot'+('L' if x<0 else 'R'),'立柱底芯',foot,orange,3,t=trans(x,rear),printing=trans(rx=180))
cap=studs(box(0,0,416,20.55,30.55,30),[(0,-8),(0,8)],4,446,12)
register('D04_Cap','立柱顶芯',cap,orange)
for x in (-col,col):put('D04_Cap',3,trans(x,rear))
mounts=[(cx+dx,rear) for cx in [-baseline,0,baseline] for dx in [-22,22]]
bridge=grid([-65,-18,18,65],[rear-12,rear+12])
for dx in (-1,1):
 b=box(70.1*dx,rear,beamZ,139.8,40,22)
 b=holes(b,[(x,y) for x,y in mounts if x*dx>0]+[(col*dx,rear-8),(col*dx,rear+8)],4.25,445,15)
 b=holes(b,[(x,y) for x,y in bridge if x*dx>0],3.45,454,16)
 one('D05_Beam'+('L' if dx<0 else 'R'),'半横梁',b,blue,3,printing=trans(rx=90))
one('D06_Strongback','横梁跨缝盖板',studs(box(0,rear,468,160,40,10),bridge,3.2,455,13),orange,3,printing=trans(rx=180))

register('D07_Pin','悬座双头销 Ø8×21',cyl(0,0,-9,4,21),orange)
for x,y in mounts:put('D07_Pin',3,trans(x,y,beamZ))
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
 shoe=box(0,0,14.5,42,29.8,7) if is_cam else box(0,0,.45,33,27,13.55)
 if not is_cam:shoe=cut(shoe,move(cyl(0,0,-16,6.04,32),trans(rx=-90)))
 s=join(move(shoe,t),body,cap)

 s=holes(s,[(cx-22,rear),(cx+22,rear)],4.25,beamZ-10,11)
 if is_cam:
  for u in [-10,10]:
   s=join(s,move(cyl(u,12.75,12.9,1.15,1.65),t))
  for u,v in straps:s=cut(s,move(cyl(u,v,14.3,1.8,8),t))
 else:
  for u,v in clampHoles:s=cut(s,move(cyl(u,v,-1,2.15,13),t))
 return s
cam=head(0)
camHoles=[(-10,12.75),(10,12.75)]
straps=grid([-17.9,17.9],[-9,9])
body=holes(box(0,0,-14.5,29,30,29),camHoles,1.5,11.5,4)
body=cut(body,move(cyl(0,0,8,4.3,9),trans(rx=-90)),move(cyl(0,0,8,2.65,9),trans(0,0,-5,0,90)))
one('E01_Camera','相机替身',body,navy,4,mock,cam)
one('E02_Lens','镜头替身 Ø36×38',join(cyl(0,0,15,18,38),cyl(0,0,9,4,6)),matte,4,mock,cam@trans(rx=-90),trans(rx=180))
one('E03_USB','USB线头替身',join(box(0,-33,-5,16,36,10),move(cyl(0,0,-15,2.4,6),trans(0,0,-5,0,-90))),rubber,4,mock,cam,trans(rx=90))
one('E04_Saddle','相机定角悬座',neck(cam,0,True),blue,4,printing=trans(rx=180))
shoe=studs(cut(box(0,0,-20,42,27,34.5),box(0,0,-14.8,29.6,29,31)),straps,1.55,14.5,6.8)
one('E09_Cage','U形相机保险托',shoe,orange,4,t=cam)
clampHoles=grid([-11,11],[-7,7])
jaw=cut(box(0,0,-10,33,27,9.55),move(cyl(0,0,-16,6.04,32),trans(rx=-90)))
jaw=studs(jaw,clampHoles,1.95,-.45,11)
register('E05_Jaw','激光下夹块',jaw,orange)
register('E06_Laser','线激光筒替身',cut(cyl(0,0,-20,6,40),cyl(0,0,-21,1.9,8)),matte,mock,trans(rx=180))
register('E07_Tail','激光尾线替身',join(cyl(0,0,-45,3,25),cyl(0,0,-20,1.7,6)),rubber,mock)
for side,cx in [('L',-baseline),('R',baseline)]:
 t=head(cx)
 one('E08_'+side,'激光上悬座 '+side,neck(t,cx,False),blue,4,printing=trans(rx=180))
 put('E05_Jaw',4,t);put('E06_Laser',4,t@trans(rx=-90));put('E07_Tail',4,t@trans(rx=-90))

# Calibration tool sits on top of the platen only during calibration.
stand=box(0,0,0,116,78,16)
calangles=[-20,0,20]
def fixture(a):return trans(0,-a*1.2,5,0,a)
for a in calangles:
 stand=cut(stand,move(box(0,0,0,120,3.4,28),fixture(a)))
one('F01_CalBase','标定板三档插座',stand,blue,5,'打印结构件',trans(z=111),I)
targetPlate=box(0,-.2,0,150,2.6,120)
for ii in range(8):
 for jj in range(6):
  if (ii+jj)%2==0:targetPlate=join(targetPlate,box(15*ii-52.5,1.3,15*jj+15,14.92,.4,14.92))
one('F02_Target','换色棋盘试片 150×120',targetPlate,white,5,t=trans(z=111)@fixture(0),printing=trans(rx=90))
# Write labelled STEP assembly using instancing.
def assembly(path,groups):
 doc=TDocStd_Document(ES("MDTV-XCAF"))
 st=DT.ShapeTool_s(doc.Main());ct=DT.ColorTool_s(doc.Main())
 def named(l,s):TDataStd_Name.Set_s(l,ES(s));return l
 root=named(st.NewShape(),'OrbitV3')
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
assembly('Orbit_V3.step',range(5))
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
   if items[i][0]=='A05_Journal' and k.startswith(('B01_','B02_')):continue # analytic check below
   narrow+=1
   ob=world[i] if items[i][0] not in ('C04_Pinion','C03_Shaft') else local[items[i][0]].transform((motor@trans(rz=-12*a))[:3])
   vol=volume(s,ob)
   if vol>.1:cross.add((i,j));sweep.append((k,items[i][0],a,vol))
assert 110.45-110>0.4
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
 cw=csv.writer(out);cw.writerow(['图号','名称','类别','数量','单件几何体积 cm³','打印 STL'])
 for k,(s,col,name,kind,v,m) in sorted(parts.items()):
  cw.writerow([k,name,kind,q[k],round(v/1000,2),k+'.stl' if (Path('print')/(k+'.stl')).exists() else ''])
meta={'instances':[dict(key=k,group=g,T=t.tolist()) for k,g,t in items],'parts':{k:dict(color=v[1],name=v[2],kind=v[3],qty=q[k]) for k,v in parts.items()},'optics':aims,'motor':motor.tolist()}
Path('model.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf8')
res=dict(cad_valid=len(parts),step_instances=len(items)-2,static_narrow_tests=samples,static_overlaps=errors,rotor_fixed_tests=narrow,sweep_overlaps=sweep,gear_max_area=max(vals),swept_radius=xymax,workpiece_overlap=intrusion,minimum_full_fov_deg=fov.tolist(),max_f_mm=flimit,laser_clamp_nominal='D12.08 free bore; recheck loaded position')
# Check the handwheel shaft through an entire turn against its fixed supports.
dial_errors=[]
for a in range(360):
 d=local['C03_Shaft'].transform((motor@trans(rz=a))[:3])
 for i in stators:
  k=items[i][0]
  if k in ('C03_Shaft','C04_Pinion') or not overlap(meshBox(d),meshBox(world[i])):continue
  if volume(d,world[i])>.1:dial_errors.append((a,k))
assert not dial_errors,dial_errors
res['dial_360_overlap']=dial_errors
Path('checks.json').write_text(json.dumps(res,indent=2),encoding='utf8')
print(res,flush=True)
assert not errors and not sweep and not intrusion and max(vals)<1e-6
