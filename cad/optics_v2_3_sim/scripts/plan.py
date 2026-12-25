from roll import *
def find(k):
 L=options[k]
 tests=[];rolls=np.arange(-50,50.1,1)
 for sh in [0,1]:
  g=Points([c for c in cases() if c[0]==sh and c[1] in [80,100,120]],61)
  m=Residual(g,g.scan(L));tests.append((m,[[roll_mask(m,l,v) for v in rolls] for l in L],np.ones_like(m.x,dtype=bool)))
 plan=[]
 for _ in range(3):
  optimum=(-1,0,0)
  for i,j in itertools.product(range(len(rolls)),repeat=2):
   scores=[m.stat(lost&~(z[0][i]|z[1][j])) for m,z,lost in tests]
   obj=scores[1].min()+.22*scores[0].min()+.05*scores[1].mean()-.0001*(abs(rolls[i])+abs(rolls[j]))
   optimum=max(optimum,(obj,i,j))
  _,i,j=optimum
  for m,z,lost in tests:lost&=~(z[0][i]|z[1][j])
  plan.append([int(rolls[i]),int(rolls[j])])
  print(k,plan,[round(float(m.stat(lost).min()),3) for m,z,lost in tests],flush=True)
 return plan
if __name__=='__main__':
 p={k:find(k) for k in ['rails','mixed','mixed2','near']}
 (out/'roll_plan.json').write_text(json.dumps(p,indent=2))
