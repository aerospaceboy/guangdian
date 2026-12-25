# Fixed optics, motorized central stage. Lengths mm, Z=0 is the top surface.
from pathlib import Path
import math,json,sys,os
import numpy as np
from math import sin,cos,radians,pi,degrees,atan2,hypot,sqrt
R=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R/'engine'))
os.chdir(R)
cfg=json.loads(Path('parameters.json').read_text(encoding='utf8'))
spec={};items=[]
def add(k,title,mat,ops,pos=(0,0,0),g='drive',rx=0,rz=0,ry=0,extra=False):
 if k not in spec:spec[k]=dict(title=title,mat=mat,ops=ops)
 if not extra:place(k,pos,g,rx,rz,ry)
def place(k,pos=(0,0,0),g='drive',rx=0,rz=0,ry=0):
 items.append(dict(k=k,pos=list(pos),g=g,rx=rx,ry=ry,rz=rz))
def box(w,d,h,z=0,x=0,y=0):return ('b',w,d,h,(x,y),z)
def cy(d,h,z=0,x=0,y=0):return ('c',d,h,(x,y),z)
def ring(d,i,h,z=0):return ('r',d,i,h,(0,0),z)
def grid(xs,ys):return [(x,y) for x in xs for y in ys]
def circle(r,n,a=0):return [(r*cos(radians(a+360*i/n)),r*sin(radians(a+360*i/n))) for i in range(n)]
def drill(d,pts,z):return ('h',d,pts,z)
def slot(plane,off,coords,w):return ('s',plane,off,coords,w)
def facehole(plane,off,d,pts):return ('f',plane,off,pts,d)
def pocket(w,d,depth,x,y,z):return ('p',w,d,depth,(x,y),z)
al='Al';p='PLA';st='Steel';ref='Ref'
D=cfg['table_d'];shaft=cfg['shaft'];P=cfg['pitch'];Z1=cfg['teeth1'];Z2=cfg['teeth2']
r=P*Z1/(2*pi);u=P*Z2/(2*pi)
def beltlength(c):return 2*sqrt(c*c-(u-r)**2)+pi*(u+r)+2*(u-r)*math.asin((u-r)/c)
lo,hi=80,170
for _ in range(60):
 c=(lo+hi)*.5
 if beltlength(c)<cfg['belt']:lo=c
 else:hi=c
C=round(c,5)
# lower drive and independent spindle
add('T01_Bearing','6001 支承轴承包络','Bearing',[ring(28,shaft,8)],(0,0,-48))
place('T01_Bearing',(0,0,-93))
add('T02_Spindle','精磨主轴及定位轴肩',st,[cy(shaft,94,-100),cy(17,4,-40)],g='spin')
add('T03_Hub','上法兰盘',al,[ring(56,shaft,6,-12),drill(4.4,circle(21,4,45),-6),ring(26,shaft,7,-19)],g='spin')
add('T04_Table','哑光载物盘', 'BlackAl',[cy(D,6,-6),drill(4.4,circle(21,4,45),0),('fblind','XY',0,circle(21,4,45),8.4,3)],g='spin')
add('T05_Pulley','72T 从动同步轮 节径包络',al,[ring(2*u,shaft,12,-32),ring(24,shaft,4,-36),ring(24,shaft,1,-20)],g='spin')
# Open lower shoulder and bearing cartridge. Bearings seated from each end.
add('T06_Seat','双轴承座',al,[ring(46,20,61,-101),('fblind','XY',-40,[(0,0)],28,8),('fup','XY',-101,[(0,0)],28,16),ring(80,34,11,-112),drill(5.4,circle(32,4,45),-99)],g='drive')
add('T07_Retainer','轴承下压环',al,[ring(27.9,20,8,-101)])
add('T08_HomeMark','下表面零位磁标','Magnet',[cy(6,3)],(0,75,-9),'spin')
add('T09_Hall','数字霍尔开关包络','PCB',[box(16,9,3.5)],(0,75,-13.8))
add('T10_HallClip','霍尔可调固定片',p,[box(44,19,3),pocket(16.5,9.5,2.8,0,0,3),slot('XY',3,[((-15,-3),(-15,3)),((15,-3),(15,3))],3.5)],(0,75,-14))
add('T11_Emm42','张大头 42 机身与止口暂定','Motor',[box(42,42,cfg['motor_L'],-40-cfg['motor_L']),cy(22,2,-40),('fblind','XY',-40,grid([-15.5,15.5],[-15.5,15.5]),3,4),drill(5,[(0,0)],-38)],(C,0,0))
add('T18_Driver','Emm V5.0 尾板与侧插包络','Driver',[box(44,44,cfg['motor_driver']),box(14,20,10,4,29)],(C,0,-40-cfg['motor_L']-cfg['motor_driver']))
add('T12_Axis','电机轴参考',st,[cy(5,24,-40)],(C,0,0))
add('T13_Pin','16T 主动同步轮节径包络',al,[ring(2*r,5,12,-32),ring(13,5,3,-35)],(C,0,0))
add('T14_Tension','电机张紧桥板',al,[box(74,66,4),slot('XY',4,[((-4,0),(4,0))],22.6),slot('XY',4,[((x-4,y),(x+4,y)) for x,y in grid([-15.5,15.5],[-15.5,15.5])],3.6),drill(4.5,grid([-30,30],[-26,26]),4)],(C,0,-40))
for x,y in grid([-30,30],[-26,26]):add('T15_Pillar','桥板隔柱',al,[ring(10,4.3,72)],(C+x,y,-112))
# Timing belt envelope via two tangent runs and arcs, built from an exact tangent path.
add('T16_Belt','3M 同步带外包络','Belt',[('belt',u,r,C,1.8,9)],(0,0,-30.5))

for it in items:
 if it['k'].startswith(('T11','T12','T13','T14','T15','T16','T18')):
  it['pos'][:2]=[-u for u in it['pos'][:2]];it['rz']+=180

# independent frame. Post axis offset 43 mm laterally so shaft never crosses optics.
def xy(p,az,x,y):
 a=radians(az);return (float(p[0]+x*cos(a)-y*sin(a)),float(p[1]+x*sin(a)+y*cos(a)))
def pos(p,az,x,y,z):return (*xy(p,az,x,y),z)
origin=np.array(cfg['aim'],float)
layout={}
for name in ('camera','A','B'):
 v=np.array(cfg[name],float)
 if name=='A':v+=(v-origin)*cfg['A_setback']/np.linalg.norm(v-origin)
 yaw=degrees(atan2(v[0],-v[1]))
 pitch=degrees(atan2(v[2]-origin[2],hypot(v[0],v[1])))
 layout[name]=(v.tolist(),yaw,cfg['camera_pitch'] if name=='camera' else pitch)

from shapely.geometry import Polygon
center=cfg['center'][0]
xx,yy=cfg['post_X'],cfg['post_Y']
deck=[box(478,478,1.5,-15.5,center,center),drill(35,[(0,0)],-13),drill(3.4,[(-15,75),(15,75)],-13)]
basePost=[];centers=[]
def rectangle(center,az,w,d):
 return [xy(center,az,x,y) for x,y in [(-w/2,-d/2),(w/2,-d/2),(w/2,d/2),(-w/2,d/2)]]
for name,(v,az,pitch) in layout.items():
 mount=xy(v,az,xx,yy);centers.append(mount)
 basePost.extend([xy(mount,az,0,y) for y in (-10,10)])
 deck.append(('polycut',-13,rectangle(mount,az,21.2,41.2)))
corners=grid([-343,113],[-343,113])
powerXY=(-210,-202)
baseops=[box(478,478,3,-115,center,center),drill(5.5,basePost+corners+circle(32,4,45),-111),drill(4.5,grid([-C-30,-C+30],[-26,26]),-111)]
baseops+=[drill(18,[(-156,90)],-111),drill(4.4,grid([-270,-150],[-231,-173]),-111)]
deck.append(drill(3.5,circle(102,4,45),-13))
deck.append(drill(18,[(-156,90)],-13))
deck.append(drill(4.5,corners,-13))
add('A01D_Base','偏置平台铝底板',al,baseops,g='frame')
add('A02D_Deck','偏置传动盖板',al,deck,g='frame')
# Flat triangular shear tie instead of three free ends, one laser-cut part.
def clean(poly):return [(round(float(x),6),round(float(y),6)) for x,y in list(poly.exterior.coords)[:-1]]
tube=Polygon(centers)
outer=tube.buffer(22,quad_segs=3).intersection(Polygon([(-350,-350),(120,-350),(120,120),(-350,120)]))
inner=tube.buffer(-15,join_style=2)
add('A06_Brace','三角闭合顶拉板',al,[('poly','XY',312,clean(outer),3),('polycut',316,clean(inner)),drill(5.5,basePost,316)],g='frame')
for x,y in corners:add('A03_Standoff','防护隔板支柱',al,[ring(14,4.5,96.5)],(x,y,-112),'frame')
add('A04_Lip','防夹环 侧隙1.5',p,[ring(216,193,3),ring(202,193,10),drill(3.4,circle(102,4,45),4)],(0,0,-14),'frame')
# Slotted 2040 interface profile with relief around structural webs.
for name,(v,az,pitch) in layout.items():
 L=424
 ops=[box(20,40,L)]
 for sign in (-1,1):
  for y in [-10,10]:
   coords=[(12,-3),(8,-3),(8,-5.5),(3.6,-5.5),(3.6,5.5),(8,5.5),(8,3),(12,3)]
   ops.append(('polycut',L+1,[(sign*x,y+dy) for x,dy in coords]))
  coords=[(-3,21),(-3,18),(-5.4,18),(-5.4,16.95),(5.4,16.95),(5.4,18),(3,18),(3,21)]
  ops.append(('polycut',L+1,[(x,sign*y) for x,y in coords]))
 ops+=[drill(4.3,[(0,-10),(0,10)],L+1),pocket(16,6.4,L+2,0,0,L+1)]
 add('A05D_2040','2040 型材 L'+str(L),al,ops,pos(v,az,xx,yy,-112),'frame',0,az)
# Nonproduct conservative maximum target. No chuck or clamp.
add('X01_Sweep','最大旋转包络 Ø200 高200','Test',[cy(cfg['target_d'],cfg['target_h'])],g='envelope')

def bolt_ops(d,L,head,hh):return [cy(d,L,-L),cy(head,hh)]
def rotmat(a,axis):
 s=sin(radians(a));c=cos(radians(a))
 return [np.array([[1,0,0],[0,c,-s],[0,s,c]]),np.array([[c,0,s],[0,1,0],[-s,0,c]]),np.array([[c,-s,0],[s,c,0],[0,0,1]])][axis]
def orient(M):
 return degrees(atan2(M[2,1],M[2,2])),degrees(atan2(M[1,0],M[0,0])),degrees(atan2(-M[2,0],hypot(M[2,1],M[2,2])))
# Bilateral fork. Shoulder bolts from both sides stop within their own brass inserts.
fork=[box(66.6,30,7,-44,0,-16)]
for sign in (-1,1):
 fork.append(box(8,64,69,-37,sign*29.3,-2))
 fork.append(('poly','XZ',-29,[(sign*14,-37),(sign*25.5,-37),(sign*25.5,-25)],6))
fork.extend([box(7.7,24,66,-34,37.15,-21),
 facehole('YZ',43,4.5,[(0,0)]),('arc','YZ',43,(0,0),24,78,24,4.6),
 ('s2','YZ',42,[((-27,-21),(-14,-21)),((-27,20),(-14,20))],5.5,17.5)])
ins=[('fblind','YZ',25.1,[(0,0),(0,24)],5.7,8.3),('fup','YZ',-25.1,[(0,0),(0,24)],5.7,8.3)]
camref=cfg['body'];hy=camref[1]/2-cfg['camera_hole_edge'];hx=cfg['camera_hole_pitch']/2
shoe=[box(50,29,5.5,-20.2),box(10.5,30,46,-14.7,19.75),box(10.25,30,46,-14.7,-19.875),
 ('fblind','YZ',25.1,[(hy,hx),(hy,-hx)],3.4,11),
 ('fblind','YZ',25.1,[(hy,hx),(hy,-hx)],6.2,4.6)]+ins
# Lens must clear the full-width front edge. All side cheeks end flush with the body.
L=cfg['laser_l']; bore=cfg['laser_d']+.16
cpt=grid([-10,10],[-7,7])
collar=[box(50,26,11.6,.4),box(10,26,41,-10,-20),box(10,26,41,-10,20),
 facehole('XZ',14,bore,[(0,0)]),('fup','XY',.35,cpt,4.3,9)]+ins
jaw=[box(29,26,10.6,-11),facehole('XZ',14,bore,[(0,0)]),drill(3.4,cpt,1)]
for name,(v,az,pitch) in layout.items():
 add('P03E_Fork','通用双耳带三角筋俯仰叉',p,fork,v,'optic',0,az)
 Q=rotmat(az,2)@rotmat(-pitch,0)
 def w(x,y,z):return (np.array(v)+Q@[x,y,z]).tolist()
 def mounted(k,label,mat,ops):
  add(k,label,mat,ops,v,'optic',-pitch,az)
 if name=='camera':
  mounted('P01D_Cage','竖装双侧相机架',p,shoe)
  aa=orient(Q@rotmat(-90,1))
  add('O01_Camera','MV-CS016-10UC 机身',ref,[box(*camref,-camref[2]/2),('fup','XY',-14.5,[(-hx,hy),(hx,hy)],3,3)],v,'optic',*aa)
  mounted('O02D_Lens','MVL-HF0628M-6MPE Ø39×32.53','Glass',[('bossC','XZ',15,(0,0),cfg['lens_d'],cfg['lens_l'])])
  add('O03D_USB','USB3 尾部45mm走线空间',ref,[box(18,45,11,-9,0,-37.5)],v,'optic',*aa)
  for z in [-hx,hx]:add('S01_M3_8','相机低头 M3×8',st,bolt_ops(3,8,5.5,2.6),w(20.5,hy,z),'bolt',0,az,90)
 else:
  mounted('P02D_Collar','激光上夹与双侧耳',p,collar)
  mounted('P02D_Jaw','激光下压块',p,jaw)
  mounted('O04_Laser','650nm 一字线模组暂估','Laser',[('bossC','XZ',-L/2,(0,0),cfg['laser_d'],L)])
  mounted('O05_Wire','激光尾线护套',ref,[('bossC','XZ',-L/2-24,(0,0),6,24)])
  for x,y in cpt:
   add('S02D_Clamp','激光压块 M3×18',st,bolt_ops(3,18,5.5,3),w(x,y,-11),'bolt',180-pitch,az)
   add('S03D_Bush','M3 嵌件','Brass',[ring(4.2,3.1,8)],w(x,y,.45),'bolt',-pitch,az)
 for z in [-21,20]:
  add('S04D_Slide','调节螺栓 M5×25',st,bolt_ops(5,25,9,5),pos(v,az,21.9,-20,v[2]+z),'bolt',0,az,-90)
  add('S07D_Washer','M5 隔垫',st,[ring(10,5.4,3.4)],pos(v,az,21.9,-20,v[2]+z),'bolt',0,az,90)
  add('S10_Tnut','2040 槽螺母 M5',st,[box(4,10,12,-6,0,0),facehole('YZ',3,5,[(0,0)])],pos(v,az,45.2,-20,v[2]+z),'bolt',0,az)
 for s in [-1,1]:
  for h in [0,24]:
   add('S05_Pivot','枢轴与锁紧 M4×16',st,bolt_ops(4,16,8,4),w(34.3*s,0,h),'bolt',0,az,s*90)
   add('S08_LockWasher','M4 垫片',st,[ring(9,4.4,1)],w(33.3*s,0,h),'bolt',0,az,s*90)
   add('S06_Insert','M4 金属嵌件占位','Brass',[ring(5.6,4,7.8)],w(17.2*s,0,h),'bolt',0,az,s*90)

add('E03_STM32','STM32 控制板待定孔位','PCB',[box(100,72,18)],(-210,-202,-101),'electric')
tray=[box(136,100,4),pocket(106,78,2,0,0,4),slot('XY',4,[((x,y-9),(x,y+9)) for x,y in grid([-60,60],[-29,29])],4.4)]
for x,y in grid([-43,43],[-29,29]):tray+=[cy(9,9,2,x,y)]
tray+=[drill(3.3,grid([-43,43],[-29,29]),12)]
add('P10_Control','控制板可拆支架 孔距待核',p,tray,(-210,-202,-112),'electric')
add('E04_Boot','不透光双层穿线胶套','Seal',[ring(17.8,10,4)],(-156,90,-116),'electric')
place('E04_Boot',(-156,90,-15.5),'electric')
add('E05_Baffle','错位走线遮光盒',p,[box(53,62,38),pocket(46,55,35,0,0,38),('rect','XZ',33,-8,8,12,26)],(-156,90,-53.5),'electric')
# Clip in unused groove on outside face of each post.
clip=[box(6,20,22,0,3),box(11,16,4,0,11.5),box(11,16,4,18,11.5),facehole('YZ',8,5.4,[(0,11)])]
for name,(v,az,pitch) in layout.items():add('P11_Clip','固定线缆扎带夹',p,clip,pos(v,az,61,0,118),'electric',0,az)

for x in (-354.25,124.25):add('G01D_Side','侧面消光薄铝板','Shade',[('boss','YZ',-.25,-239,239,0,440,.5)],(x,-115,-115),'cover')
add('G02D_Rear','背面消光板','Shade',[('boss','XZ',-.25,-239.5,239.5,0,440,.5)],(-115,-354.25,-115),'cover')
add('G03D_Door','前快拆遮光门','Door',[('boss','XZ',-.25,-239.5,239.5,0,440,.5)],(-115,124.25,-115),'cover')
add('G04D_Roof','顶盖','Shade',[box(479,479,.5)],(-115,-115,325),'cover')
for x in [-1,1]:
 for y in [-1,1]:
  az={(1,1):0,(-1,1):90,(-1,-1):180,(1,-1):270}[(x,y)]
  add('G05D_Return','折边遮光护角','Shade',[('boss','XZ',-1,-14,0,0,339,1),('boss','YZ',-1,-14,0,0,339,1)],(-115+239*x,-115+239*y,-14),'cover',0,az)
  add('G06D_Foot','防滑脚垫','Seal',[cy(28,8)],(-115+207*x,-115+207*y,-123),'frame')
  add('P12_Corner','顶部护罩内角连接块',p,[box(20,20,14),drill(3.4,[(0,0)],14),facehole('YZ',11,3.3,[(0,5)])],(-115+228*x,-115+228*y,311),'cover',0,az)
add('G07_Interlock','门联锁开关','Switch',[box(24,18,40)],(95,100,185),'cover')
add('G08_Key','门联锁触发舌','Ins',[box(14,15,14)],(95,116.5,198),'cover')
add('G09_Support','联锁固定角座',p,[box(16,28,48),box(24,6,48,0,-20,-11)],(115,94,181),'cover')
for x in [-290,74]:
 for z in [-65,267]:add('G10_Latch','快拆门压扣接口','Switch',[box(23,14,28)],(x,117,z),'cover')

# Folded mid-panel stiffeners with the same cross section as the corner returns.
for x,y,angle in [(124,-110,0),(-354,-110,180),(-117,124,0),(-117,-354,180)]:
 place('G05D_Return',(x,y,-14),'cover',0,angle)

# Secondary mechanical connections. Clamp collar is modelled as a supplier envelope.
add('T17_Collar','主轴下限位夹环',st,[ring(19,12,6)],(0,0,-99),'spin')
for x,y in circle(21,4,45):
 add('S09_Table','台面低头 M4×8',st,bolt_ops(4,8,7.6,2.6),(x,y,-3),'spin')

for v,az,pitch in layout.values():
 for delta in (-10,10):
  add('S11_Anchor','型材底端 M5×16',st,bolt_ops(4.2,16,8.5,4),pos(v,az,xx,yy+delta,-115),'bolt',180,az)
  add('S13_Top','型材顶端 M5×16',st,bolt_ops(4.2,16,8.5,4),pos(v,az,xx,yy+delta,315),'bolt',0,az)
for x,y in grid([-15.5,15.5],[-15.5,15.5]):
 add('S12_Motor','电机锁紧 M3×8',st,bolt_ops(3,8,5.5,2.8),(-C+x,y,-36),'bolt')
