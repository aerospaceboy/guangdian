from core import *
from concurrent.futures import ThreadPoolExecutor
class Residual:
 def __init__(self,g,B):
  mask=~B
  indices=np.where(mask)[0]
  self.den=len(g.x)
  self.g=g
  self.M=indices
  self.x=g.x[np.where(mask)[1]]
  self.y=g.y[np.where(mask)[1]]
  self.qx=g.qx[mask]; self.qy=g.qy[mask]; self.a=g.a[mask]
  self.s=np.sin(self.a);self.c=np.cos(self.a);self.radii=np.hypot(self.qx,self.qy)
  self.cam=g.cam;self.depth=g.depth;self.H=g.H[indices,0];self.sh=g.sh
 def stat(self,missing):return (1-np.bincount(self.M[missing],minlength=len(self.g.cases))/self.den)*100
 gate=Points.gate
 one=Points.one
def run(L):
 g=Points([c for c in cases(False) if c[0]==1],61)
 gg=Residual(g,g.scan(L))
 print('residual',len(gg.x))
 pool=[((r,318,az,65),b) for r in [84,104,125,150] for az in range(20,80,5) for b in [-20,-17,-15,-13,-11,-9,-7,-5,-3,-1,1,3,5,7,9,11,13,15,17,20]]
 res=[]
 for right,b in pool:
  left=(*right[:2],-right[2],right[3])
  mask=~(gg.one(left,-b)|gg.one(right,b))
  st=gg.stat(mask)
  res.append((st.min(),st.mean(),right,b))
 print('best',sorted(res,reverse=True)[:3])
 for test in [(84,-1),(84,40),(84,45),(84,50)]:
  print(test,max(x for x in res if x[2][0]==test[0] and (test[1]==-1 or x[2][2]==test[1])))
if __name__=='__main__':run([(84,318,-45,65),(84,318,45,65)])
