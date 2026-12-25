from reopen import *
with SolidWorksSession() as sw:
 d=sw.open_assembly(R/'native/FX2_skeleton.SLDASM')
 try:
  cs={str(sw_get(k,'Name2')).split('-')[0][4:]:k for k in d.GetComponents(False)}
  keys=['T02_Spindle','T03_Hub','T04_Table','T05_Pulley','T08_HomeMark']
  for k in keys:
   cp=cs[k];print(k,sw_get(cp,'IsFixed'),sw_get(cp,'GetConstrainedStatus'),len(sw_get(cp,'GetMates') or ()))
  for k in keys[:3]:
   sp=module().IComponent2(raw(cs[k]))
   mat=xform(sw,np.array([[0.,-1.,0.],[1.,0.,0.],[0.,0.,1.]]))
   print(k,mat.ArrayData,sp.SetTransformAndSolve2(mat))
   print([coords(cs[l])[:2] for l in keys])
   d.ForceRebuild3(False)
   print([coords(cs[l])[:2] for l in keys])
  for k in keys:
   cp=module().IComponent2(raw(cs[k]))
   dat=[0.,1.,0.,-1.,0.,0.,0.,0.,1.,0.,0.,0.,1.,0.,0.,0.]
   if k=='T08_HomeMark':dat[9:12]=[-.075,0.,-.009]
   mu=module().IMathUtility(raw(sw_get(sw.app,'GetMathUtility')))
   cp.Transform2=mu.CreateTransform(win32com.client.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_R8,dat))
  d.ForceRebuild3(False)
  print('group',[(k,coords(cs[k])[:2],coords(cs[k])[9:12]) for k in keys])
 finally:sw.close_document(d)