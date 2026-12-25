from layout import *
from generate import colors
import trimesh as tm,collections
qty=collections.Counter(t['k'] for t in items)
q={'parts':{},'instances':[],'lights':layout,'c':C}
for k,v in spec.items():
 q['parts'][k]=dict(color=colors[v['mat']],name=v['title'],qty=qty[k],material=v['mat'])
q['parts']['X02_Gauge']=dict(color='abc0cd',name='120 高孔槽测试件',qty=1,material='附件')
q['instances'].append(dict(key='X02_Gauge',group='gauge',T=tm.transformations.translation_matrix([-40,-40,0]).tolist()))
for a in items:
 X,Y,Z=[tm.transformations.rotation_matrix(radians(a[k]),axis) for k,axis in zip(('rx','ry','rz'),np.eye(3))]
 m=Z@Y@X;m[:3,3]=a['pos']
 q['instances'].append(dict(key=a['k'],group=a['g'],T=m.tolist()))
Path('evidence/model.json').write_text(json.dumps(q,ensure_ascii=False,indent=1),encoding='utf8')
print(len(spec),len(items),qty)
