from core import *
options={'old':v22,'rails':[(165,318,-60,57),(120,318,40,64)],'mixed':[(108,318,-52,64),(120,318,40,64)],'near':[(84,318,-45,65),(84,318,55,65)],'sides':[(126,318,-44,62),(86,318,58,65)],'mixed2':[(100,318,-50,64),(120,318,40,64)]}
# High-density validation against identical baseline cases, with and without a second pass
def run():
 rows=[['design','type','height','radius','azimuth','points','center','A_pct','B_pct','union_pct','plus_pass_pct','laser_only_upper_pct']]
 for sh in range(2):
  cases0=[c for c in cases() if c[0]==sh]
  for z in range(0,len(cases0),35):
   batch=cases0[z:z+35];g=Points(batch,121)
   for design,L in options.items():
    a,b=[g.one(l) for l in L];total=a|b
    g.cam=(0,0,1e10)
    # Upper bound: remove camera occlusion entirely
    upper=g.scan(L);g.cam=eye(*cam0)
    extra=(total|g.one(L[0],5)|g.one(L[1],-5)) if design in ['mixed','near','sides','mixed2','rails'] else total
    for i,c in enumerate(batch):rows.append([design,*c,len(g.x),int(total[i,g.centre]),*[round(float(q[i].mean()*100),5) for q in [a,b,total,extra,upper]]])
  print('done',sh,flush=True)
 write_csv('coverage_400.csv',rows)
 for key in options:
  for sh in range(2):
   s=[x for x in rows[1:] if x[0]==key and x[1]==sh]
   w=min(s,key=lambda x:x[9])
   print(key,sh,w,round(float(np.mean([x[9] for x in s])),4),'second',min(x[10] for x in s),'upper',min(x[11] for x in s),flush=True)
if __name__=='__main__':run()
