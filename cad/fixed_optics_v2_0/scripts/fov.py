"""Separate alternate framing study. Leaves the requested reference setup intact."""
from layout import *
import copy
def alternative(seq):
 out=copy.deepcopy(seq)
 about=np.array(layout['camera'][0])
 a=radians(layout['camera'][2]-48.9)
 rot=np.array([[1.,0.,0.],[0.,cos(a),-sin(a)],[0.,sin(a),cos(a)]])
 for i in out:
  if i['g'] not in ['optic','bolt']:continue
  v=np.array(i['pos'])
  if np.linalg.norm(v-about)>80:continue
  if i['k'].startswith(('S11','S12')):continue
  if i['k'].startswith(('S04','S07','S10')):
   i['pos']=(v+[0,0,14]).tolist()
  elif i['k'].startswith('P03'):
   i['pos']=(v+[0,-3,14]).tolist()
  else:
   i['pos']=(rot@(v-about)+[0,-153,284]).tolist()
   if i['k'].startswith(('P01','O0','S01')):i['rx']+=degrees(a)
 return out
if __name__=='__main__':
 from assembly import make,select,SolidWorksSession
 alt=alternative(select('check'))
 Path('evidence/fov_placement.json').write_text(json.dumps(alt,indent=1),encoding='utf8')
 with SolidWorksSession() as sw:make(sw,'FOV',alt)
