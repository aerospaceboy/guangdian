"""Read external table encoder / autocollimator observations. No simulated angle substitutes."""
import sys,csv,statistics,math,json,itertools
from pathlib import Path
from collections import defaultdict
def angle(x):return (x+180)%360-180
def create(path):
 with open(path,'x',newline='',encoding='utf-8-sig') as f:
  w=csv.writer(f);w.writerow(['step_deg','run','dir','index','command_deg','pulses_delta','actual_deg','instrument','load_g','settle_ms','axial_mm','radial_mm'])
  for step,run,d in itertools.product([.25,.5,1],range(1,4),[1,-1]):
   for i in range(round(360/step)+1):w.writerow([step,run,d,i,d*step*i,int(d*step*40) if i else 0,'','','','','',''])
def evaluate(path):
 by=defaultdict(list);rep=defaultdict(list);missing=0;total=0;seen=set()
 with open(path,encoding='utf-8-sig') as f:
  for row in csv.DictReader(f):
   total+=1
   if not row['actual_deg'].strip():missing+=1;continue
   if not row['instrument'].strip() or not row['load_g'].strip() or not row['settle_ms'].strip():raise ValueError('必须注明独立测量仪器、载荷、停稳时间')
   s=float(row['step_deg']);dr=int(row['dir']);i=int(row['index']);n=int(row['run'])
   cfg=(row['instrument'],float(row['load_g']),float(row['settle_ms']))
   if (s,dr,i,n,cfg) in seen:raise ValueError('重复记录')
   seen.add((s,dr,i,n,cfg));q=float(row['actual_deg']);cmd=float(row['command_deg'])
   if not math.isfinite(q) or abs(s*dr*i-cmd)>1e-7 or dr not in [-1,1]:raise ValueError('角度或序号错误')
   e=angle(q-cmd)
   by[s,dr,n,cfg].append((i,e,row['axial_mm'],row['radial_mm']))
   if i*s<360:rep[s,dr,round(cmd%360,6),cfg].append(e)
 if not by:return dict(status='尚无实测数据',empty=missing)
 out=[]
 for (s,d,n,cfg),data in by.items():
  data.sort();err=[t[1] for t in data]
  steps=[abs(angle(b[1]-a[1])) for a,b in zip(data,data[1:]) if a[0]+1==b[0]]
  def tir(j):
   vals=[float(r[j]) for r in data if r[j]!='']
   return max(vals)-min(vals) if len(vals)>1 else None
  out.append(dict(step=s,direction=d,run=n,setup=cfg,samples=len(data),peak_deg=max(map(abs,err)),rms_deg=math.sqrt(statistics.mean(v*v for v in err)),worst_step_error_deg=max(steps,default=None),closure_error_deg=angle(err[-1]-err[0]) if data[0][0]==0 and data[-1][0]*s==360 else None,axial_TIR_mm=tir(2),radial_TIR_mm=tir(3)))
 spread=[max(x)-min(x) for x in rep.values() if len(x)>=3]
 rev=[abs(angle(statistics.mean(v)-statistics.mean(rep[s,-1,q,c]))) for (s,d,q,c),v in rep.items() if d==1 and (s,-1,q,c) in rep]
 return dict(measured=total-missing,missing=missing,series=out,max_three_run_range_deg=max(spread,default=None),max_reversal_deg=max(rev,default=None))
if __name__=='__main__':
 if sys.argv[1]=='--create':create(sys.argv[2])
 else:print(json.dumps(evaluate(sys.argv[1]),ensure_ascii=False,indent=2))
