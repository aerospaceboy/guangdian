from pathlib import Path
import csv,json,sys
from PIL import Image,ImageDraw,ImageFont
import numpy as np, trimesh as tm
out=Path(sys.argv[1] if len(sys.argv)>1 else 'review')
rows=list(csv.reader((out/'plates.csv').open(encoding='utf-8-sig')))[1:]
meta=json.loads((out/'model.json').read_text(encoding='utf8'))
titles='驱动底板 通用底板１ 通用底板２ 通用底板３ 双脚梁与驱动 双脚梁 导向载台 齿环０与１ 齿环２与３ 齿环４与５ 整根横梁 立柱与配重 光学夹座 标定附件 光学替身'.split()
img=Image.new('RGB',(1440,1650),'#eff3f6');d=ImageDraw.Draw(img)
def label(x,y,txt,size=19,col='#173854',b=True):
 f=ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd' if b else '')+'.ttc',size)
 d.text((x,y),txt,font=f,fill=col,anchor='lt')
label(48,37,'ORBIT   /   V4      Emm42 V5.0 电动版',32);label(48,93,'256 × 256 mm    ·    主机 30 件    /    13 盘 + 2 盘附件',22,'#087675')
label(822,54,'先用 00 试配盘检查电机与轴孔',22)
label(822,98,'图为 STL 顶视投影。实际支撑、裙边和禁放区请用切片预览核对。',17,'#46657d',False)
for i in range(1,16):
 sub=[row for row in rows if int(row[0][:2])==i]
 x=47+((i-1)%4)*340;y=159+((i-1)//4)*362
 d.rounded_rectangle((x,y,x+315,y+339),radius=14,fill='white')
 label(x+17,y+15,'%02d'%i,22,'#087675')
 label(x+64,y+15,titles[i-1],20)
 label(x+249,y+17,str(len(sub))+' 件',17,'#45687c',False)
 ox=x+157;oy=y+190
 d.rectangle((ox-128,oy-128,ox+128,oy+128),fill='#f1f5f8',outline='#b7c8d5')
 for r in sub:
  key=r[2];m=tm.load(out/'print'/(key+'.stl'))
  p=m.vertices[:,:2]-m.bounds[:,:2].mean(axis=0)+np.array(r[4:6],float)-128
  p=p*[1,-1]+[ox,oy]
  faces=m.faces[m.face_normals[:,2]>.01]
  for face in faces:
   d.polygon([tuple(pt) for pt in p[face]],fill='#'+meta['parts'][key]['color'])
label(1090,1272,'试配盘 00',22)
for i,s in enumerate(['电机孔位片、压楔、夹座、','20 齿轮可先小批试配。','','其中 3 件可用于整机。','若尺寸吻合，第 05 盘仅','需打印两件跨缝脚，可直接','用第 06 盘替代。','','第 15 盘只用于外形试装。']):
 label(1090,1326+i*27,s,18,'#32536d',False)
img.save(out/'plates.png')