from pathlib import Path
import csv,json,sys
from PIL import Image,ImageDraw,ImageFont
import numpy as np, trimesh as tm
out=Path(sys.argv[1] if len(sys.argv)>1 else 'review')
rows=list(csv.reader((out/'plates.csv').open(encoding='utf-8-sig')))[1:]
meta=json.loads((out/'model.json').read_text(encoding='utf8'))
titles='驱动侧底板 普通底板１ 普通底板２ 普通底板３ 导向圈与支筒 止抬圈与插座 载物台与底脚 环板与配重 环板与盖板 环板与左梁 环板与右梁 齿圈与锁片 齿圈与底脚 手轮与立柱 光学座与滑块 棋盘与内芯 光学替身'.split()
img=Image.new('RGB',(1440,1990),'#eff3f6');d=ImageDraw.Draw(img)
def label(x,y,txt,size=19,col='#173854',b=True):
 f=ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd' if b else '')+'.ttc',size)
 d.text((x,y),txt,font=f,fill=col,anchor='lt')
label(48,37,'ORBIT   /   V3      全打印手动版',32);label(48,93,'256 × 256 mm    ·    46 种零件    /    86 件    /    17 盘',22,'#087675')
label(822,54,'装实物时可跳过第 17 盘的光学替身',22)
label(822,98,'图为 STL 顶视投影。实际支撑、裙边和禁放区请用切片预览核对。',17,'#46657d',False)
for i in range(1,18):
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
label(410,1650,'打印前检查',28)
for j,s in enumerate(['01–04    四块底板单独打印，驱动侧底板有手轮轴孔。','05–07    整圈与圆台平放，确认第一层平整。','08–13    环板与齿圈错开 22.5° 拼接，滑动面不能有焊料凸起。','14–16    立柱半节高 175 mm。棋盘面在 2.6 mm 处换色。','17          只用于试装。需要成像和发光时换成真实设备。']):
 label(412,1707+44*j,s,21,'#32536d',False)
img.save(out/'plates.png')
