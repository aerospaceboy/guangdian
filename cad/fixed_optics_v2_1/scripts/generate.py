from layout import *
from opto3d.cad.sw_session import *
from opto3d.cad.part_builder import ParametricPartBuilder as PB
from opto3d.cad.sw_constants import *
from PIL import Image
import traceback,time
from dataclasses import asdict
from opto3d.cad.assembly_builder import _get_sw_typelib_module as module, _unwrap_oleobj as raw
def build(b,op):
 cmd,*a=op
 if cmd=='polycut':
  offset,points=a
  b._begin_sketch_on_z(offset)
  for (x,y),(u,v) in zip(points,points[1:]+points[:1]):b._sm.CreateLine(x/1000,y/1000,0.,u/1000,v/1000,0.)
  return b._extrude_cut(depth_mm=None,through_all=True,cut_downward=True)
 if cmd=='s2':return b.add_straight_slot_cut_on_plane(*a,through_all=False)
 if cmd=='belt':
  U,r,c,width,h=a
  b._begin_sketch_on_z(0)
  m=b._sm
  f=(U-r)/c;g=sqrt(1-f*f)
  for d in [0,width]:
   L=(U+d)/1000;S=(r+d)/1000;C=c/1000
   m.CreateArc(0.,0.,0.,L*f,L*g,0.,L*f,-L*g,0.,1)
   m.CreateLine(L*f,-L*g,0.,C+S*f,-S*g,0.)
   m.CreateArc(C,0.,0.,C+S*f,-S*g,0.,C+S*f,S*g,0.,1)
   m.CreateLine(C+S*f,S*g,0.,L*f,L*g,0.)
  return b._extrude_boss(h,flip_dir=False,merge=True)
 if cmd in ('fblind','fup'):return b.add_circle_cut_on_plane(*a,through_all=False,cut_negative_normal=cmd=='fblind')
 if cmd=='rect':return b.add_rect_cut_on_plane(*a,through_all=True)
 return {'b':b.add_box,'r':b.add_ring,'c':b.add_cylinder,'p':b.add_groove,'h':b.add_through_holes,'s':b.add_straight_slot_cut_on_plane,'f':b.add_circle_cut_on_plane,'poly':b.add_polygon_boss_on_plane,'boss':b.add_box_on_plane,'arc':b.add_arc_slot_cut_on_plane,'bossC':b.add_circle_boss_on_plane}[cmd](*a)
colors={'Driver':'374c5c','Door':'486789','Brass':'ce994a','Al':'99b0c4','Steel':'62798f','BlackAl':'29394a','Motor':'22324b','PLA':'17868c','Bearing':'8097af','Magnet':'f49342','Belt':'374154','PCB':'44806c','Ref':'34445a','Glass':'d1a435','Shade':'47637b','Test':'d4904e','Switch':'cd532d','Laser':'af4e35','Ins':'cc8432','Seal':'1c2e41'}
def paint(doc,color):
 try:
  import win32com.client as win
  arr=[int(color[i:i+2],16)/255 for i in (0,2,4)]+[.35,.82,.25,.25,0.,0.]
  doc.MaterialPropertyValues=win.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_R8,arr)
 except Exception as e:print('color',e)
def stem(k):return 'FX21_'+k
def npart(k):return (R/'native'/(stem(k)+'.SLDPRT')).absolute()
def shot(sw,d,name):
 path=sw.save_viewport_screenshot(d,Path('study')/(name+'.bmp'),1600,1200)
 with Image.open(path) as im:im.save('evidence/'+name+'.png')
def generate(sw,k):
 a=spec[k];path=npart(k)
 ver=R/'evidence'/(k+'.json')
 if ver.exists() and path.exists():
  assert json.loads(ver.read_text(encoding='utf8'))['source']==json.loads(json.dumps(a)),('stale',k)
  return
 if not path.exists():
  doc=sw.new_part()
  try:doc.ActiveView.EnableGraphicsUpdate=False
  except Exception:pass
  try:
   b=PB(sw,doc)
   for op in a['ops']:
    try:build(b,op)
    except Exception:print('failed op',op);raise
   b.rebuild()
   try:doc.ActiveView.EnableGraphicsUpdate=True
   except Exception:pass
   paint(doc,colors[a['mat']])
   sw.save_document(doc,path)
  finally:sw.close_document(doc)
 d=sw.open_part(path)
 try:
  rec=asdict(PB.verify_part_document(d))
  print(k,rec['solid_body_count'],rec['feature_error_count'],np.round(rec['size_xyz_mm'],2),flush=True)
  assert rec['solid_body_count']==1 and rec['volume_mm3']>0 and rec['feature_error_count']==0
  for ext in ['STEP','STL']:
   target=Path(ext.lower())/(stem(k)+'.'+ext)
   if not target.exists():sw.save_document(d,target)
  if k in ['T04_Table','T06_Seat','T14_Tension','P01D_Cage','P02D_Collar','P03D_Yoke','P04_Carriage','P10_Control']:shot(sw,d,stem(k))
  rec['source']=a;ver.write_text(json.dumps(rec,ensure_ascii=False,indent=2),encoding='utf8')
 finally:sw.close_document(d)
if __name__=='__main__':
 Path('evidence/placement.json').write_text(json.dumps(items,indent=1),encoding='utf8')
 with SolidWorksSession() as sw:
  print(sw.get_info(),flush=True)
  active=sw.get_info().active_doc_title
  app=sw.app
  iv=[SW_EXPORT_STL_UNITS,SW_STL_QUALITY];bv=[SW_STL_BINARY_FORMAT,SW_STL_SHOW_INFO_ON_SAVE,SW_STL_DONT_TRANSLATE_POSITIVE]
  old=[app.GetUserPreferenceIntegerValue(v) for v in iv]+[app.GetUserPreferenceToggle(v) for v in bv]
  try:
   app.CommandInProgress=True
   app.SetUserPreferenceToggle(bv[-1],True)
   for k in spec:
    if len(sys.argv)>1 and k not in sys.argv[1:]:continue
    try:generate(sw,k)
    except Exception:traceback.print_exc()
  finally:
   for v,orig in zip(iv,old):app.SetUserPreferenceIntegerValue(v,orig)
   for v,orig in zip(bv,old[2:]):app.SetUserPreferenceToggle(v,orig)
   app.CommandInProgress=False
   if active:sw.activate_document(active)
