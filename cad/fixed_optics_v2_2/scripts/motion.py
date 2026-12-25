from assembly import *
import math
def xform(sw,M):
 data=[*M.T.flatten().tolist(),0.,0.,0.,1.,0.,0.,0.]
 mu=module().IMathUtility(raw(sw_get(sw.app,'GetMathUtility')))
 return mu.CreateTransform(win32com.client.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_R8,data))
def look(sw,d,name,eye):
 m=d.ActiveView
 eye=np.array(eye,dtype=float);eye/=np.linalg.norm(eye)
 x=np.cross([0.,0.,1.],eye);x/=np.linalg.norm(x)
 y=np.cross(eye,x)
 mat=np.vstack([x,y,eye])
 v=module().IModelView(raw(m))
 v.Orientation3=xform(sw,mat)
 d.ClearSelection2(True);sw_get(d,'ViewZoomtofit2');sw_get(d,'GraphicsRedraw2')
 bmp=R/'study'/(name+'.bmp')
 if not d.SaveBMP(str(bmp),1700,1300):raise RuntimeError('BMP')
 with Image.open(bmp) as im:im.save('evidence/'+name+'.png')
def coords(comp):
 x=module().IComponent2(raw(comp)).Transform2
 return np.array(module().IMathTransform(raw(x)).ArrayData)
def validate(sw,name,steps):
 doc=sw.open_assembly(R/'native'/(groupname(name)+'.SLDASM'))
 app=sw.app;app.CommandInProgress=True
 try:
  doc.ForceRebuild3(False)
  comps=doc.GetComponents(False)
  dd={};frames=[]
  for comp in comps:
   n=str(sw_get(comp,'Name2')).split('/')[-1].split('-')[0].replace('FX22_','')
   dd[n]=comp
   frames.append(dict(key=n,matrix=coords(comp).tolist()))
  v={'instances':len(comps),'frames':frames,'errors':PB.check_feature_errors(doc),'poses':[]}
  print('OPEN',name,len(comps),v['errors'],flush=True)
  if 'T02_Spindle' in dd:
   sp=module().IComponent2(raw(dd['ROTOR_R']))
   print('table fixed',sw_get(dd['T04_Table'],'IsFixed'))
   for angle in steps:
    c=cos(radians(angle));s=sin(radians(angle))
    m=xform(sw,np.array([[c,-s,0],[s,c,0],[0,0,1.]]))
    solved=sp.SetTransformAndSolve2(m)
    sw_get(doc,'EditRebuild3')
    a=coords(dd['T04_Table']);t=degrees(atan2(a[1],a[0]))%360
    pos=dict(rotor=np.round(coords(dd['ROTOR_R'])[:2],7).tolist(),command=angle,solve=bool(solved),disc=t,magnet=np.round(coords(dd['T08_HomeMark'])[9:12]*1000,4).tolist())
    if angle in (0,45,90,180,270,359):pos['interference']=idcheck(doc)
    print('angle',pos,flush=True);v['poses'].append(pos)
   if steps:sp.SetTransformAndSolve2(xform(sw,np.eye(3)));sw_get(doc,'EditRebuild3')
  Path('evidence/'+name+'_reopen.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
  look(sw,doc,'SW_'+name,(.64,1.0,.56))
  if name.startswith('internal') or name.startswith('skeleton'):
   look(sw,doc,'SW_'+name+'_side',(-1.,.32,.24))
   look(sw,doc,'SW_'+name+'_top',(.001,1.,12.))
 finally:
  sw.close_document(doc);app.CommandInProgress=False
if __name__=='__main__':
 with SolidWorksSession() as sw:
  for arg in sys.argv[1:]:
   validate(sw,arg,[0,.25,.5,1,45,90,180,270,359,360] if arg.startswith(('skeleton','check','full')) else [0])
