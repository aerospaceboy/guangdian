from layout import *
from collections import Counter
import trimesh as tm, csv
import zipfile, xml.etree.ElementTree as ET
from shapely.geometry import box as rect
root=Path('PLA_prototype');root.mkdir(exist_ok=True)
overall=Counter();rows=[];meta={'parts':{}}
for k,v in spec.items():
 if v['mat']!='PLA':continue
 mesh=tm.load('stl/FX22_'+k+'.STL')
 axis={'P02D_Collar':[1,0,0]}.get(k)
 if axis:mesh.apply_transform(tm.transformations.rotation_matrix(pi/2,axis))
 # The camera shoe lies on its X+ face.
 if k=='P01R_Camera':mesh.apply_transform(tm.transformations.rotation_matrix(pi,[1,0,0]))
 mesh.apply_translation(-mesh.bounds[0])
 assert mesh.is_volume
 mesh.export(root/(k+'.stl'));print(k,mesh.extents)
 meta['parts'][k]=dict(name=v['title'])
def plate(name,positions):
 obj=[];build=[];bounds=[];source={}
 for n,(key,x,y) in enumerate(positions,1):
  p=Path('fit/Interface.stl') if key=='Interface' else next(root.glob(key+'*.stl'));m=tm.load(p);assert m.is_volume
  v=m.vertices-m.bounds[0];v[:,:2]-=m.extents[:2]/2
  w,h=m.extents[:2];box=np.array([[x-w/2,y-h/2],[x+w/2,y+h/2]])
  assert box.min()>4 and box.max()<252
  assert min(box[0])>=7.5 and max(box[1])<=248.5
  shape=rect(*box.flatten())
  if key in ('A05','A06','A07','A08'):
   shape=Point(x,y).buffer(max(w,h)/2+.1,quad_segs=96)
   if key!='A08':shape=shape.difference(Point(x,y).buffer(53 if key=='A07' else 97,quad_segs=96))
  for b in bounds:assert b.distance(shape)>5,(name,key,b.bounds,shape.bounds,b.distance(shape))
  bounds.append(shape)
  overall[p.stem]+=1
  rows.append([name,n,p.stem,meta['parts'].get(p.stem,{'name':'试片'})['name'],x,y,*m.extents.round(2)])
  if key not in source:
   source[key]=n
   vs=''.join(f'<vertex x="{a:.5f}" y="{b:.5f}" z="{c:.5f}"/>' for a,b,c in v)
   fs=''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a,b,c in m.faces)
   obj.append(f'<object id="{n}" type="model" name="{p.stem}"><mesh><vertices>{vs}</vertices><triangles>{fs}</triangles></mesh></object>')
  build.append(f'<item objectid="{source[key]}" transform="1 0 0 0 1 0 0 0 1 {x} {y} 0"/>')
 data='<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'+''.join(obj)+'</resources><build>'+''.join(build)+'</build></model>'
 fn=(Path('fit') if name.startswith('00') else root)/(name+'.3mf')
 with zipfile.ZipFile(fn,'w',zipfile.ZIP_DEFLATED) as f:
  f.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
  f.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
  f.writestr('3D/3dmodel.model',data)
 with zipfile.ZipFile(fn) as f:
  xml=ET.fromstring(f.read('3D/3dmodel.model'))
  assert len(xml.findall('.//{*}item'))==len(positions)
  for o in xml.findall('.//{*}object'):
   vv=[[float(u.get(k)) for k in 'xyz'] for u in o.findall('.//{*}vertex')]
   ff=[[int(u.get(k)) for k in ['v1','v2','v3']] for u in o.findall('.//{*}triangle')]
   assert tm.Trimesh(vv,ff,process=False).is_volume,o.get('name')
 print(name,len(positions))


plate('01_optics',[('P03',46,57),('P03',128,57),('P03',210,57),('P01',46,143),('P02D_C',128,143),('P02D_C',210,143),('P02D_J',128,210),('P02D_J',210,210)])
plate('02_guard',[('A04',128,128)])
plate('03_wiring',[('P10',86,70),('E05',198,70),('G09',205,156),('T10',155,150)]+[('P11',x,148) for x in [30,64,98]]+[('P12',x,198) for x in [30,64,98,132]])
assert overall==Counter(i['k'] for i in items if spec[i['k']]['mat']=='PLA')
with open(root/'layout.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['盘','序号','图号','名称','中心X','中心Y','长','宽','高']);w.writerows(rows)

g=tm.load('stl/FX22_X02_Gauge.STL')
assert g.is_volume
g.apply_translation(-g.bounds[0]);g.export(root/'X02_Gauge.stl');meta['parts']['X02_Gauge']={'name':'光路用试块，机外附件'}
plate('04_TestOnly',[('X02',128,128)])