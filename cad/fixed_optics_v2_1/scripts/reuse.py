from layout import *
import shutil,hashlib
src=R.parent/'fixed_optics_v2_0'
evidence={}
for k,a in spec.items():
 old=src/'evidence'/(k+'.json')
 if not old.exists() or json.loads(old.read_text(encoding='utf8'))['source']!=json.loads(json.dumps(a)):continue
 for ext,folder in [('SLDPRT','native'),('STEP','step'),('STL','stl')]:
  org=src/folder/('FX2_'+k+'.'+ext);to=R/folder/('FX21_'+k+'.'+ext)
  if not to.exists():shutil.copyfile(org,to)
  assert org.read_bytes()==to.read_bytes()
 if not (R/'evidence'/old.name).exists():shutil.copyfile(old,R/'evidence'/old.name)
 evidence[k]=hashlib.sha256((src/'native'/('FX2_'+k+'.SLDPRT')).read_bytes()).hexdigest()
Path('evidence/reuse.json').write_text(json.dumps(evidence,indent=2))
print(len(spec),len(evidence),list(set(spec)-set(evidence)))