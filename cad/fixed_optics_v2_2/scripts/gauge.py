from generate import *
# Three recesses machined in one face. Coupon not included in assembly or bill of materials.
add('X02_Gauge','孔槽遮挡试块 Ø80×120','Test',[cy(80,120),('fblind','XY',120,[(0,0),(20,0)],15,5),pocket(15,15,5,-20,0,120)],extra=True)
with SolidWorksSession() as sw:generate(sw,'X02_Gauge')
