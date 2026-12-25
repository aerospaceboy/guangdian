from generate import *
from generate import npart as partpath
def npart(k):return R/'native/FX22_ROTOR_R.SLDASM' if k=='ROTOR' else partpath(k)
from opto3d.cad.assembly_builder import ComponentPlacement,_apply_component_transform
def face(comp,mode,value):
 doc=sw_get(comp,'GetModelDoc2')
 for body in doc.GetBodies2(0,False):
  for f in sw_get(body,'GetFaces'):
   surf=sw_get(f,'GetSurface')
   if mode=='r' and sw_get(surf,'IsCylinder'):
    data=sw_get(surf,'CylinderParams')
    if abs(data[-1]*1000-value)>.001 or math.hypot(*data[:2])>.00001:continue
   elif mode=='z' and sw_get(surf,'IsPlane'):
    b=sw_get(f,'GetBox')
    if max(abs(b[i]*1000-value) for i in [2,5])>.01:continue
   else:continue
   ent=comp.GetCorresponding(f)
   if ent is None:raise ValueError('GetCorresponding failed')
   return module().IEntity(raw(ent))
 raise RuntimeError(('No face',mode,value))
def mate(d,typ,src,dst):
 d.ClearSelection2(True)
 data=sw_get(sw_get(d,'SelectionManager'),'CreateSelectData');data.Mark=1
 for idx,obj in enumerate((src,dst)):
  ok=obj.Select4(bool(idx),data,False) if typ==16 else obj.Select4(bool(idx),data)
  if not ok:raise RuntimeError(('select failed',idx,typ))
 stat=vt_byref_long()
 result=d.AddMate5(typ,2,False,0.,0.,0.,1.,1.,0.,0.,0.,False,False,0,stat)
 d.ClearSelection2(True)
 print('mate',typ,stat.value,result,flush=True)
 if result is None or stat.value!=1:raise RuntimeError(('mate failed',typ,stat.value))
def groupname(sel):return 'FX22_'+sel
def idcheck(d):
 d.ForceRebuild3(False);d.ClearSelection2(True)
 m=sw_get(d,'InterferenceDetectionManager')
 m.TreatCoincidenceAsInterference=False;m.TreatSubAssembliesAsComponents=True
 m.IgnoreHiddenBodies=False;m.ShowIgnoredInterferences=True
 try:
  res=[]
  for a in sw_get(m,'GetInterferences') or ():
   res.append(dict(volume=round(float(sw_get(a,'Volume'))*1e9,5),names=[str(sw_get(i,'Name2')) for i in sw_get(a,'Components')]))
  return res
 finally:m.Done()
def make(sw,name,inst,kind='assembly',retain=True):
 active=sw.get_info().active_doc_title
 partdocs={};d=None;comps={};byindex=[]
 app=sw.app;app.CommandInProgress=True
 try:
  d=sw.new_assembly();title=str(sw_get(d,'GetTitle'))
  av=d.ActiveView;av.EnableGraphicsUpdate=False
  app.DocumentVisible(False,1);app.DocumentVisible(False,2)
  for a in inst:
   k=a['k']
   if k not in partdocs:partdocs[k]=sw.open_assembly(npart(k)) if k=='ROTOR' else sw.open_part(npart(k))
  app.DocumentVisible(True,1);app.DocumentVisible(True,2)
  sw.activate_document(title)
  for i,a in enumerate(inst):
   if i%20==0:print('component',name,i,len(inst),flush=True)
   k=a['k'];cp=d.AddComponent5(str(npart(k)),0,'',False,'',0.,0.,0.)
   if cp is None:raise RuntimeError('add component '+k)
   byindex.append(cp)
   if k not in comps:comps[k]=cp
   if not i:
    d.ClearSelection2(True);cp.Select4(False,vt_null_dispatch(),False);d.UnfixComponent()
   _apply_component_transform(app,cp,ComponentPlacement(npart(k),*a['pos'],rx_deg=a['rx'],ry_deg=a['ry'],rz_deg=a['rz']))
   if a['g']!='spin':
    d.ClearSelection2(True);cp.Select4(False,vt_null_dispatch(),False);d.FixComponent()
  d.ClearSelection2(True);d.ForceRebuild3(False)
  if 'ROTOR' in comps:
   a=comps['T01_Bearing'];rot=comps['ROTOR']
   b=next(ch for ch in sw_get(rot,'GetChildren') if 'T02_Spindle' in str(sw_get(ch,'Name2')))
   mate(d,1,face(a,'r',6),face(b,'r',6))
   mate(d,0,face(a,'z',8),face(b,'z',-40))
  if 'T02_Spindle' in comps and not name.startswith('ROTOR'):
   a=comps['T01_Bearing'];b=comps['T02_Spindle']
   mate(d,1,face(a,'r',6),face(b,'r',6))
   mate(d,0,face(a,'z',8),face(b,'z',-40))
   for cp,v in zip(byindex,inst):
    if v['g']=='spin' and v['k']!='T02_Spindle':mate(d,16,b,cp)
  d.ForceRebuild3(False)
  status={'count':len(inst),'interference':idcheck(d),'issues':PB.check_feature_errors(d)}
  print('RESULT',status,flush=True)
  av.EnableGraphicsUpdate=True
  d.ClearSelection2(True);d.ShowNamedView2('*Isometric',7);d.ViewZoomtofit2()
  if not retain:return
  from motion import look
  look(sw,d,'model_'+name,(-.48,1.,.5))
  if name.startswith('internal'):
   look(sw,d,'model_detail',(-.35,1.,.26))
  out=R/'native'/(groupname(name)+'.SLDASM')
  if out.exists():raise FileExistsError(out)
  sw.save_document(d,out)
  sw.save_document(d,R/'step'/(groupname(name)+'.STEP'))
  look(sw,d,'SWbuild_'+name,(.12,1.,.52))
  (R/'evidence'/(name+'.json')).write_text(json.dumps(status,indent=2,ensure_ascii=False),encoding='utf8')
 finally:
  app.DocumentVisible(True,1);app.DocumentVisible(True,2)
  if d is not None:sw.close_document(d)
  for dd in partdocs.values():
   try:sw.close_document(dd)
   except Exception:pass
  app.CommandInProgress=False
  if active:sw.activate_document(active)
def select(mode):
 if mode=='ROTOR':return [dict(i,g='rigid') for i in items if i['g']=='spin']
 sub=[i for i in items if i['g'] in {'test':['spin','drive'],'skeleton':['spin','drive','frame','envelope'],'internal':['spin','drive','frame','optic','electric','bolt'],'full':['spin','drive','frame','optic','electric','bolt','cover'],'check':['spin','drive','frame','optic','electric','bolt','envelope','cover']}[mode] and i['g']!='spin']
 return sub+[dict(k='ROTOR',pos=(0,0,0),g='spin',rx=0,ry=0,rz=0)]
if __name__=='__main__':
 with SolidWorksSession() as sw:
  for name in sys.argv[1:]:
   if not npart('ROTOR').exists() and not name.startswith('ROTOR'):make(sw,'ROTOR_R',select('ROTOR'))
   make(sw,name,select(name.split('_')[0]),retain=not name.startswith('test'))
