from layout import *
import csv,math,trimesh as tm,itertools
from output_test import evaluate
def get(k):return json.loads(Path('evidence/'+k+'.json').read_text(encoding='utf8'))
def transform(a):
 x,y,z=[tm.transformations.rotation_matrix(math.radians(a[k]),axis) for k,axis in zip(['rx','ry','rz'],np.eye(3))]
 m=z@y@x
 return np.r_[m[:3,:3].T.flatten(),np.array(a['pos'])*.001]
for k in spec:
 d=get(k)
 assert d['solid_body_count']==1 and d['feature_error_count']==0 and d['volume_mm3']>0
 assert d['source']==json.loads(json.dumps(spec[k])),k
 assert (Path('native')/('FX2_'+k+'.SLDPRT')).exists()
result={'parts':len(spec)}
for name in ['check_R','full','internal','FOV']:
 d=get(name+'_reopen')
 assert d['errors']==[] and get(name)['interference']==[]
 frames=[r for r in d['frames'] if r['key']!='ROTOR_R']
 wished=[i for i in items if (name in ('check_R','FOV') or i['g']!='envelope') and (name!='internal' or i['g']!='cover')]
 if name=='FOV':
  from fov import alternative
  wished=alternative(wished)
 assert len(wished)==len(frames)
 maximum=0
 for ins in wished:
  best=min((r for r in frames if r['key']==ins['k']),key=lambda a:np.max(abs(np.asarray(a['matrix'][:12])-transform(ins))))
  maximum=max(maximum,float(np.max(abs(np.asarray(best['matrix'][:12])-transform(ins)))))
  frames.remove(best)
 print(name,len(wished),maximum)
 assert maximum<1e-5
 for rec in d['poses']:
  assert rec['solve'] and abs((rec['disc']-rec['command']+180)%360-180)<.0001 and not rec.get('interference')
  assert np.linalg.norm(np.array(rec['magnet'])-[-75*sin(radians(rec['command'])),75*cos(radians(rec['command'])),-9])<.0002
 result[name]=dict(parts=len(wished),max_frame_difference=maximum,pose_checks=len(d['poses']),interference_checks=sum('interference' in p for p in d['poses']))
assert all(v['valid'] for v in get('step_readback').values())
assert not any(get('pitch_sweep').values())
assert evaluate('output_measurements.csv')['empty']==15138
Path('evidence/final_validation.json').write_text(json.dumps(result,indent=2))
print(result)
