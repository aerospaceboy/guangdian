# Opto3D · 光电设计竞赛赛题二

固定单相机、双线激光和旋转载物台的离线体积测量项目。当前机械基准为 [V3.5](cad/fixed_optics_v3_5_clean/README.md)。现有实拍数据支持相机内参和单激光中心线提取。双光平面、回转轴和体积链路已通过离线合成验证，整机测量精度和用时仍待实测。

## 先跑一次完整离线示例

在仓库根目录运行。示例读取真实相机标定和 V3.5 安装参数，不打开相机、串口或激光。

```powershell
$py = 'D:\anaconda\anaco\envs\yolov8\python.exe'
& $py scripts/run_volume.py --synthetic B_pockets --output data/results/pockets.json
```

可选目标有 A_cylinder、A_cube、A_cone、B_pockets、C_freeform。输出单位为 mm³。height_mm3 是高度积分主值，slices_mm3 和 mesh_mm3 用于交叉检查。missing_fraction 表示测量域内未观测的格点比例，missing_bound_mm3 表示把这些格点从零到限高全部计入时的最大体积差。这个界限只覆盖缺测。spread_pct 表示三种估值的极差占主值的百分比。

## 实测数据入口

1. 在固定焦距、分辨率和相机安装状态下核查 [真实内参](config/calib_camera.yaml)。按[标定指南](docs/stage2_calibration_guide.md)分别采集 laser_a、laser_b 的多姿态开关图。
2. 用相机坐标系的空盘点和多角度对应标志点拟合轴线及盘面。数据格式见[交接文档](PROJECT_HANDOFF.md)。
3. 输入角度、激光编号及开关图路径或单截面 CSV 的清单。下列命令需要本地真实输入，仓库没有随附实物双激光和转轴标定。

```powershell
& $py scripts/run_laser_plane_calib.py --laser-id laser_a
& $py scripts/run_laser_plane_calib.py --laser-id laser_b
& $py scripts/run_volume.py --fit-axis data/calibration/axis.npz --axis config/calib_axis.yaml
& $py scripts/run_volume.py --manifest data/raw/scan.csv --axis config/calib_axis.yaml --radius 90 --output data/results/volume.json
```

## 机械补打

沿用 01 和旧 04 的 14 件。使用 [04B 补丁盘](cad/fixed_optics_v3_5_clean/08_打印排版3MF/04B_V35_15mmAF_Patch.3mf) 和配套新版 [02 台面](cad/fixed_optics_v3_5_clean/08_打印排版3MF/02_V35_Turntable_MatteBlack.3mf)。[14 盘](cad/fixed_optics_v3_5_clean/08_打印排版3MF/14_V35_Wiring_Safety_Specimens.3mf) 已更新校验试件。装配前核对[紧固件与间隙](cad/fixed_optics_v3_5_clean/11_装配说明/V35_装配与调试说明.md)。新打整套时使用新版 04，不重复打印 04B。

## 测试与复核

```powershell
$cases = Get-ChildItem -File tests/test_*.py | ForEach-Object { $_.FullName }
& $py -m pytest @cases -v -rs
& $py scripts/benchmark_steger.py --output data/results/steger.json
& $py tests/test_stage4_5_volume_pipeline.py
$sw = 'D:\anaconda\anaconda3\python.exe'
& $sw -m pytest tests/test_solidworks_parametric.py -v -rs
& $sw cad/fixed_optics_v3_5_clean/scripts/audit_print.py
```

- 核心软件依赖见 requirements.txt，光学研究脚本另需 matplotlib。CAD 自动化使用安装 pywin32 的独立环境及 SolidWorks 2024。全量测试中的抓帧项会在枚举到相机时尝试打开设备。CAD 实时测试会新建和回读临时测试件。
- 速度对比需要本机 data/raw 下五组开关图和 Git 历史 948cb81。单元测试和合成体积示例无需这些图像。原始标定图、运行数据和大部分 STEP、ZIP 按仓库原规则留在本机。
- [验收原始数值](docs/validation) · [当前交接与验收边界](PROJECT_HANDOFF.md) · [开发历史](docs/AGENT_HISTORY.md)
