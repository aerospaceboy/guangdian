"""Evaluate the measured intrinsics from the stage-2 YAML without changing project files.
Input images must be in native 1440x1080 orientation. R, Z refer to the body centre.
Roll -90 represents the installed portrait orientation. The nominal pinhole position
remains an estimate until the optical extrinsics have been measured.
"""
from pathlib import Path
import numpy as np,math,json,argparse
def check(R,H,pitch,offset,rad,K,D,w=1440,h=1080,portrait=True):
 theta=np.arange(3600)*math.pi/1800
 x=rad*np.sin(theta);y=R-rad*np.cos(theta)
 c=math.cos(math.radians(pitch));s=math.sin(math.radians(pitch))
 samples=[]
 for z in np.arange(0,121,5):
  depth=y*c+(H-z)*s-offset
  if np.any(depth<=0):raise ValueError('Target crosses the projection plane')
  a=x/depth;b=(y*s-(H-z)*c)/depth
  u,v=(b,a) if portrait else (a,-b)
  rr=u*u+v*v
  k1,k2,p1,p2,k3,k4,k5,k6=np.pad(D,(0,8-len(D)))
  den=1+k4*rr+k5*rr**2+k6*rr**3
  if min(den)<=0:raise ValueError('Rational model invalid outside calibrated field')
  k=(1+k1*rr+k2*rr**2+k3*rr**3)/den
  uu=u*k+2*p1*u*v+p2*(rr+2*u*u)
  vv=v*k+2*p2*u*v+p1*(rr+2*v*v)
  samples.append(np.c_[K[0,0]*uu+K[0,1]*vv+K[0,2],K[1,1]*vv+K[1,2]])
 q=np.concatenate(samples)
 gap=[q[:,0].min(),w-1-q[:,0].max(),q[:,1].min(),h-1-q[:,1].max()]
 return dict(gap_px_left_right_top_bottom=list(map(float,gap)),fits=bool(min(gap)>=0),minimum_px=float(min(gap)),samples=len(q))
def run():
 ap=argparse.ArgumentParser();ap.add_argument('--yaml',type=Path);ap.add_argument('--offset',type=float,default=30);ap.add_argument('--radius',type=float,default=60*math.sqrt(2))
 a=ap.parse_args()
 if a.yaml:
  import yaml
  d=yaml.safe_load(a.yaml.read_text(encoding='utf8'))
  if [d['image_width'],d['image_height']]!=[1440,1080]:raise ValueError('Expected native 1440x1080 calibration')
  K=np.asarray(d['camera_matrix'],float).reshape(3,3);D=np.asarray(d['dist_coeffs'],float).ravel()
  if len(D) not in (5,8):raise ValueError('Expected 5 or 8 distortion coefficients')
 else:
  K=np.array([[6/.00345,0,719.5],[0,6/.00345,539.5],[0,0,1]]);D=np.zeros(5)
 out={'source':str(a.yaml or 'ideal 6 mm, no measured calibration'),'offset':a.offset,'radius':a.radius}
 for name,R,H,p,roll in [('V2',150,270,54.4623,False),('V2_Wide',153,284,48.9,False),('V21',408,265,21.95,True),('V22',276,330,41.3,True),('V22_Landscape',276,330,41.3,False)]:
  out[name]=check(R,H,p,a.offset,a.radius,K,D,portrait=roll)
 print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=='__main__':run()
