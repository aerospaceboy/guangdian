# 固定光路 V2.1 ｜ 6 mm 竖装与 Emm_V5.0

## 先看模型

打开 [离线三维预览](Fixed_V21.html) 或 [四页复核报告](V21_review.pdf)。网页的蓝色光轴通过台面上方 100.57 mm，两束激光仍通过 60 mm。两光平面通过旋转轴，故主光轴不必穿过激光中心光线的交点。打开“6 mm 理想视锥”和“Ø200 × 200 测量空间”比较入瞳前移 30 mm 的假设。网页模拟转动仅为运动学示意。

- [完整原生装配](native/FX21_full.SLDASM) 有封闭护罩。首次观察建议打开 [内构装配](native/FX21_internal.SLDASM)。
- [目标包络检查装配](native/FX21_check_R.SLDASM) 多一个 Ø200 × 200 圆柱。相机、激光器和电机为接口包络。
- [刚性转子](native/FX21_ROTOR_R.SLDASM) 包括盘、法兰、轴、带轮、零位磁标、夹环及盘面螺钉。解压时整份 native 目录放在一起，勿只复制顶层 SLDASM。SW2024 原生零件按脚本生成拉伸、切除和孔槽，位置由脚本和装配配合定义，未把全部尺寸做成方程驱动。
- [STEP 整机](step/FX21_full.STEP) 和 [STEP 内构](step/FX21_internal.STEP) 适合跨软件审阅，不含运动配合。
- [BOM](BOM.csv)、[关键尺寸](dimensions.csv)、[排版表](PLA_prototype/layout.csv)。以 PLA_prototype 下三盘 3MF 和试样 STL 为打印范围。stl 中其余网格供计算或查看，包含不适合打印的外购件。

## 安装前需要确认

1. **目标与镜头**　以居中回转直径 200 mm 为上限。Ø190 载盘不自动保证底面稳定。若样件底面为 200 mm 正方形或偏心摆放，先复测外接圆、重心和全圈净空。正方形的四角扫掠在当前机壳内会碰撞。不得通过夹持目标补救。
2. **驱动**　按安装面以下机身 48、尾板 20 的假设，电机底部只余 4 mm。确认轴伸、止口、螺钉深度、尾板和线束，特别检查出线是否向下。保留 Ø12 主轴双 6001 支承，先单独测回转阻力、轴向跳动和径向跳动。T05/T13/T16 为标准件节径包络，不应按其外形加工同步齿。带轮紧固、轴承公差和预紧待实物确认。
3. **框架**　从台面看，电机位于 −X 一侧，门在 +Y。先装底板与夹层，再固定立柱及三角顶板。上板与柱脚的 6 个孔各自对应三根型材的双端孔。使用角尺对准，再交替拧紧。外罩折边件沿四角和各板中部布置。检查铝板挠度、支点刚度和反射路径。
4. **光学机构**　先试打一套叉架、相机托和激光夹。竖装时机身长边像素方向竖直，安装面从底部转到侧面。用两颗 M3×8 先装相机并确认不顶底，然后装双耳短轴和锁紧件。靠立柱侧先预装，留出扳手和调焦锁紧丝空间。滑块配合间隙、实际调角和 USB 弯曲半径需在罩内复核。实测光筒后再决定 Ø12.16 夹孔和嵌件底孔是否修改。打印方向已在 3MF 给出，支撑和材料设置仍须切片确认。
5. **校准与安全**　完成接地、门开硬件失电、线缆固定、运动防夹、急停、复位和漏光验收前，保持激光关闭。光源由 STM32 互斥触发，不增设其他摄像头或光源。开门取物、关门后手动复位。外罩与联锁接口只做了机械布置，未验证实现安全等级。移动目标能否参赛仍需正式规则解释。

## 文件验证与离线复核

主装配含 176 个实体实例。原生干涉结果见 evidence/full.json，复开及驱动读回见 evidence/full_reopen.json。SW_ 与 model_ 图片由 SolidWorks 导出，view_ 为本地网格渲染。evidence/analysis.json 记录光路、入瞳偏移和几何敏感性。mesh_overlaps 是离散网格候选，同轴面、套筒和带轮节径处的三角化误差不代表精密件装配公差达标。原生实体检测按实际配合状态分别验证。三组俯仰在名义角 ±5° 做外部件采样检查，排除了同一组件及其叉架配合面，不代表全行程等效验收。

在本目录用 Python 运行 `python scripts/sensor_fit.py` 得到 6 mm 理想模型。实际标定后用 `python scripts/sensor_fit.py --yaml ../../config/calib_camera.yaml --offset 30` 读取阶段二的原始 1440 × 1080 图像内参和畸变；offset 为从机身中心沿光轴向前的参考距离，需按实测外参修订。图像若在标定前做过软件旋转，不得照用该坐标定义。没有真实内参时，程序的结果只说明几何覆盖可能性。

output_measurements.csv 为台面端实测空表。按实际驱动设置复核每转脉冲数。不同负载分开记录，用独立台面角度仪给 actual_deg 赋值，填写仪器、负载及停稳时间。执行 `python scripts/output_test.py 实测文件.csv`。电机驱动回传位置不能当成外环或载台实测精度。test_output.py 仅用临时合成数据测试算法。

## 版本与复现

V2.0 原件哈希核对结果在 evidence/previous.json。reuse.json 列出从 V2.0 复用的零件，其他零件由现有 SW API 工具新建。重建请另建空白副本，保留 engine、scripts 和 parameters.json，建立 native、step、stl、study、evidence 空目录。顺序为 generate.py、assembly.py check_R full internal、motion.py check_R full internal、measure.py、stiffness.py、step_check.py、validate.py。界面、BOM、说明书参数只对应这次评审配置。需要 Windows、SolidWorks 2024、pywin32、NumPy、trimesh、shapely、manifold3d、Pillow 和 OCP。预览已经嵌入资源，无需联网。