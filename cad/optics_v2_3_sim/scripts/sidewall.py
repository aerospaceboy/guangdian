"""Independent side-wall screen: self-occlusion of a centred convex outside.
normal-to-ray elevation from the tangent is also reported as an incidence diagnostic.
The 5 degree diagnostic is a sensitivity example, not a rule or a measured threshold."""
from coverage import *
def wall(L,kind='square',minangle=0,h=0):
 # At a radial x position, an outward normal at angle delta to the radius has
 # positive dot product with each viewing ray iff the face is visible.
 if kind=='square':
  y=np.linspace(-60,60,1201,endpoint=False)+60/1201
  X=np.c_[y*0+60,y];normal=np.tile([1.,0.],(len(y),1))
 else:X=np.array([[60,0]]);normal=np.array([[1.,0.]])
 a=np.arctan2(X[:,1],X[:,0]);best=np.full(len(X),-90.)
 for l in L:
  e,az=source(l)
  for phi in (0,np.pi):
   t=az-a+phi
   def angle(o):
    x=o[0]*np.cos(t)+o[1]*np.sin(t)-X[:,0];y=-o[0]*np.sin(t)+o[1]*np.cos(t)-X[:,1]
    return np.degrees(np.arcsin(x/np.sqrt(x*x+y*y+(o[2]-h)**2)))
   best=np.maximum(best,np.minimum(angle(e),angle(eye(*cam0))))
 return round(float(np.mean(best>minangle)*100),3),float(min(best))
def go():
 rows=[['design','square_visible_pct','square_above5deg_pct','min_square_angle_deg','circle_visible_pct','min_circle_angle_deg','A_min_fan','B_min_fan','A_emitter_R','B_emitter_R','A_laser_xyz','B_laser_xyz']]
 for k,L in options.items():
  s=wall(L);c=wall(L,'circle')
  row=[k,s[0],wall(L,minangle=5)[0],s[1],*c,*[fan(l) for l in L],*[np.linalg.norm(source(l)[0][:2]) for l in L],*[str(vector(l)) for l in L]]
  print(row)
  rows.append(row)
 write_csv('sides.csv',rows)
if __name__=='__main__':go()
