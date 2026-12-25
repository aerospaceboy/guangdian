from roll import *
# Ray within the laser light plane. "delta" is offset from central ray in that plane.
def required(lamp,roll,radius=84.853,heights=(0,120)):
 R,Z,az,p=lamp
 c=cos(rad(p));s=sin(rad(p))
 z=Z-20*s;r=R-20*c
 n=np.array([s*sin(rad(roll)),cos(rad(roll)),-c*sin(rad(roll))])
 u=np.array([-c,0,-s]);S=np.array([r,0,z])
 # Extrema for circular cylinder, including tangencies, sampled every .1 mm in height.
 mx=0
 for h in np.linspace(*heights,1201):
  d=((S@n)-h*n[2])/np.linalg.norm(n[:2])
  if abs(d)>radius:continue
  foot=(n[:2]/np.linalg.norm(n[:2]))*d
  tangent=np.array([-n[1],n[0]])/np.linalg.norm(n[:2])*sqrt(radius**2-d*d)
  for sign in (-1,1):
   v=np.r_[foot+tangent*sign,h]-S
   mx=max(mx,degrees(np.arccos(np.clip(v@u/np.linalg.norm(v),-1,1))))
 return round(mx*2,3)
def go():
 plan=json.loads((out/'roll_plan.json').read_text())
 rows=[['design','pass','laser','X','Y','Z','yaw','pitch','roll','full_fan_deg']]
 for key in ['old','rails','mixed2','near']:
  for j,rolls in enumerate([[0,0],*plan.get(key,[])]):
   for k,l in enumerate(options[key]):
    rows.append([key,j+1,'AB'[k],*vector(l),rolls[k],required(l,rolls[k])])
 write_csv('poses.csv',rows)
if __name__=='__main__':go()
