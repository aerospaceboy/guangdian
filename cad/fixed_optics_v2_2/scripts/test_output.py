"""Independent acceptance arithmetic check. Synthetic values never enter the field file."""
import tempfile, csv, pathlib, io
from output_test import evaluate,create
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d)/'unit.csv'
 create(p)
 assert evaluate(p)['empty']==15138
 lines=p.read_text(encoding='utf-8-sig').splitlines()
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(lines[0].split(','))
  for line in lines[1:]:
   row=line.split(',');q=float(row[4]);dr=int(row[2]);n=int(row[1])
   w.writerow(row[:6]+[(q+dr*.025+(n-2)*.001)%360,'SYNTHETIC_TEST',100,120,.01 if q==0 else 0,.02 if q==0 else 0])
 o=evaluate(p)
 assert abs(o['max_reversal_deg']-.05)<1e-7 and abs(o['max_three_run_range_deg']-.002)<1e-7
 assert all(abs(t['closure_error_deg'])<1e-6 and abs(t['radial_TIR_mm']-.02)<1e-6 for t in o['series'])
 print('PASS: blank, 15138 synthetic observations, wrap, reversal, repeatability, closure and TIR')
