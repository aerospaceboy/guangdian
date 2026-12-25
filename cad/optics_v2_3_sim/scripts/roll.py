"""A second stop with the existing laser rotated around its OWN barrel.
The light fan rotates about d = -cos(p)e - sin(p)z. An ideal line laser with
plane normal equal to the azimuthal unit vector is at 0 degrees."""
from coverage import *
from multi import Residual
def roll_mask(g,l,roll):
 if roll==0:return g.one(l)
 R,Z,az,p=l
 e,alpha=source(l)
 k=sin(rad(p))*sin(rad(roll));u=cos(rad(roll))
 beta=alpha-atan2(k,u)
 b=(R*k-(Z-g.H+g.depth)*cos(rad(p))*sin(rad(roll)))/hypot(k,u)
 ok=g.radii>=abs(b)
 delta=np.arcsin(np.clip(b/np.maximum(g.radii,1e-12),-1,1))
 res=np.zeros_like(ok)
 for t in [beta+delta-g.a,beta+np.pi-delta-g.a]:
  c=np.cos(t);s=np.sin(t)
  res|=ok&g.gate(e,c,s)&g.gate(g.cam,c,s)
 return res
def search(L):
 rolls=np.arange(-40,40.01,1.)
 tests=[]
 for sh in [0,1]:
  gs=Points([c for c in cases(False) if c[0]==sh],71)
  m=Residual(gs,gs.scan(L)); tests.append((m,[[roll_mask(m,l,v) for v in rolls] for l in L]))
 scores=[]
 for i,j in itertools.product(range(len(rolls)),repeat=2):
  v=[m.stat(~(z[0][i]|z[1][j])) for m,z in tests]
  scores.append([float(v[1].min()+v[0].min()*.35+.05*v[1].mean()),float(rolls[i]),float(rolls[j]),float(v[0].min()),float(v[1].min())])
 return sorted(scores,reverse=True)
def go():
 rows=[['design','score','roll_A_deg','roll_B_deg','circle_min','slot_min']]
 for k in ['rails','mixed','near','mixed2','old']:
  r=search(options[k]);print(k,r[:2],flush=True)
  rows.extend([[k,*line] for line in r])
 write_csv('roll_grid.csv',rows)
if __name__=='__main__':go()
