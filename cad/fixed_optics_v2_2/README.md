# 固定光路 V2.2 · 120 mm 目标与 15 × 5 mm 孔槽

优先打开 [五页报告](V22_review.pdf)、[孔底遮挡仿真](optics.html)、[整机三维预览](Fixed_V22.html)。两个 HTML 放在同一文件夹即可离线跳转，三维页面需要支持 WebGL。蓝线为相机轴，另两条为激光中心方向。可拖动角度、开关试块、选择视锥和圆柱包络。三维视图展示位置，孔底图计算激光与相机同一时刻的共同可见性。

## 选型与证据

- 先运行 search.py、visibility.py，分别得到相机搜索、激光组合与孔槽可见性结果，再以选出的参数建模。候选搜索只在指定边界内比较。目标范围按 [区赛参考细则](https://www.xupt.edu.cn/system/_content/download.jsp?owner=1409300838&urltype=news.DownloadAttachUrl&wbfileid=BF5DE04DE4249D2F03DE15E1B6D18D8A#page=9)。校核用回转圆柱包络的体积不等于目标实体体积。
- 保留 V2.1 原件。主台、带轮、轴系和合适的夹具从原版按参数、文件哈希复用。63 种零件用于整机及包络校核，其中 52 种复用，另有独立 X02 校验件。新底板、顶板、三根立柱的位置和长度、新护罩、弯头和全部装配用系统中的 SolidWorks 2024 API 生成。原生拉伸与孔槽由 parameters.json 及 scripts/layout.py 驱动，未为每条草图线单独添加尺寸方程。
- 解压后把整个 native 文件夹放在一起，保留同级引用。[整机](native/FX22_full.SLDASM) 有封闭罩；[内构](native/FX22_internal.SLDASM) 隐去罩体；[检查装配](native/FX22_check_R.SLDASM) 包含 Ø169.706 × 120 包络；[转子](native/FX22_ROTOR_R.SLDASM) 随主轴绕 Z 轴转动。STEP 不保留运动配合。SW_ 与 model_ 图来自真实 SolidWorks 视口，view_ 图来自浏览器渲染。外壳需保持不透光，未验证激光安全和动态停机。
- [物料](BOM.csv)、[关键尺寸](dimensions.csv)、[参数](parameters.json)。除 PLA_prototype 中的试件外，不应将 stl 文件全当作打印清单。电机轴、带轮、镜头、板卡、紧固件与开关等为安装包络，订购前复核真实尺寸。金属主承载结构和热源隔离保留。机壳外形未计接出线缆与外置上位机。
- V2.2 采用相机竖装、原始图像 1440 × 1080。相机端必须用合适的 USB 弯头，直插长尾线会耗尽顶部空间。较早的 USB 侧出方向曾碰到滑槽螺钉，已改向。门扣也已避开线盒。余高极小，先复核脚垫、线缆和螺钉，不得靠倾斜机箱过检。

## 试制与复核

1. 先打 [04 盘](PLA_prototype/04_TestOnly.3mf)。它是 Ø80 × 120 的孔槽试块，中心孔与偏心 20 mm 圆孔各一个，方槽位于对侧，开口均为 15 mm，深度均为 5 mm。按高度方向正立打印，不要给开口加支撑。先量实际孔径和深度，此件只检查视野与可见性，不可当作真值量具。
2. 01 盘为光学座，02 盘为防夹环，03 盘为电控与罩体支架。按 256 × 256 平台给出几何和摆放，无机型及切片预设。先打一个夹套及叉架，核对光筒、嵌件和调节余量。拟用 Ø12.16 孔夹持名义 Ø12 筒，实物尺寸未冻结。
3. 先校轴系、张力和回零，再装框架与光学头。相机参考点、双激光中心见尺寸表；激光筒还需滚转到竖直过轴。调整完每个光学件都须重标定。在不点亮激光时确认四边、对焦、深度与机架遮挡。硬件门联锁、禁止自行复光、漏光和急停未验收前不点亮激光。
4. 在本目录执行 python scripts/sensor_fit.py 可复算理想图像边缘。实物标定后运行 python scripts/sensor_fit.py --yaml ../../config/calib_camera.yaml --offset 30；offset 需要以真实入口瞳与外参修订。当前未提供实机内参，未确认光扇有效范围和入射亮度。
5. 低速逐步采集，先测停稳时间。按目标特征选择步长，0.25°/0.5°/1° 的单件整圈为 1440/720/360 个位置。总时限 600 秒还包括换件和出结果，不可默认最小步长满足时限。输出端精度单独填 output_measurements.csv，用 python scripts/output_test.py 实测记录.csv 验证，不能以 CAD 或电机回读替代。

## 仿真口径

视场计算把目标置于台心，向外保守取半径 60√2 mm。脚本 search.py 在网格上以画幅、偏心和最高孔口净空的最小归一化项打分，score 只作排序。激光候选按遮挡、扇角及与机械空间的匹配综合选择。visibility.py 在与相机方位对齐的坐标中求交，激光相对相机方位为 −60° 和 +40°。测试条件涵盖上沿 50、80、100、120 mm，深 5 mm，15 组偏心及方槽角度范围。圆底按半径 7.5 的网格计数，方底边长 15。允许连续转动，无遮挡指底点既在光平面内、又能经同一开口接收到光并成像。这个比例不能替代真实有效像素比例。离散步距另见 step_sampling.csv，按有效光线段计算，不代表能逐点捕获连续回转的所有点。

evidence/analysis.json 包含装配网格的碰撞候选、光线和包络。套筒、轮带、螺纹近似面的细小网格交叠与真实干涉须区分，以 SolidWorks 原生实体及实物公差为准。evidence/final_validation.json 汇总重开后姿态、干涉与位置回读。三维运动只求解刚性转子，网页另按 4.5 倍转动主动轮，没有计算皮带弹性与电机闭环。

## 重建环境

Windows、SolidWorks 2024、Python 3.12、pywin32、NumPy、Pillow、trimesh、shapely、manifold3d、OCP。复制 engine、scripts、parameters.json、output_measurements.csv 到新目录，并建立 native、step、stl、evidence、study 空文件夹。按顺序执行 scripts 下的 search.py、visibility.py、discrete.py、generate.py、gauge.py、assembly.py check_R full internal、motion.py check_R full internal、measure.py、step_check.py、mass.py、plates.py、validate.py。若不从旧版复制相同零件，省略 reuse.py 即可生成全部零件。预览基于 Node.js、three 0.160.1、esbuild 和 Chrome，先用 meta.py 输出位置，再从根目录运行 node scripts/pack.cjs。改变参数后须同步核对视锥、插图、文档及验证输入。