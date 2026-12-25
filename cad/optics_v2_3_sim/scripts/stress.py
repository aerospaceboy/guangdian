from roll import *
from sidewall import wall
from baseline import frustum
from itertools import product
def angular(L):
 c=eye(*cam0)
 for l in L:
  R,Z,az,p=l
  outpt,_=source(l)
  a=abs(sin(rad(az)))*c[0]
  rmax=max(hypot(c[0]-r*cos(rad(az)),r*sin(rad(az))) for r in (-84.853,84.853))
  print('position',vector(l),'minimum ray/plane',round(degrees(asin(a/hypot(rmax,c[2]))),2))
def go():
 data=[['scheme','test','camera_R','camera_z','pitch','entrance','laser_forward','corner_margin_pct','circle_min','slot_min','circle_blind_center','slot_blind_center']]
 for name in ['old','rails','mixed2','near']:
  L=options[name];angular(L)
  for test,cam,ex in [('nominal',cam0,20),('closer',(268,330,42,30),20),('further',(280,330,40.7,30),20),('shift15',(276,330,41.3,15),20),('shift47',(276,330,41.3,47.53),20),('outlet15',cam0,15),('outlet25',cam0,25)]:
   g1=Points([c for c in cases(False) if c[0]==0],81,cam)
   g2=Points([c for c in cases(False) if c[0]==1],61,cam)
   a,b=g1.scan(L,ex=ex),g2.scan(L,ex=ex)
   data.append([name,test,*cam,ex,*np.round([frustum(*cam),a.mean(1).min()*100,b.mean(1).min()*100],5),sum(~a[:,g1.centre]),sum(~b[:,g2.centre])])
 write_csv('sensitivity.csv',data)
if __name__=='__main__':go()
