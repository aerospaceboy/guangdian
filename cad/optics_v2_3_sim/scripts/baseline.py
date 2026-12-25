"""Optical search before CAD. All lengths mm. Full side extents tested as circumscribed cylinder."""
from pathlib import Path
import numpy as np,math,itertools,csv,json
out=Path(__file__).resolve().parents[1]/'evidence'
def camera(R,H,t,e=30):
 c,s=np.cos(np.deg2rad(t)),np.sin(np.deg2rad(t))
 return np.array([0.,-R+e*c,H-e*s])
def frustum(R,H,p,e=30,r=60*math.sqrt(2),f=6.):
 # Rays in radial-depth plane. Horizontal extrema at tangent to a top ellipse.
 s=np.sin(np.radians(p));c=np.cos(np.radians(p))
 base=R*c+(H-120)*s-e
 left=r/np.sqrt(base**2-(r*c)**2)
 half=np.maximum.reduce([np.abs(((R+x)*s-h*c)/((R+x)*c+h*s-e)) for x in (-r,r) for h in (H,H-120)])
 return 100*(1-np.maximum(left*f/1.863,half*f/2.484))
def clearance(R,H,p,e=30):
 return 7.5-5*(R-e*np.cos(np.radians(p)))/(H-115-e*np.sin(np.radians(p)))
def run():
 # camera: 330+32 mm yoke height, roof underside 371.
 results=[];n=0
 for d,h in itertools.product(range(194,311,2),range(270,331,2)):
  angle=np.arange(32,60.01,.1);n+=len(angle)
  m=frustum(d,h,angle,47.53);a=clearance(d,h,angle,47.53)
  m0=frustum(d,h,angle,30);b=clearance(d,h,angle)
  m5=frustum(d,h,angle,30,89.853)
  scores=np.minimum.reduce([m/6.,a/.9,m5/4.,m0/10.])
  i=np.argmax(scores)
  results.append([d,h,angle[i],m0[i],m[i],m5[i],b[i],a[i],scores[i]])
 results.sort(key=lambda x:-x[-1])
 with (out/'grid.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(['水平距','参考高','俯角','名义画幅余量%','前移47.53余量%','偏心5余量%','孔口单侧余量','前移47.53孔口余量','折中指数']);w.writerows(np.round(results,5))
 print(n,np.round(results[:7],4))
 for v in [(408,265,21.95),(260,330,42.9),(264,330,42.5),(268,330,42.1),(266,328,42.0)]:
  print(v,[(round(frustum(*v,e),2),round(clearance(*v,e),2)) for e in (0,15,30,47.53)])
def source(R,H,az,aim=60,e=20):
 pitch=math.atan2(H-aim,R);az=math.radians(az)
 d=R-e*math.cos(pitch)
 return np.array([d*math.sin(az),-d*math.cos(az),H-e*math.sin(pitch)])
def fan(R,H,az,aim=60,e=20,rad=84.853):
 s=source(R,H,az,aim,e)
 return 2*max(abs(math.degrees(math.atan2(s[2]-z,math.hypot(*s[:2])+x*rad)-math.atan2(H-aim,R))) for z,x in itertools.product([0,120],[-1,1]))
# Exact entry test through the circular or rectangular mouth of an isolated recess.
# For each point determine both angular positions where it crosses each vertical sheet.
def sample(cam,lamp,H=120,rho=0,kind='circle',n=81,jitter=0):
 z=H-5
 x,y=np.meshgrid(np.linspace(-7.5,7.5,n),np.linspace(-7.5,7.5,n))
 if kind=='circle':mask=(x*x+y*y<=56.25+1e-8)
 else:mask=np.ones(x.shape,bool)
 x=x[mask];y=y[mask];q=np.vstack([x+rho*math.cos(jitter),y+rho*math.sin(jitter)])
 a=np.arctan2(q[1],q[0]);vis=[]
 def gate(o,t):
  c=np.cos(t);s=np.sin(t);u=(o[0]*c+o[1]*s);v=-o[0]*s+o[1]*c
  k=5/(o[2]-z)
  dx=x+(u-q[0])*k;dy=y+(v-q[1])*k
  if kind=='circle':return dx**2+dy**2<=56.25+1e-8
  return np.maximum(abs(dx),abs(dy))<=7.5
 for laser in lamp:
  v=np.zeros(x.shape,bool)
  for pi in [0,math.pi]:
   t=math.atan2(laser[1],laser[0])-a+pi
   v|=gate(cam,t)&gate(laser,t)
  vis.append(v)
 ab=np.any(vis,axis=0)
 j=np.argmin(x*x+y*y)
 return [len(x),int(vis[0][j]),int(vis[1][j]),int(ab[j]),*(float(u.mean()*100) for u in [*vis,ab])]
if __name__=='__main__':run()
