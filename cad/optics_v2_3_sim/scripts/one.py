from roll import *
rr=[['design','axis','roll','worst_circle','worst_slot']]
for name in ['rails','mixed2','near','mixed']:
 l=options[name]
 tests=[Points([c for c in cases(False) if c[0]==j],41) for j in [0,1]]
 p=[[g.one(x) for x in l] for g in tests]
 for i in (0,1):
  for r in np.arange(-20,20.1,1):
   s=[min((q[1-i]|roll_mask(g,l[i],r)).mean(1))*100 for g,q in zip(tests,p)]
   rr.append([name,i,r,*s])
 print(name,max([row for row in rr if row[0]==name],key=lambda a:a[-1]),flush=True)
write_csv('single_roll.csv',rr)