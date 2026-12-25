from layout import *
from OCP.STEPControl import STEPControl_Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer

report={}
for name in [*spec,'X02_Gauge','full','check_R','ROTOR_R','internal']:
 path=Path('step')/('FX22_'+name+'.STEP')
 reader=STEPControl_Reader();assert reader.ReadFile(str(path))==IFSelect_RetDone
 reader.TransferRoots();s=reader.OneShape()
 ex=TopExp_Explorer(s,TopAbs_SOLID);n=0
 while ex.More():n+=1;ex.Next()
 bb=Bnd_Box();BRepBndLib.AddOptimal_s(s,bb,False,False)
 b=np.array([[p.X(),p.Y(),p.Z()] for p in [bb.CornerMin(),bb.CornerMax()]])
 ok=BRepCheck_Analyzer(s).IsValid()
 report[str(path)]=dict(solids=n,size=(b[1]-b[0]).round(3).tolist(),valid=ok)
 if n>1 or not ok:print(path,report[str(path)],flush=True)
Path('evidence/step_readback.json').write_text(json.dumps(report,indent=2))