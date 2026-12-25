from core import *
from concurrent.futures import ThreadPoolExecutor
def sweep(cam=cam0):
 g=Points([c for c in cases(False) if c[0]==1],41,cam)
 centered=[(r,318,ang,65) for r in [82,86,98,118] for ang in range(-30,-66,-5)]
 shifted=[((r,318,ang,65),b) for r in [82,86,98,118] for ang in range(30,66,5) for b in [-12,-10,-8,-6,-4,-2,-1,0,1,2,4,6,8,10,12]]
 def f(z):return pack(g.one(*z))
 with ThreadPoolExecutor(4) as pool:
  masks=np.stack(list(pool.map(f,shifted)))
 scores=[]
 for l in centered:
  a=np.bitwise_count(masks|pack(g.one(l))).sum(2)/len(g.x)*100
  for (u,b),v in zip(shifted,a):scores.append([*l,*u,b,float(v.min()),float(v.mean())])
 scores.sort(key=lambda s:s[-2:],reverse=True)
 print('one center, one offset best',scores[:3],next(x for x in scores if x[-3]!=0))
 write_csv('offset.csv',[['A_R','A_Z','A_dYaw','A_pitch','B_R','B_Z','B_dYaw','B_pitch','B_offset','slot_min','slot_mean']]+scores)
if __name__=='__main__':sweep()
