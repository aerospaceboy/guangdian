# 机械结构 V2.0 ｜ 固定相机、固定双线激光与中央转台

本版与原 Orbit 系列独立，项目坐标为载物台上表面中心，单位 mm。保留原型状态。没有接入多余相机、额外激光器或滤光片。

## 建议打开顺序

1. [离线交互预览](Fixed_V2.html) 可在本地支持 WebGL 的浏览器内打开。可选整机、夹层、同步带、转台轴系、正侧视和宽视场机位。橙色短线是角度标记，透明光面是几何示意。切换机位后需要重新标定。
2. [设计与验证报告](V2_机械设计验证报告.pdf) 第 2 页给出视场，第 3 页是传动选择，第 4 页是装配与防护，第 5 页是验证和实测方法。
3. 用 SOLIDWORKS 2024 或兼容版本打开 [内构装配](native/FX2_internal.SLDASM) 和 [封闭整机](native/FX2_full.SLDASM)。将整个 native 目录一起解压，保留同级引用。[转子](native/FX2_ROTOR_R.SLDASM) 是刚性子装配。若软件提示查找引用，请选解压后的同目录，避免载入之前版本。
4. [主装配带目标包络](native/FX2_check_R.SLDASM) 与 [宽视场试验位](native/FX2_FOV.SLDASM) 包含外壳和 Ø200 × 200 校核体。隐藏 G01～G05 护罩件可观察内部。另有 [整机 STEP](step/FX2_full.STEP) 与 [内构 STEP](step/FX2_internal.STEP)，STEP 未携带运动配合。
5. [采购清单](BOM.csv) 与 [关键参数表](dimensions.csv) 均为 UTF-8 CSV。采购前先核对镜头、激光筒、传动件接口及控制板。[打印目录](PLA_prototype) 仅含 PLA 候选件、三盘 3MF 与排版 CSV。其余 stl 是从 SolidWorks 导出的分析网格，并非打印清单。防护罩、热源安装板与传动轴承件不应替换成普通 PLA。

## 机械方案边界

- 同步带采用 16T/72T、3 mm 节距、384 mm 节长，考虑张力调节与密封夹层。电机按雷赛 42CME06D、驱动按 CL42D 预留。未装入第二套驱动。成品轮与夹紧轮毂、齿形、滚道、螺纹和部分外购件只做安装包络。传动轮和带在主装配内表达静态安装关系，盘面角度测试直接驱动转子。
- 机架采用三根独立型材。相机和激光位置由脚本与初始装配变换驱动，调节件按名义位固定，未为每一自由度添加交互配合。角度计的现场读数、真实轴系公差和上电性能均待验证。设备上表面存在支撑不足或重心不稳的目标，不能以夹持补救。
- 原始参考的 A 光筒沿光轴后移 34。早期校核发现锁紧头靠近立柱，已将弧形锁紧槽移到枢轴上方。快扣与隔板的重叠已通过调整下扣高度排除。第一轮散件配合测试出现轴转而盘不随动，最后采用独立刚性转子，磁标与盘面位置均随动。
- 门开断电、双路互斥、急停、复位、防反射及防夹是实物验收项目。模型仅含机械位与接口，未做安全等级判定。在确认正式赛题许可前，本方案仅作自动转动物体的原型。缺实际设备时不能用 CAD 或电机回读代替输出端测量。

## 现场测量

复制 output_measurements.csv，每个负载单独一份。actual_deg 仅填独立角度基准测得的度数。instrument 填仪器和校准编号，load_g、settle_ms 分别为负载与停稳时间，axial_mm 与 radial_mm 为量表读数。顺逆转都以同一零位为准。按 3200 脉冲/电机转设置的 pulses_delta 是理论命令，非测量值。

运行 `python scripts/output_test.py 实测文件.csv`。原始表为空时输出“尚无实测数据”。脚本统计已填写行，不对缺失工况判定合格。合成数据仅用于 scripts/test_output.py 算术自检，不混入实测表。查看 [SolidWorks 复核](evidence/full_reopen.json)、[独立 STEP 回读](evidence/step_readback.json)、[视场及网格](evidence/analysis.json)、[重开汇总](evidence/final_validation.json)。SW_ 和 model_ 开头 PNG 来自 SolidWorks SaveBMP；view_ 开头为离线网页渲染。

## 按参数重建

本版复用项目的 SolidWorksSession 和 ParametricPartBuilder，另写装配配合与回读程序，生成真实拉伸、切除与原生特征。尺寸由 parameters.json 和 scripts/layout.py 给出，不能把草图当作全部已定义的方程模型。若调整机位、板厚或光筒尺寸，还需重查孔位、弧槽与装配接触关系。

请在新的空白副本下保留 engine、scripts、parameters.json 和空目录 native、stl、step、study、evidence。保持 SolidWorks 无其他工程打开。依序执行 scripts/generate.py、scripts/assembly.py full internal check_R、scripts/fov.py、scripts/motion.py full internal check_R FOV。之后用 scripts/measure.py、scripts/step_check.py、scripts/mass.py、scripts/plates.py、scripts/meta.py、scripts/validate.py 复核。图文表述和参数表需随版本更新。所有 Python 命令以 python 开头，预览用 node scripts/pack.cjs 生成。脚本不会联网。已交付的模型和离线预览无需运行重建脚本。

本机建模环境为 Windows、SOLIDWORKS 2024 SP5、Python 3.12、pywin32、NumPy、Pillow、trimesh、manifold3d、shapely、cadquery-ocp-novtk。网页与报告使用 Node、three 0.160.1、esbuild、playwright-core 及已安装 Chrome。