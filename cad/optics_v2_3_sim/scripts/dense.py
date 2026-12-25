from coverage import *
from concurrent.futures import ThreadPoolExecutor
def sweep(design):
 L=options[design];rows=[]
 for sh in range(2):
  group=[(sh,120,float(r),a) for r in [0]+list(np.arange(.5,74.01,.5)) for a in (range(0,90,5) if sh and r else [0])]
  for i in range(0,len(group),35):
   batch=group[i:i+35];g=Points(batch,61)
   res=g.scan(L).mean(1)*100
   rows.extend([[design,*c,float(v)] for c,v in zip(batch,res)])
 return rows
if __name__=='__main__':
 res=[['design','slot','z','radius','azimuth','coverage_pct']]
 with ThreadPoolExecutor(3) as pool:
  for rows in pool.map(sweep,['old','rails','mixed','near','sides','mixed2']):
   res+=rows
   for sh in range(2):
    cand=sorted([r for r in rows if r[1]==sh],key=lambda r:r[-1])
    n=241
    g=Points([r[1:5] for r in cand[:24]],n)
    fine=g.scan(options[rows[0][0]]).mean(1)*100
    print(cand[0], 'rechecked',min(fine),g.cases[fine.argmin()], flush=True)
 write_csv('dense.csv',res)
