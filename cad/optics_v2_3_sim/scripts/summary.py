from coverage import *
import csv
def read(name):
 with (out/name).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
sides={r['design']:r for r in read('sides.csv')}
data=read('coverage_400.csv');ps=read('passes.csv')
rows=[['design','shape','case_count','min_pct','mean_pct','A_only_min','B_only_min','lamp_only_min_upper','plus_2_min','plus_4_min','side_visible_pct','min_side_angle','min_fan_A','min_fan_B']]
for key in ['old','rails','mixed','mixed2','near']:
 z=sides[key]
 for kind in ['0','1']:
  d=[r for r in data if r['design']==key and r['type']==kind]
  assert len(d)==(60 if kind=='0' else 340)
  assert all(int(r['center'])==1 for r in d)
  assert all(float(r['laser_only_upper_pct'])+1e-6>=float(r['union_pct']) for r in d)
  b=[r for r in ps if r['design']==key and r['shape']==kind]
  if b:
   assert len(d)==len(b)
   assert all(abs(float(x['fixed_pct'])-float(y['union_pct']))<1e-4 and float(x['fixed_pct'])<=float(x['two_pct'])<=float(x['four_pct']) for x,y in zip(b,d))
  m=lambda v:min(float(x[v]) for x in d)
  rows.append([key,['circle','slot'][int(kind)],len(d),m('union_pct'),round(float(np.mean([float(r['union_pct']) for r in d])),4),m('A_pct'),m('B_pct'),m('laser_only_upper_pct'),*([min(float(x[t]) for x in b) for t in ['two_pct','four_pct']] if b else ['','']),z['square_visible_pct'],z['min_square_angle_deg'],z['A_min_fan'],z['B_min_fan']])
for k in ['mixed','mixed2','rails','near']:
 a=json.loads((out/f'clearance_final_{k}.json').read_text())
 assert not a['mesh_overlaps'] and not any(m['hits'] for m in a['rays'].values())
write_csv('results.csv',rows)
src=root.parent/'fixed_optics_v2_2'
if src.exists():
 old=list(csv.reader((src/'evidence/visibility.csv').open(encoding='utf-8-sig')))[1:]
 old=[x for x in old if x[0]=='V2.2']
 ds=[x for x in data if x['design']=='old']
 assert len(old)==len(ds)==400
 err=max(abs(float(x[-1])-float(y['union_pct'])) for x,y in zip(old,ds))
 print('V2.2 versus previous 400, max difference in percentage points',err)
 assert err<.00001
print('Checks passed')
