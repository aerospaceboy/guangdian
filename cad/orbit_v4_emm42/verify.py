"""Reopen BREP exchange files and generate full build layouts from the output meshes."""
import os,sys,csv,zipfile,json
import numpy as np,trimesh as tm
import xml.etree.ElementTree as ET
from pathlib import Path
from OCP.STEPControl import STEPControl_Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
os.chdir(sys.argv[1] if len(sys.argv)>1 else 'review')
report={}
for path in sorted([*Path('.').glob('*.step'),*Path('parts').glob('*.step')]):
 reader=STEPControl_Reader();assert reader.ReadFile(str(path))==IFSelect_RetDone
 reader.TransferRoots();s=reader.OneShape()
 ex=TopExp_Explorer(s,TopAbs_SOLID);n=0
 while ex.More():n+=1;ex.Next()
 bb=Bnd_Box();BRepBndLib.AddOptimal_s(s,bb,False,False)
 b=np.array([[p.X(),p.Y(),p.Z()] for p in [bb.CornerMin(),bb.CornerMax()]])
 ok=BRepCheck_Analyzer(s).IsValid()
 report[str(path)]=dict(solids=n,size=(b[1]-b[0]).round(3).tolist(),valid=ok)
 if n>1 or not ok:print(path,report[str(path)],flush=True)
assert report['Orbit_V4.step']['solids']==40
assert all(q['valid'] for q in report.values())
Path('readback.json').write_text(json.dumps(report,indent=2))
root=Path('print')
from collections import Counter
from shapely.geometry import Point,box as rect
layout=[];overall=Counter()
meta=json.loads(Path('model.json').read_text(encoding='utf8'))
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
  layout.append([name,n,p.stem,meta['parts'].get(p.stem,{'name':'试片'})['name'],x,y,*m.extents.round(2)])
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

plate('01_DriveQuad',[('A01',128,128)])
for i in [2,3,4]:plate(f'{i:02d}_Base',[('A02',128,128)])

feet=[('A03',90,68),('A03',90,185)]
plate('05_Bridges_Drive',feet+[('C04',210,58),('C05',210,133),('C06',210,207)])
plate('06_Bridges',feet)
plate('07_Platen',[('A08',128,128)])
decks=['B01','B02_Deck1','B02_Deck2','B01','B02_Deck4','B02_Deck5']
for j in range(3):plate(f'{j+8:02d}_Rotor',[(decks[2*j],67,128),(decks[2*j+1],189,128)])
plate('11_Beam',[('D03',128,128)])
plate('12_Posts',[('D01_LowerL',43,81),('D01_LowerR',99,81),('D02',155,81),('D02',211,81),('B03',128,177)])
plate('13_Mounts',[('E04',48,66),('E08_L',128,66),('E08_R',208,66),('E05',52,165),('E05',128,165),('E09',204,165)])
plate('14_Calibration',[('F02',128,71),('F01',128,186)])
plate('15_OptionalMockups',[('E01',62,88),('E02',130,88),('E03',197,88),('E06',60,166),('E06',107,166),('E07',154,166),('E07',201,166)])
assert overall==Counter(i['key'] for i in meta['instances'] if meta['parts'][i['key']]['kind']!='实物占位'),overall
with open('plates.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['盘号','序号','图号','名称','中心X','中心Y','长','宽','高']);w.writerows(layout)
print('OK',len(layout),len(overall))

plate('00_MotorDryFit',[('Interface',72,84),('C05',172,84),('C04',72,171),('C06',172,171)])
