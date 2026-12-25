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
add('T11_Motor','42CME06D 机身与止口','Motor',[box(42,42,70,-110),cy(22,2,-40),('fblind','XY',-40,grid([-15.5,15.5],[-15.5,15.5]),3,4),drill(5,[(0,0)],-38)],(C,0,0))
add('T12_Axis','电机轴参考',st,[cy(5,24,-40)],(C,0,0))
add('T13_Pin','16T 主动同步轮节径包络',al,[ring(2*r,5,12,-32),ring(13,5,3,-35)],(C,0,0))
add('T14_Tension','电机张紧桥板',al,[box(74,66,4),slot('XY',4,[((-4,0),(4,0))],22.6),slot('XY',4,[((x-4,y),(x+4,y)) for x,y in grid([-15.5,15.5],[-15.5,15.5])],3.6),drill(4.5,grid([-30,30],[-26,26]),4)],(C,0,-40))
for x,y in grid([-30,30],[-26,26]):add('T15_Pillar','桥板隔柱',al,[ring(10,4.3,72)],(C+x,y,-112))
# Timing belt envelope via two tangent runs and arcs, built from an exact tangent path.
add('T16_Belt','3M 同步带外包络','Belt',[('belt',u,r,C,1.8,9)],(0,0,-30.5))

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
 layout[name]=(v.tolist(),yaw,pitch)
baseH=circle(32,4,45)+[(C+x,y) for x,y in grid([-30,30],[-26,26])]
deck=[box(438,438,1.5,-15.5),drill(35,[(0,0)],-13),drill(3.4,[(-15,75),(15,75)],-13)]
basePost=[]
def rectangle(center,az,w,d):
 return [xy(center,az,x,y) for x,y in [(-w/2,-d/2),(w/2,-d/2),(w/2,d/2),(-w/2,d/2)]]
for name,(v,az,pitch) in layout.items():
 mount=xy(v,az,43,-40)
 basePost.extend([xy(mount,az,0,y) for y in (-10,10)])
 deck.append(('polycut',-13,rectangle(mount,az,21.2,41.2)))
# Corner pillars and side supports
corners=grid([-208,208],[-208,208])
baseops=[box(438,438,4,-116),drill(5.5,basePost+corners+circle(32,4,45),-111),drill(4.5,[(C+x,y) for x,y in grid([-30,30],[-26,26])],-111)]
baseops+=[drill(18,[(-156,90)],-111)]
# four M3 attachment points for turntable finger guard
deck.append(drill(3.5,circle(102,4,45),-13))
deck.append(drill(18,[(-156,90)],-13))
deck.append(drill(4.5,corners,-13))
baseops+=[drill(4.4,grid([-176,-48],[-85,-33])+grid([-60,60],[110,168]),-111)]
add('A01R_Plate','固定铝底板',al,baseops,g='frame')
add('A02_Deck','隔离传动夹层盖板',al,deck,g='frame')
for x,y in corners:add('A03_Standoff','防护隔板支柱',al,[ring(14,4.5,96.5)],(x,y,-112),'frame')
add('A04_Lip','防夹环 侧隙1.5',p,[ring(216,193,3),ring(202,193,10),drill(3.4,circle(102,4,45),4)],(0,0,-14),'frame')
# Slotted 2040 interface profile with relief around structural webs.
for name,(v,az,pitch) in layout.items():
 L={'camera':425,'A':375,'B':465}[name]
 ops=[box(20,40,L)]
 for sign in (-1,1):
  for y in [-10,10]:
   coords=[(12,-3),(8,-3),(8,-5.5),(3.6,-5.5),(3.6,5.5),(8,5.5),(8,3),(12,3)]
   ops.append(('polycut',L+1,[(sign*x,y+dy) for x,dy in coords]))
  coords=[(-3,21),(-3,18),(-5.4,18),(-5.4,16.95),(5.4,16.95),(5.4,18),(3,18),(3,21)]
  ops.append(('polycut',L+1,[(x,sign*y) for x,y in coords]))
 ops+=[drill(4.3,[(0,-10),(0,10)],L+1),pocket(16,6.4,L+2,0,0,L+1)]
 add('A05L_2040_'+name,'2040 型材 L'+str(L),al,ops,pos(v,az,43,-40,-112),'frame',0,az)
# Nonproduct conservative maximum target. No chuck or clamp.
add('X01_Sweep','最大旋转包络 Ø200 高200','Test',[cy(cfg['target_d'],cfg['target_h'])],g='envelope')

def bolt_ops(d,L,head,hh):return [cy(d,L,-L),cy(head,hh)]
camref=cfg['body'];hy=camref[1]/2-cfg['camera_hole_edge'];hx=cfg['camera_hole_pitch']/2
# Positive local Z lock is kept away from the column and its T-slot bolts.
fork=[box(8,94,65,-35,29,-17),facehole('YZ',34,4.5,[(0,0)]),('arc','YZ',34,(0,0),24,55,20,4.6),
slot('YZ',34,[((-58,-19),(-36,-19)),((-58,18),(-36,18))],5.5)]
# L camera shoe; no through rod across the housing.
ins=[('fblind','YZ',25.1,[(0,0),(0,24)],5.7,8)]
shoe=[box(41,30,6,-20.5,4.5,0),box(10,29,62,-31,20,0),
 drill(3.4,[(-hx,hy),(hx,hy)],-14.5)]
for y in [-11,2]:
 shoe+=[('poly','XZ',y,[(-4,-20.5),(15.2,-20.5),(15.2,-29)],4)]
shoe+=ins
# Ø12 laser is a replaceable design parameter.
L=cfg['laser_l'];bore=cfg['laser_d']+.25
collar=[('bossC','XZ',-13,(0,0),26,26),box(19,24,42,-11,15.5,0),
 box(12,26,12,10),facehole('XZ',14,bore,[(0,0)]),('rect','XZ',14,-1,1,4,24),
 ('fblind','YZ',25.1,[(-7,17),(7,17)],7.3,19.1),facehole('YZ',26,3.4,[(-7,17),(7,17)])]+ins
# right hand ear on each head, rear cable envelope
for name,(v,az,pitch) in layout.items():
 add('P03R_Fork','通用滑轨俯仰臂',p,fork,v,'optic',0,az)
 def mounted(k,label,mat,ops):
  add(k,label,mat,ops,v,'optic',-pitch,az)
 if name=='camera':
  mounted('P01R_Camera','加强筋相机托架',p,shoe)
  mounted('O01_Camera','MV-CS016-10UC 机身',ref,[box(*camref,-camref[2]/2),('fup','XY',-14.5,[(-hx,hy),(hx,hy)],3,3)])
  mounted('O02_Lens','C口镜头包络','Glass',[('bossC','XZ',15,(0,0),cfg['lens_d'],cfg['lens_l'])])
  mounted('O03_USB','USB3 直插头与尾部空间','Ref',[box(18,44,11,-9,0,-37)])
  for x in [-hx,hx]:
   # small head below platform, 2.0 mm thread engagement
   add('S01_M3_8','相机低头 M3×8',st,bolt_ops(3,8,5.5,2.6),pos(v,az,x,hy*cos(radians(pitch))-20.5*sin(radians(pitch)),v[2]-hy*sin(radians(pitch))-20.5*cos(radians(pitch))),'bolt',180-pitch,az)
 else:
  mounted('P02R_Collar','双激光共用开缝夹套',p,collar)
  mounted('O04_Laser','650nm 一字线模组暂估','Laser',[('bossC','XZ',-L/2,(0,0),cfg['laser_d'],L)])
  mounted('O05_Wire','激光尾线护套',ref,[('bossC','XZ',-L/2-24,(0,0),6,24)])
  for ly in [-7,7]:
   a=radians(pitch);y=ly*cos(a)+17*sin(a);z=-ly*sin(a)+17*cos(a)
   add('S02_Clamp','夹套螺栓 M3×18',st,bolt_ops(3,18,5.5,3),pos(v,az,6,y,v[2]+z),'bolt',0,az,90)
   add('S03_Nut','M3 防松螺母包络',st,[ring(6.2,3.15,4)],pos(v,az,-10,y,v[2]+z),'bolt',0,az,90)
 for z in [-19,18]:
  # enter post from the inside face
  add('S04R_Slide','调节螺栓 M5×16',st,bolt_ops(5,16,9,5),pos(v,az,23.4,-50,v[2]+z),'bolt',0,az,-90)
  add('S07_SlideWasher','M5 垫片包络',st,[ring(10,5.4,1.6)],pos(v,az,23.4,-50,v[2]+z),'bolt',0,az,90)
 for h in [0,24]:
  a=radians(pitch);y=h*sin(a);z=h*cos(a)
  add('S05_Pivot','枢轴与锁紧 M4×16',st,bolt_ops(4,16,8,4),pos(v,az,34,y,v[2]+z),'bolt',0,az,90)
  add('S08_LockWasher','M4 垫片',st,[ring(9,4.4,1)],pos(v,az,33,y,v[2]+z),'bolt',0,az,90)
  add('S06_Insert','M4 金属嵌件占位','Brass',[ring(5.6,4,7.8)],pos(v,az,17.2,y,v[2]+z),'bolt',0,az,90)

# Fixed service side and access side (+Y), target tray stays open when the front cover is removed.
add('E01_CL42','CL42D 安装空间','Driver',[box(116,69.2,26.5)],(-112,-59,-108),'electric')
add('E02_Plate','驱动器铝散热安装板',al,[box(142,90,4),slot('XY',4,[((x,y-5),(x,y+5)) for x,y in grid([-64,64],[-26,26])],4.4)],(-112,-59,-112),'electric')
add('E03_STM32','STM32 控制板待定孔位','PCB',[box(100,72,18)],(0,139,-101),'electric')
tray=[box(136,100,4),pocket(106,78,2,0,0,4),slot('XY',4,[((x,y-9),(x,y+9)) for x,y in grid([-60,60],[-29,29])],4.4)]
for x,y in grid([-43,43],[-29,29]):tray+=[cy(9,9,2,x,y)]
tray+=[drill(3.3,grid([-43,43],[-29,29]),12)]
add('P10_Control','控制板可拆支架 孔距待核',p,tray,(0,139,-112),'electric')
add('E04_Boot','不透光双层穿线胶套','Seal',[ring(17.8,10,4)],(-156,90,-116),'electric')
place('E04_Boot',(-156,90,-15.5),'electric')
add('E05_Baffle','错位走线遮光盒',p,[box(53,62,38),pocket(46,55,35,0,0,38),('rect','XZ',33,-8,8,12,26)],(-156,90,-53.5),'electric')
# Clip in unused groove on outside face of each post.
clip=[box(6,20,22,0,3),box(11,16,4,0,11.5),box(11,16,4,18,11.5),facehole('YZ',8,5.4,[(0,11)])]
for name,(v,az,pitch) in layout.items():add('P11_Clip','固定线缆扎带夹',p,clip,pos(v,az,53,-40,118),'electric',0,az)
# Full sheet-metal light barrier; top and walls close on continuous overlap strips.
for x in (-219.25,219.25):add('G01_Side','左右遮光侧壁','Shade',[('boss','YZ',-.25,-219,219,0,481,.5)],(x,0,-116),'cover')
add('G02_Rear','后遮光壁','Shade',[('boss','XZ',-.25,-219.5,219.5,0,481,.5)],(0,-219.25,-116),'cover')
add('G03_Door','前置整幅快拆门','Door',[('boss','XZ',-.25,-219.5,219.5,0,481,.5)],(0,219.25,-116),'cover')
add('G04_Roof','遮光顶盖','Shade',[box(439,439,.5)],(0,0,365),'cover')
for x in [-1,1]:
 for y in [-1,1]:
  az={(1,1):0,(-1,1):90,(-1,-1):180,(1,-1):270}[(x,y)]
  add('G05_Return','角部遮光折边','Shade',[('boss','XZ',-1,-14,0,0,379,1),('boss','YZ',-1,-14,0,0,379,1)],(219*x,219*y,-14),'cover',0,az)
  add('G06_Foot','橡胶脚垫','Seal',[cy(28,12)],(192*x,192*y,-128),'frame')
  add('P12_Corner','顶部护罩内角连接块',p,[box(20,20,14),drill(3.4,[(0,0)],14),facehole('YZ',11,3.3,[(0,5)])],(208*x,208*y,351),'cover',0,az)
# Door positive-opening switch envelope with separate actuator and two catches.
add('G07_Interlock','门联锁开关','Switch',[box(24,18,40)],(190,195,185),'cover')
add('G08_Key','门联锁触发舌','Ins',[box(14,15,14)],(190,211.5,198),'cover')
add('G09_Support','联锁固定角座',p,[box(16,28,48),box(24,6,48,0,-20,-11)],(210,189,181),'cover')
for x in [-174,174]:
 for z in [-65,285]:add('G10_Latch','快拆门压扣接口','Switch',[box(23,14,28)],(x,212,z),'cover')

# Secondary mechanical connections. Clamp collar is modelled as a supplier envelope.
add('T17_Collar','主轴下限位夹环',st,[ring(19,12,6)],(0,0,-99),'spin')
for x,y in circle(21,4,45):
 add('S09_Table','台面低头 M4×8',st,bolt_ops(4,8,7.6,2.6),(x,y,-3),'spin')
for v,az,pitch in layout.values():
 for z in [-19,18]:
  # sliding nut viewed down the profile. FE section preserves a 0.3 mm installation gap
  add('S10_Tnut','2040 槽螺母 M5',st,[box(4,10,12,-6,0,0),facehole('YZ',3,5,[(0,0)])],pos(v,az,37.2,-50,v[2]+z),'bolt',0,az)
for v,az,pitch in layout.values():
 for delta in (-10,10):
  add('S11_Anchor','型材底端 M5×16',st,bolt_ops(4.2,16,8.5,4),pos(v,az,43,-40+delta,-116),'bolt',180,az)
for x,y in grid([-15.5,15.5],[-15.5,15.5]):
 add('S12_Motor','电机锁紧 M3×8',st,bolt_ops(3,8,5.5,2.8),(C+x,y,-36),'bolt')
