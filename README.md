# Opto3D · 光电设计竞赛赛题二

固定单相机、双线激光和旋转载物台的体积测量项目。当前机械基准为 [V3.5](cad/fixed_optics_v3_5_clean/README.md)，配套 [F 版底板](hardware/RevF_精简版/00_使用说明.md)、可插拔 STM32F103 最小系统板和张大头 TTL 驱动。实拍数据支持相机内参和单激光中心线提取。实机双光平面、回转轴、测量精度和总耗时仍待上机验证。

## 光测实验室 1.2

[95 组体积误差复核](docs/validation/lab1_2/体积误差复核.html) · [P2 取值条件与遮挡测试](docs/validation/lab1_2/README.md)

[快速使用](docs/OptoLab_使用指南.md) · [开发与构建](optolab/README.md) · [1.1 复算对照](docs/validation/lab1_1/README.md) · [1.0 的 48 组历史数据](docs/validation/lab1/精度对照.html)

- 本机运行 [启动光测实验室.cmd](启动光测实验室.cmd)，或直接运行 `dist/Lab1.2/OptoLab/OptoLab.exe`。它读取 E6 的既有报告、扫描或照片，不操作设备。现场采集仍从 E6 工作站进入。
- “复测统计”按独立采集去重。“高度对照”估计水平旋转和平移，区分共同可见、重新观测到的表面和新增缺测。导出目录可离线打开三维复核页。
- “精度复算”使用 P1 端点、径向积分与 P2 轮廓复核，以 E6 原值作为基准。实验值不会回写采集数据、比赛记录或补偿配置。“光条诊断”按通道检查曝光，“停机记录”解读已有记录。
- 单独双击 `dist/Lab1.2/双光扫描实验台.html`，可交互查看 V3.5 光路、传动、标定投影及反旋后的点云。所有模拟结果只用于开发与演练。仓库不跟踪本机 dist 和 build。

## 电脑端工作站 E6

[E6 使用指南](docs/E6_QUICKSTART.md) · [E6 离线记录](docs/validation/e6/README.md) · [蓝板固件说明](firmware/bluepill/README.md) · [E5 对照](docs/validation/e5/README.md)

**从 GitHub 克隆后，可直接用源码运行虚拟整机。** 在仓库根目录使用 Python 3.10 或更高版本。首次运行先在自己的 Python 环境中安装桌面依赖。虚拟模式不访问相机、串口或电机。

```powershell
python -m pip install -r requirements-desktop.txt
python -B scripts/workstation.py --virtual
```

默认可用 CPU。可选执行 `python -B scripts/build_optics.py` 和 `python -B scripts/build_cuda.py` 构建本机图像库和 CUDA 点云模块，分别需要 GCC 和 NVRTC。运行 `python -B scripts/verify_offline.py --software-only` 可检查软件功能。未安装可选组件时，对应的专项测试会说明跳过原因。

**已拿到 Windows 程序包时，双击解压目录中的“虚拟整机.cmd”。** 本机路径为 `dist/E6/Opto3D/虚拟整机.cmd`。这一路径启用模拟相机和虚拟控制器，数据与实机分开。练习复算可双击“离线演示.cmd”，选择 `dist/E6/三件回放` 任一工件的 scan.csv。移动样例时保留同级的 session.json、profiles.npz 和 calibration 目录。要对照 CPU 计算，使用“虚拟整机_仅CPU.cmd”。

仓库提供源码、构建脚本、测试和验收报告。`build/`、`dist/`、历史实拍和设备备份留在本机。本机另有四个可独立离线查看的截面示例，入口为 `dist/E6/截面演示`，打包在 `dist/Opto3D_E6_Sections.zip`。独立程序、源码和演练输入的本地归档分别为 `dist/Opto3D_E6_Win64.zip`、`dist/Opto3D_E6_source.zip` 与 `dist/Opto3D_E6_ThreeSamples.zip`。源码入口为[虚拟整机](虚拟整机.cmd)、[离线演示](离线演示.cmd)和[现场工作站](启动测量.cmd)。

实机模式用 `dist/E6/Opto3D/Opto3D.exe`。默认待机，手动开相机并主动启动扫描。本机蓝板此前通过 E2 无序列号固件的裸板回环。E6 工作站兼容 E2、E5。F 版的 PB14 故障监测需配套 E5 或 E6 固件，本轮没有给实板烧录。联调可点“裸板通信”。电机、激光、底板与相机时序尚未做整机验收。屏幕确认不能代替实体联锁和急停。

完成装机与防护验证后，检查光条、标定双光平面、拍空盘并标定转轴。建议首次按 0.5° 保留 BMP 原图。数据格式还支持 PNG、分角度 CSV 和整圈 NPZ 双精度截面。截面模式须先完成标定，不保留原图。只有收齐整圈且下位机返回 DONE 才发布 scan.csv。

## F 版控制板与 E6

[裸板打样](hardware/RevF_精简版/01_裸板下单/Gerber_Opto3D_RevF.zip) · [嘉立创EDA 工程](hardware/RevF_精简版/工程/Opto3D_Switch_F.epro2) · [备料表](hardware/RevF_精简版/02_备料与手焊/Opto3D_RevF_BOM.xlsx) · [手焊定位](hardware/RevF_精简版/02_备料与手焊/F_手焊定位.html)

底板共 40 件，复用 U5 的两路空闲缓冲器控制激光选通，U2 驱动两路 5 V 模组，PB14 读取共用低有效故障信号。保留机械开关、继电器、输入保护及分路保护，沿用 E1 的外部连接位置。新电路需先在假负载上验证，确认电流、温升、开关延时和互锁。电脑 USB 必须隔断 VBUS。

## E6 算法与测量程序

- 选中结果区的“截面复核”，离线查看原始高度、正交截面和回波对照。可测两点高差、量平底凹区深度、导出 CSV。未知高度保持为空。旧报告可以用 `python scripts/inspect_sections.py "结果目录"` 另存页面。
- 保留无法判定的多重回波，额外比较去掉这些观测后的三法体积和覆盖变化。结果保存在 `echo_sensitivity`。主值不替换，测量仍需复核。
- 新记录在取帧、存档和复算环节检查帧号、工位和文件完整性。配套 E6 固件会核对整圈到位应答和 14400 个指令脉冲。选择“联调 → 停机记录”读取最近动作。控制器无法直接测得同步带后方的实际台面角度。
- 对相同三件 720 工位的合成回放交替测试八轮。CPU 合计中位时间 2.910 → 1.880 s，CUDA 与 CPU 协同 2.179 → 1.524 s。三法读数与 E5 一致。计时不包含相机、运动和文件导出。

### 计算和复核方式

- CPU 路径对整圈点云建立有界索引，减少双光核对、八近邻和表面采样的重复查询。遇到密集堆叠、等距歧义或超出索引范围的点，回交 SciPy。
- 网格法在独立网格上逐面累加有向四面体，省去整套顶点与三角面数组。保留原有显式封闭曲面接口作为对照。
- 重复回波按连通区域和高差方向分别核对。工件内部连续缺测保持未知，另给出面积和定位。

- 图像端将双光差分、5 × 5 平滑和全幅直方图合并为多核分带计算。使用连续像素段去噪，复用稀疏的 Steger 导数。首次启用前与本机 OpenCV 校核。保留原始提取接口和标定阈值。
- 点云端用 CUDA 处理跨通道匹配、八邻点距离以及高度场、分层与网格积分的邻点查询。距离使用双精度，等距歧义和搜索范围不足时交回 CPU。无兼容显卡时自动使用 CPU。每份 report.json 的 compute 记录实际执行方式。
- 新增前后半圈复核和局部高差定位。只对同一图像另有直接回波、另一光束及另一半圈都支持的密集重复层做筛除。保留近零底面证据，不补平缺测、盲孔或通孔。遇到歧义保留候选点并提示复核。
- E6 不套用旧版补偿系数。旧图像可重新提取和三角化，旧三维截面可复算融合与积分。所有模拟数据均不能当作实测成绩。

## 先跑一次完整离线示例

在仓库根目录运行。示例读取真实相机标定和 V3.5 安装参数，不打开相机、串口或激光。

```powershell
$py = 'D:\anaconda\anaco\envs\yolov8\python.exe'
& $py scripts/workstation.py --offline
& $py scripts/run_volume.py --synthetic B_pockets --step 0.5 --output data/results/pockets.json
```

可选目标有 A_cylinder、A_cube、A_cone、B_pockets、B_through、C_freeform、X02_HoleSlotGauge 和 X03_FreeformTest。后两件根据 V3.5 试块尺寸模拟光路遮挡。X03 含局部倒扣，不作为单高度场精度验收件。数值 JSON 同时保留 mm³ 和 cm³。height_mm3 是高度积分主值，slices_mm3 和 mesh_mm3 用于交叉检查。missing_fraction 表示测量域内未观测的格点比例，missing_bound_mm3 表示把这些格点从零到限高全部计入时的最大体积差。这个界限只覆盖缺测。spread_pct 表示三种估值的极差占主值的百分比。

## 实测数据入口

1. 在固定焦距、分辨率和相机安装状态下核查 [真实内参](config/calib_camera.yaml)。工作站通过“装机标定”一次采暗场、左光、右光三帧。旧版单路标定目录仍支持以下命令行流程，见[标定指南](docs/stage2_calibration_guide.md)。
2. 用相机坐标系的空盘点和多角度对应标志点拟合轴线及盘面。数据格式见[交接文档](PROJECT_HANDOFF.md)。
3. 输入角度、激光编号及开关图路径或单截面 CSV 的清单。下列命令需要本地真实输入，仓库没有随附实物双激光和转轴标定。

```powershell
& $py scripts/run_laser_plane_calib.py --laser-id laser_a
& $py scripts/run_laser_plane_calib.py --laser-id laser_b
& $py scripts/run_volume.py --fit-axis data/calibration/axis.npz --axis config/calib_axis.yaml
& $py scripts/run_volume.py --manifest data/raw/scan.csv --axis config/calib_axis.yaml --radius 90 --output data/results/volume.json
```

工作站保存带日期的扫描目录。复算会优先读取清单同级的 calibration 标定副本。命令行可以使用 `--calibration-dir` 明确指定标定集，使用 `--artifacts` 指定一个新目录保存高度图、数值网格、点云、摘要和报告。默认支持范围按角间距调整，显式指定 `--support 0.26` 可恢复固定支持半径。

## 机械补打资料存档

[下载 V3.5 已有 22 件专用补打包](cad/fixed_optics_v3_5_clean/16_完整工程ZIP/V35_已有22件_补打包.zip)

已打 01 全盘和旧 04 的 14 件时，请按 [V3.5 补打清单](cad/fixed_optics_v3_5_clean/补打包使用说明.md) 选择 02、03、04B、05–13、14A、14B，共 14 盘 81 件。不要重复打印 01、04、14 和备用立柱盘。需要两个试块时用 14 替代 14A。保持铝型材和光学坐标不变。

本轮按张大头 42ZDT48A 机身 48 mm、D 轴 22.5±0.5 mm 更新。与上一版相比，换用新版 **04B、06、09、11、14A**。X42S 尾板与插头需量实物，主轴座用 M5×35，电机用头高≤1.4 mm 的 M3×10。先锁法兰、撤出薄扳手，再落隔板。14 盘已用 Bambu Studio 的 A1 配置离线试切，预计 1.664 kg、50.4 h。

[电机实测试配表](cad/fixed_optics_v3_5_clean/10_关键尺寸参数表/V35_X42S_现场试配.html) · [A1 逐盘试切](cad/fixed_optics_v3_5_clean/08_打印排版3MF/V35_A1_试切配置与估算.csv) · [装配及验证手册](cad/fixed_optics_v3_5_clean/12_光学仿真与机械设计验证报告PDF/V35_光学仿真与机械设计验证报告.pdf)

[总 BOM](cad/fixed_optics_v3_5_clean/09_完整BOM采购清单/V35_BOM.csv) · [紧固件与工具要求](cad/fixed_optics_v3_5_clean/09_完整BOM采购清单/V35_紧固件逐处核算.csv) · [13 步装配说明](cad/fixed_optics_v3_5_clean/11_装配说明/V35_装配与调试说明.md) · [离线三维工作台](cad/fixed_optics_v3_5_clean/14_整机交互三维预览HTML/V35_Assembly_Animation.html)

## 测试与复核

```powershell
$py = 'D:\anaconda\anaco\envs\yolov8\python.exe'
& $py -B scripts/verify_offline.py --legacy --evidence data/results/e6_pytest
& $py -B firmware/bluepill/check_host.py --coverage
& $py -B firmware/bluepill/verify_image.py firmware/bluepill/Opto3D_E6_USB_NoSerial.hex
& $py -B scripts/workstation.py --acceptance --workspace data/results/e6_checks
& $py -B scripts/workstation.py --virtual-test --workspace data/results/e6_checks
& $py -B scripts/workstation.py --contest-test --workspace data/results/e6_checks
& $py -B scripts/verify_saved_frames.py
& $py -B scripts/verify_specimens.py
& $py -B scripts/verify_depth_transfer.py --out data/results/e6_depth.json
& $py -B scripts/verify_generalization.py --out data/results/e6_independent
& $py -B scripts/verify_e3_matrix.py --include-bmp --out data/results/e6_controller
& $py -B scripts/verify_e5_quality.py --samples dist/E5/三件回放 --images --out data/results/e6_quality
& $py -B scripts/verify_e4_backends.py --samples dist/E5/三件回放 --out data/results/e6_parity.json
& $py -B scripts/benchmark_e6.py --cycles 8 --out data/results/e6_paired
& $py scripts/benchmark_steger.py --output data/results/steger.json
& $py scripts/benchmark_steger.py --baseline d808ba6 --output data/results/steger_before_e1.json
& $py scripts/verify_image_scan.py --case B_pockets --output data/results/image_check.json
& $py scripts/verify_station_loop.py --reverse --format npz --output data/results/loop_check.json
& $py tests/test_stage4_5_volume_pipeline.py
```

上述离线命令不操作相机、激光或电机。E6 的同机对照依赖本机保留的 E5 源码包和三件回放。完整 BMP 复验会临时写入约 10 GB 数据。附带的五组照片基准需要原始图像和本地 Git 历史。以下命令另用于机械验证，其中实时 COM 测试需要独立环境和授权。

```powershell
$sw = 'D:\anaconda\anaconda3\python.exe'
& $sw -m pytest tests/test_solidworks_parametric.py -v -rs
& $sw cad/fixed_optics_v3_5_clean/scripts/audit_print.py
& $sw cad/fixed_optics_v3_5_clean/scripts/release_audit.py --check-only
```

- 核心软件依赖见 requirements.txt，桌面端见 requirements-desktop.txt，光学研究脚本另需 matplotlib。主机状态机测试需要 GCC。固件用 STM32CubeF1 1.8.7 与 arm-none-eabi-gcc，通过 `firmware/bluepill/build.py` 构建。源码可分别运行 `scripts/build_optics.py` 和 `scripts/build_cuda.py` 构建图像库及 PTX。装有 GCC、NVRTC 和 PyInstaller 6 的 Windows 环境可运行 `scripts/build_workstation.py --dist 新目录`，输出会自动做一次离线自测。使用 `scripts/package_e5.py` 生成独立应用、源码或虚拟样例包。
- CAD 自动化使用安装 pywin32 的独立环境及 SolidWorks 2024。直接对全体 tests 运行 pytest 会尝试枚举相机并可能抓帧。只做离线回归请使用 verify_offline.py。CAD 实时测试会新建和回读临时测试件。
- 速度对比需要本机 data/raw 下五组开关图和 Git 历史 948cb81。单元测试和合成体积示例无需这些图像。原始标定图、运行数据和大部分 STEP、ZIP 按仓库原规则留在本机。
- [E6 复核结果](docs/validation/e6/README.md) · [E5 复核结果](docs/validation/e5/README.md) · [E4 工况对照](docs/validation/e4/逐轮验收.csv) · [E3 工况对照](docs/validation/e3/逐轮验收.csv) · [E2 对照基线](docs/validation/e3/e2_regular.json) · [历次验收原始数值](docs/validation) · [当前交接与验收边界](PROJECT_HANDOFF.md) · [开发历史](docs/AGENT_HISTORY.md)
