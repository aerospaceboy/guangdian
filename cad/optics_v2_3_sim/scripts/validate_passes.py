from roll import *
plan=json.loads((out/'roll_plan.json').read_text())
def go():
 rows=[['design','shape','height','rho','direction','fixed_pct','two_pct','three_pct','four_pct','fixed_missing','two_missing','three_missing','four_missing']]
 for k in plan:
  LL=options[k]
  for sh in range(2):
   data=[c for c in cases() if c[0]==sh]
   summary=[]
   for i in range(0,len(data),28):
    batch=data[i:i+28]
    g=Points(batch,121);m=Residual(g,g.scan(LL));lost=np.ones_like(m.x,dtype=bool)
    values=[m.stat(lost)]
    for a,b in plan[k]:
     lost&=~(roll_mask(m,LL[0],a)|roll_mask(m,LL[1],b))
     values.append(m.stat(lost))
    for c,v in zip(batch,np.array(values).T):
     rows.append([k,*c,*np.round(v,6),*np.rint((100-v)/100*len(g.x)).astype(int)])
     summary.append(v)
   print(k,sh,np.min(summary,0),flush=True)
 write_csv('passes.csv',rows)
if __name__=='__main__':go()
