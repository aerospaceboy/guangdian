"""Continuous, two-way visibility for a rotating circular bore or square recess.
XY basis +X points from the axis to the camera, +Y is CCW from +X.
All azimuths relative to camera. b is a signed distance, not a turntable angle."""
from pathlib import Path
from math import radians as rad,cos,sin,asin,degrees,atan2,sqrt,hypot
import numpy as np,itertools,csv,json
root=Path(__file__).resolve().parents[1];out=root/'evidence'
v22=((165,245,-60,48.270487923),(120,295,40,62.949402993))
cam0=(276,330,41.3,30)
def eye(R,H,angle,shift):
 return (R-shift*cos(rad(angle)),0.,H-shift*sin(rad(angle)))
def fan(laser,b=0,ex=20,rr=84.853):
 r,z,a,p=laser;t=sqrt(r*r-b*b)-ex*cos(rad(p));z-=ex*sin(rad(p))
 rho=sqrt(rr*rr-b*b)
 return 2*max(abs(degrees(atan2(z-h,t+x))-p) for x in (-rho,rho) for h in (0.,120.))
def source(laser,b=0,ex=20):
 r,z,a,p=laser
 beta=rad(a)-asin(b/r)
 return np.array([r*cos(rad(a))-ex*cos(rad(p))*cos(beta),r*sin(rad(a))-ex*cos(rad(p))*sin(beta),z-ex*sin(rad(p))]),beta
def cases(old=True):
 return [(sh,h,r,phi) for sh in (0,1) for h in ([50,80,100,120] if old else [120]) for r in ([0,2.5,5,7.5,10,12.5,15,20,25,30,40,50,60,70,74] if old else [0,5,7,8,9,10,12,15,20,40,65,74]) for phi in ([0] if not sh or not r else range(0,90,15))]
def grid(n,sh):
 x,y=np.meshgrid(np.linspace(-7.5,7.5,n),np.linspace(-7.5,7.5,n))
 m=x*x+y*y<=56.25+1e-8 if sh==0 else np.ones_like(x,dtype=bool)
 return x[m],y[m],m
class Points:
 def __init__(self,cases,n=51,cam=cam0,depth=5):
  self.cases=cases; self.sh=sh=cases[0][0]
  assert all(c[0]==sh for c in cases)
  x,y,self.grid=grid(n,sh)
  self.x=x;self.y=y;self.centre=len(x)//2
  _,H,r,a=np.array(cases,dtype=float).T[:,:,None]
  self.H=H;self.r=r;self.depth=depth
  self.qx=x+r*np.cos(np.radians(a));self.qy=y+r*np.sin(np.radians(a))
  self.radii=np.hypot(self.qx,self.qy)
  self.a=np.arctan2(self.qy,self.qx)
  self.c=np.cos(self.a);self.s=np.sin(self.a)
  self.cam=eye(*cam)
 def gate(self,o,c,s):
  if o[2]>1e8:return True
  k=self.depth/(o[2]-self.H+self.depth)
  dx=self.x+(o[0]*c+o[1]*s-self.qx)*k
  dy=self.y+(-o[0]*s+o[1]*c-self.qy)*k
  return dx*dx+dy*dy<=56.25+1e-8 if self.sh==0 else np.maximum(abs(dx),abs(dy))<=7.5+1e-8
 def one(self,l,b=0,ex=20):
  e,ang=source(l,b,ex)
  if b==0:
   c=cos(ang)*self.c+sin(ang)*self.s
   s=sin(ang)*self.c-cos(ang)*self.s
   return (self.gate(e,c,s)&self.gate(self.cam,c,s))|(self.gate(e,-c,-s)&self.gate(self.cam,-c,-s))
  ok=self.radii>=abs(b)
  delta=np.arcsin(np.clip(b/np.maximum(self.radii,1e-12),-1.,1.))
  out=np.zeros_like(ok)
  for t in (ang+delta-self.a,ang+np.pi-delta-self.a):
   c=np.cos(t);s=np.sin(t)
   out|=ok&self.gate(e,c,s)&self.gate(self.cam,c,s)
  return out
 def scan(self,L,settings=((0,0),),ex=20):
  vals=[self.one(l,b,ex) for bs in settings for l,b in zip(L,bs)]
  return np.logical_or.reduce(vals)
def pack(arr):
 return np.packbits(arr,axis=1)
def score(mask,N):
 q=np.bitwise_count(mask).sum(1)/N*100
 return q.min(),q.mean(),q.argmin()
def write_csv(name,rows):
 with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerows(rows)
def vector(a):
 r,z,az,tilt=a;return (round(r*sin(rad(az-30)),3),round(-r*cos(rad(az-30)),3),z,az-30,tilt)
