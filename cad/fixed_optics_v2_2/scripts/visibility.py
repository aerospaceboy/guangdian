from search import *
def xyz(R,H,az):return [R*math.sin(math.radians(az)),-R*math.cos(math.radians(az)),H]
cam=camera(276,330,41.3);old=camera(408,265,21.95)
A,B=(165,245,-60),(120,295,40)
cand=[]
for a,b in itertools.product([(180,195,-45),(175,210,-50),(150,230,-60),(165,245,-45),(165,245,-60),(170,250,-60),(165,245,-70)],[(124,295,40),(120,295,40),(115,300,35),(116,293,45),(130,270,55)]):
 L=[source(*a),source(*b)]
 tested=[sample(cam,L,120,r,'circle',61) for r in [0,5,10,15,20,30,45,60,75]]
 cand.append([*a,*b,fan(*a),fan(*b),min(t[1] for t in tested),min(t[2] for t in tested),min(t[-1] for t in tested),np.mean([t[-1] for t in tested])])
with (out/'lasers.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['A半径','A高度','A相对方位','B半径','B高度','B相对方位','A扇角下限','B扇角下限','A孔底中心各位置可见','B孔底中心各位置可见','最差孔底%','平均孔底%']);w.writerows(np.round(cand,5))
print('choice',next(c for c in cand if c[:6]==list(A+B)))
rows=[]
for case,eye,L in [('V2.1',old,[source(200,215,-45),source(175,270,45)]),('V2.2',cam,[source(*A),source(*B)])]:
 for kind in ['circle','slot']:
  for H in [50,80,100,120]:
   for rho in [0,2.5,5,7.5,10,12.5,15,20,25,30,40,50,60,70,74]:
    for angle in ([0] if kind=='circle' or not rho else range(0,90,15)):
     rows.append([case,kind,H,rho,angle,*sample(eye,L,H,rho,kind,121,math.radians(angle))])
with (out/'visibility.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['版本','圆孔或方槽','上沿高度','偏心','方槽方位','采样点','A中心','B中心','中心并集','A可见%','B可见%','并集可见%']);w.writerows(rows)
for case,kind in itertools.product(['V2.1','V2.2'],['circle','slot']):
 a=[r for r in rows if r[0]==case and r[1]==kind]
 print(case,kind,'worst',min(a,key=lambda r:r[-1]),'center',next(r for r in a if r[2]==120 and r[3]==0),'centers missed',sum(r[8]==0 for r in a))
selected={'camera':xyz(276,330,-30),'A':xyz(165,245,-90),'B':xyz(120,295,10),'camera_pitch':41.3}
print(selected)
(out/'selected.json').write_text(json.dumps(selected,indent=2))
