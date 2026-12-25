from layout import *
from generate import colors
import trimesh as tm,collections
qty=collections.Counter(t['k'] for t in items)
q={'parts':{},'instances':[],'lights':layout,'c':C}
for k,v in spec.items():
 q['parts'][k]=dict(color=colors[v['mat']],name=v['title'],qty=qty[k],material=v['mat'])
for a in items:
 X,Y,Z=[tm.transformations.rotation_matrix(radians(a[k]),axis) for k,axis in zip(('rx','ry','rz'),np.eye(3))]
 m=Z@Y@X;m[:3,3]=a['pos']
 q['instances'].append(dict(key=a['k'],group=a['g'],T=m.tolist()))
Path('evidence/model.json').write_text(json.dumps(q,ensure_ascii=False,indent=1),encoding='utf8')
print(len(spec),len(items),qty)
