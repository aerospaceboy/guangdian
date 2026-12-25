from core import *
from concurrent.futures import ThreadPoolExecutor
# Coarse grid uses the same 21.95/41.3 convention as V2.2. Radial positions refer to the pivot.
def test(cam,adjust=False):
 sets=[Points([c for c in cases(False) if c[0]==j],31,cam) for j in range(2)]
 if adjust:L1=[(r,z,-60,t) for r,z,t in itertools.product([159,162,165,168,171],[270,290,310,318],[51,56,60])];L2=[(r,z,40,t) for r,z,t in itertools.product([114,117,120,123,126],[280,300,310,318],[58,62,65])]
 else:
  L1=[(r,z,-az,65) for r,z,az in itertools.product(range(80,117,4),[297,309,318],range(30,66,5))]
  L2=[(r,z,-az,t) for r,z,az,t in L1]
 L1=[l for l in L1 if fan(l)<65];L2=[l for l in L2 if fan(l)<65]
 def prepare(l):
  return [pack(m.one(l)) for m in sets]
 with ThreadPoolExecutor(4) as pool: bits=list(pool.map(prepare,L1+L2))
 right=[np.stack([e[j] for e in bits[len(L1):]]) for j in range(2)]
 tab=[]
 for index,l in enumerate(L1):
  per=[]
  for j,g in enumerate(sets):
   scores=np.bitwise_count(right[j]|bits[index][j]).sum(2)/len(g.x)*100
   per.extend((scores.min(axis=1),scores.mean(axis=1)))
  for k,b in enumerate(L2):
   if abs(sin(rad(l[2]-b[2])))<.8:continue
   q=[s[k] for s in per]
   tab.append([*l,*b,*q,min(q[0],q[2])+.15*q[0]+.04*q[1]+.04*q[3]])
 tab.sort(key=lambda z:-z[-1])
 print(cam,len(tab), 'adjust' if adjust else 'free',np.round(tab[:4],2),flush=True)
 write_csv(('adjust_' if adjust else 'grid_')+str(cam[0])+'.csv',[['A_R','A_Z','A_dYaw','A_pitch','B_R','B_Z','B_dYaw','B_pitch','circle_min','circle_mean','slot_min','slot_mean','objective']]+tab)
if __name__=='__main__':
 test(cam0,True)
 test(cam0)
 test((268,330,42.,30))
