"""Reopen BREP exchange files and generate two print-study layouts from the output meshes."""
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
assert report['Orbit_V2.step']['solids']==128
assert all(q['valid'] for q in report.values())
Path('readback.json').write_text(json.dumps(report,indent=2))
root=Path('print')
def plate(name,positions):
 obj=[];build=[];bounds=[];source={}
 for n,(key,x,y) in enumerate(positions,1):
  p=next(root.glob(key+'*.stl'));m=tm.load(p);assert m.is_volume
  v=m.vertices-m.bounds[0];v[:,:2]-=m.extents[:2]/2
  w,h=m.extents[:2];box=np.array([[x-w/2,y-h/2],[x+w/2,y+h/2]])
  assert box.min()>4 and box.max()<252
  for b in bounds:assert (np.minimum(b[1],box[1])-np.maximum(b[0],box[0])).min()<-4
  bounds.append(box)
  if key not in source:
   source[key]=n
   vs=''.join(f'<vertex x="{a:.5f}" y="{b:.5f}" z="{c:.5f}"/>' for a,b,c in v)
   fs=''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a,b,c in m.faces)
   obj.append(f'<object id="{n}" type="model" name="{p.stem}"><mesh><vertices>{vs}</vertices><triangles>{fs}</triangles></mesh></object>')
  build.append(f'<item objectid="{source[key]}" transform="1 0 0 0 1 0 0 0 1 {x} {y} 0"/>')
 data='<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'+''.join(obj)+'</resources><build>'+''.join(build)+'</build></model>'
 fn=root/(name+'.3mf')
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
   assert tm.Trimesh(vv,ff,process=False).is_volume
 print(name,len(positions))
arc=[('B04',x,84) for x in (53,103,153,203)]
plate('P1_Gear_Heads',arc+[('E08_L',55,203),('E04',128,203),('E08_R',201,203)])
plate('P2_Gear_Fixture',arc+[('F01',83,204),('E05',176,203),('E05',222,203)])
