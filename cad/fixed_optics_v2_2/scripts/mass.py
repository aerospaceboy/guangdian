from layout import *
import csv,collections
counts=collections.Counter(i['k'] for i in items)
density={'Al':2.7,'BlackAl':2.7,'Steel':7.85,'Brass':8.4,'Shade':2.7,'Door':2.7,'PLA':.76,'Seal':1.1,'Belt':1.25,'Ins':1.1,'Magnet':7.4}
budget={'T01_Bearing':22,'T09_Hall':4,'T11_Emm42':390,'T18_Driver':90,'E03_STM32':85,'O01_Camera':100,'O02D_Lens':65.8,'O03R_USB':12,'O04_Laser':22,'O05_Wire':8,'G07_Interlock':48,'G10_Latch':18,'X01_Sweep':0}
def mass(k):
 s=spec[k];v=json.loads(Path('evidence/'+k+'.json').read_text(encoding='utf8'))['volume_mm3']*.001
 if k=='T12_Axis':return 0
 if k in budget:return budget[k]
 return v*density[s['mat']]
extra=[
('B01','M5×16 轴承座固定螺钉、螺母与垫圈',4,'套',32,'底板下方装入，确认孔位和螺纹'),
('B02','M4 贯穿拉杆及垫圈、锁紧螺母',4,'套',40,'T15 桥板隔柱，总叠厚79，候选M4×90'),
('B03','M4 长拉杆与隔板支柱螺母',4,'套',50,'A03 隔板支柱，总叠厚101，候选M4×110'),
('B04','M3 小头紧固件、螺母、垫片',6,'套',15,'防夹环4、零位传感器2，确认螺帽避让'),
('B05','M4 夹层安装螺钉螺母',4,'套',18,'控制板托盘4'),
('B06','M3 绝缘垫柱、螺钉与螺母',4,'套',12,'控制板实际孔距待核'),
('B07','外罩铆接、角座和快扣五金',1,'批',120,'依展开图复核门缝和固定点'),
('B08','遮光压条、接缝密封及双层过线密封',1,'批',85,'材料验光、阻燃与耐温待确认'),
('B09','硬接线门控安全回路、复位开关、急停和激光失电执行器',1,'套',160,'安全辅件，选型与联锁失效分析待专人验证'),
('B10','双路激光常关驱动、互斥使能、端子、熔断保护',1,'套',45,'与 STM32 及激光输入电平匹配，板位待核'),
('B11','固定线束、USB3 数据线、控制线、扎带及应力释放件',1,'批',165,'含机内段，线径、重量待核'),
('B12','盘毂、带轮夹紧件及轴向固定件',1,'批',40,'选购自带锁紧的轮毂，不得空套'),
('B13','电机及控制系统通用外置适配电源',1,'套',0,'外置，按实物核对电压及总电流，计重口径待确认'),
('B14','现有 Windows 笔记本与离线软件环境',1,'台',0,'上位机外置，不作为机架自重'),
('B15','导轨滑块、线夹与电气辅助安装件',1,'批',65,'含线夹固定M5三套、尾板线束夹及防松件'),
('B16','台面哑光表面处理',1,'项',0,'已计入金属台面，优先黑色消光处理'),
]
names={'Al':'铝合金','BlackAl':'哑黑铝盘','Steel':'钢','PLA':'PLA试样','Bearing':'采购轴承','Driver':'驱动器','Shade':'不透光铝板','Door':'不透光铝门','Magnet':'磁体','PCB':'电控件','Motor':'闭环步进','Switch':'门控五金','Seal':'弹性件','Ref':'相机或线束','Glass':'镜头','Brass':'铜嵌件','Ins':'触发舌','Laser':'激光模组','Belt':'同步带','Test':'校核用'}
specs={'T01_Bearing':'6001，12×28×8，实际游隙及精度等级待定','T02_Spindle':'Ø12阶梯轴，肩Ø17，轴承配合与轮毂锁固待确认','T03_Hub':'Ø56法兰，节圆42，4孔；夹紧方式待选','T04_Table':'Ø190×6，低头螺钉须低于表面','T05_Pulley':'3M，72齿，带宽9，孔Ø12，夹紧轮毂待选','T11_Emm42':'张大头42系列，机身长48、轴端Ø5×24为暂定','T12_Axis':'随电机供货，质量已计入 T11','T13_Pin':'3M，16齿，带宽9，Ø5，锁紧结构待选','T16_Belt':'384-3M-9，128齿，实物供货前确认','A05':'2040，6槽口，截面为接口近似','T18_Driver':'Emm V5.0 尾板按44×44×20 另加侧插头，实物待确认','E03_STM32':'现有板，100×72×18，孔距86×58均待测','O01_Camera':'海康 MV-CS016-10UC，29×29×30，M3孔核对实机','O02D_Lens':'MVL-HF0628M-6MPE 6mm Ø39×32.53，入口瞳待标定','O04_Laser':'650 nm 5 mW 一字线，暂按Ø12×40，发散角待测','P02D_Collar':'分体夹紧，孔径余量0.16，需按光筒复测','S11_Anchor':'M5 端面攻丝，简化为螺纹小径','O03R_USB':'仅代表侧出线弯头，需确认锁紧及尾部走线','G07_Interlock':'常闭强制断开型，额定与实际触发行程待选','G10_Latch':'检修门接口包络，钣金孔位随选型调整'}
out=[];total=0
for k,v in spec.items():
 if k.startswith('X'):continue
 q=counts[k];rec=json.loads(Path('evidence/'+k+'.json').read_text(encoding='utf8'));m=mass(k)*q;total+=m
 desc=specs.get(k, specs['A05'] if k.startswith('A05') else '按原型接口图复核实物')
 basis='选型估计' if k in budget or k=='T12_Axis' else '净体积×'+str(density[v['mat']])+' g/cm³'
 if k=='O02D_Lens':basis='海康标称'
 if k.startswith('A05'):basis='简化截面体积估计'
 dims='×'.join(f'{x:.2f}' for x in rec['size_xyz_mm'])
 out.append([k,v['title'],q,'件',names[v['mat']],dims,round(m,1),basis,desc])
for k,name,n,unit,m,note in extra:
 out.append([k,name,n,unit,'辅助项目','',m,'预算预留' if m else '不另计',note])
with open('BOM.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['编号','零件/采购项','数量','单位','材质或类别','模型外廓 mm','合计质量 g','质量口径','规格及复核项']);w.writerows(out)
reserve=sum(x[4] for x in extra)
x=dict(physical=sum(counts.values())-1,rows=len(out),model_g=round(total,1),extra_g=reserve,budget_g=round(total+reserve,1),reserve_g=round(10000-total-reserve,1))
print(x);Path('evidence/budget.json').write_text(json.dumps(x,indent=2))
