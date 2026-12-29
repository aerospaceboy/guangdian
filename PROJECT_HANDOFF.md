# Opto3D 项目交接快照（PROJECT_HANDOFF.md）

> **快照日期**：2026-12-29  
> **当前主分支**：`main`（远程仓库 `origin = https://github.com/aerospaceboy/guangdian.git`）  
> **当前技术栈基线**：机械 **V3.5（含 P03 定角选件）** · 控制板 **RevF 精简版** · 蓝板固件 **E6（实板当前仍为 E2 无序列号）** · 现场工作站 **E6** · 独立复核工具 **光测实验室 OptoLab 1.2（P1 + P2）**

---

## 1. 项目背景和最终目标

本项目面向**全国大学生光电设计竞赛赛题二**，采用**固定单工业相机 + 90° 正交双一字线激光 + 中央旋转载物台**的方案，实现非接触三维重建与物体体积自动测量。

- **竞赛参考约束（以最终赛区正式规则为准）**：
  - 被测物体外形范围：50–120 mm，体积范围：50–800 cm³，单一底面、无倒扣；
  - 竞赛效率要求：三件连续测量与换件总限时 **600 s**；
  - 整机物理上限：外廓 ≤ 500 × 500 × 500 mm，整机质量 ≤ 10 kg。
- **硬件架构定型**：
  - 工业相机：海康机器人 `MV-CS016-10UC`（1440×1080）+ `4.0 mm F1.8` 定焦镜头（实拍标定等效焦距 `4.196 mm`，重投影 RMS `0.103114 px`）；
  - 双路一字线激光器（650 nm 5 V 模组）+ 张大头 `42ZDT48A + X42S` 闭环步进电机（`Emm_V5.0` 协议，200 步 16 细分，72/16 减速，0.25°/0.5°/1° 对应 10/20/40 脉冲）；
  - 控制核心：可插拔 `STM32F103C8T6` 最小系统板（Blue Pill）+ 自研 `RevF` 精简控制底板（USB CDC 与上位机通信，USART2 驱动电机，硬件互斥激光选通与 `PB14` 故障检测）。
- **最终目标**：完成整机装配接线、安全互锁与上电验证、实物双光平面与回转轴标定、三类标准件（规则体 / 孔槽 / 自由曲面）排水真值误差对标与三件 600 s 全流程实机验收。

---

## 2. 当前整体架构

系统分为五大相对独立、边界清晰的工程子系统：

1. **现场采集与测量工作站（`src/opto3d/` + `scripts/workstation.py`，版本 E6）**：
   - 负责真实/虚拟相机取帧、STM32 控制器 USB CDC 通信、双光平面与转轴标定、整圈扫描（原图 BMP/PNG 或双精度 NPZ 截面）、混合加速三维重建（CPU AVX2 + CUDA PTX，支持纯 CPU 退回）、三法体积交叉校验（高度场主值 `height_mm3` + 极坐标分层 `slices_mm3` + 独立封闭网格 `mesh_mm3`）、交互式“截面复核.html”与中文 PDF 报告导出。
   - 遵循**安全默认待机**原则：启动后不自动开相机、不发运动或开光指令；未收齐整圈或控制器未返回 `DONE` 时绝不发布 `scan.csv` 和 `report.json`。
2. **光测实验室（`optolab/`，版本 1.2）**：
   - 与 E6 工作站完全解耦的只读分析、复测与精度实验桌面端（PyQt5），不连接相机、串口、激光、电机或下载器。
   - 提供六大模块：复测统计（按独立首测去重）、高度对照（刚性配准 + 新增可见/缺测热图 + 离线 Three.js 三维复核页）、精度复算（E6 基线 / P1 曲线端点 + 径向面积加权积分 / P2 双光轮廓边界与平边轮廓修正）、光条诊断（曝光与饱和分析）、E6 停机记录解析、`双光扫描实验台.html` 离线三维交互演示。
   - 实验结果独立导出，**不回写** E6 原始数据、比赛记录或补偿配置。
3. **STM32F103 下位机固件（`firmware/bluepill/`，最新镜像 E6）**：
   - `Opto3D_E6_USB_NoSerial.hex`（19,728 字节，无 USB 序列号描述符以规避 Windows 驱动兼容问题），兼容 `OP3D-D` / `OP3D-E2` 握手与 `LSTAT?` 的 E5 应答，支持 `BOARD?`、`ECHO`、`MOTOR?`、`JOG`、`POSE`、`DIAG?`、DTR 断开安全中止、`PB14` 故障锁存及驱动稳定后二次到位/供电复查。
   - 配套纯 C 主机状态机与协议回归测试（`check_host.py --coverage`，覆盖率 100%）。
4. **控制底板硬件（`hardware/RevF_精简版/`）**：
   - 从旧 E 版 47 件精简至 **40 件**（28 贴片 + 12 手焊），复用 `U5`（74AHCT125）实现硬件级激光互斥选通，`U2`（AP2152A）驱动两路 5 V 模组并将共用低有效故障脚接至 `PB14`。保留机械总开关、继电器、输入/分路保护及 E1 安装孔位与接插件布局。
   - 历史迭代板（RevA–RevE1）保留在 `hardware/` 归档目录中，实际打样以 **RevF 精简版** 为准（见第 9 节当前 PCB 文件同步风险）。
5. **机械结构与光学模型（`cad/fixed_optics_v3_5_clean/`）**：
   - 唯一主版本为 **V3.5**（适配张大头 42ZDT48A + X42S）：相机 `(0, -200, 315) mm` 横装、俯角 `51.892°`，双激光 `(±82.0244, -82.0244, 326) mm`、俯角 `66.438°`，3 根 `2020×466 mm` 铝型材（端面攻 M6），外廓 `343 × 387 × 494 mm`，预算质量 `6.319 kg`。
   - 零 CNC 3D 打印主体 + 市售标准件；另有 `18_P03定角/` 选件，可在不废弃已打印 `01` 盘的前提下用 6 片定角盖固定相机与双激光俯仰角（或选打一体定角叉）。

---

## 3. 核心目录、模块和文件的作用

| 路径 | 作用说明 |
|---|---|
| `src/opto3d/camera/` | 海康 MVS SDK 封装、安全抓帧与虚拟相机接口 |
| `src/opto3d/laser/` | 激光开关差分、Steger `all_ridge` 中心线提取及可选原生 C/AVX2 加速（`_native.py`） |
| `src/opto3d/calibration/` | 相机内参标定、独立双光平面拟合（姿态均衡与留组验证）、回转轴与基准盘面拟合 |
| `src/opto3d/motion/` | 张大头 `Emm_V5.0` 串口直连协议与 Mock（不用于占用控制板串口） |
| `src/opto3d/reconstruction/` | 双光反旋融合（`fusion.py`，含 `_FrameLayout` 帧边界保活）、多重回波抑制（`multipath.py`）、通道一致性（`agreement.py`）与重复性复核（`repeatability.py`） |
| `src/opto3d/volume/` | 高度场主积分（`heightmap.py`）、极坐标分层积分、封闭网格逐面四面体积分（`mesh_volume.py`）与管线入口（`pipeline.py`） |
| `src/opto3d/scanning/` | 现场设备控制（`devices.py`）、扫描采集、回放与报告评估（`analysis.py`） |
| `src/opto3d/station/` | 虚拟整机、转台五标记靶测角、比赛计时、标准件独立补偿与点云/截面报告 |
| `src/opto3d/desktop/` | E6 中文桌面工作站 UI |
| `src/opto3d/utils/` | 中文路径无损图像读写（`image_io.py`）、CUDA/CPU 空间索引内核（`metric_kernel.py`） |
| `native/` | 可选 C/CUDA 原生加速源码（`echo.c`、`metrics.c` 等） |
| `optolab/` | 光测实验室 1.2 独立程序：`contour.py`（P2 轮廓与平边修正）、`polar.py`（P1 径向面积加权与网格切分）、`endpoints.py`（曲线端点）、`precision.py`（E6/P1/P2 调度与拒判）、`alignment.py`（刚性配准）、`catalog.py`（复测索引）、`signals.py`（光条诊断）、`validate_features.py` / `benchmark_replay.py`（95 组验证与 6 组配对基准）、`optics/`（Three.js 离线页面）、`tests/`（124 项单元测试） |
| `firmware/bluepill/` | STM32F103 固件源码（`main.c`、`controller.h`、`sequence.h`）、编译脚本（`build.py`）、主机覆盖率测试（`check_host.py`）、镜像校验（`verify_image.py`）及已编译 HEX |
| `scripts/` | 53 个入口、构建、打包与离线验证脚本（`workstation.py`、`run_volume.py`、`verify_offline.py`、`build_optics.py`、`build_cuda.py`、`check_hidden_floor.py` 等） |
| `tests/` | 主工程测试套件（软件离线 501 项 + `test_v35_release.py` 5 项 + `test_rev_f_board.py` 4 项 + 需硬件/SW 的 `test_camera_sdk_probe.py` / `test_solidworks_parametric.py`） |
| `config/` | 实拍相机内参 `calib_camera.yaml`（RMS `0.103114 px`）及系统配置 |
| `cad/fixed_optics_v3_5_clean/` | V3.5 唯一机械主目录（含 14 盘 3MF 补打包、装配说明、BOM、SolidWorks 模型与 `18_P03定角/` 定角选件） |
| `hardware/RevF_精简版/` | F 版精简控制底板完整设计、Gerber、BOM、CPL、手焊定位与核验记录 |
| `docs/` | 操作指南（`E1`–`E6_QUICKSTART.md`、`OptoLab_使用指南.md`）、`AGENT_HISTORY.md` 及分层验证数据（`validation/e2`–`e6`、`lab1`–`lab1_2`、`station`） |
| `dist/` & `build/` | 本地构建与打包产物（已被 `.gitignore` 排除，不纳入 Git 跟踪） |

---

## 4. 此前各阶段已经完成的内容

1. **阶段一与阶段二（Agent 1）**：打通海康 `MV-CS016-10UC` 真机采集（`1440×1080 @ 98.17 FPS` 零丢帧）、无损中文路径读写、650 nm 单激光差分 + Steger 提取、SolidWorks 2024 COM 建模框架、相机与激光平面标定及单截面三角化。
2. **4 mm 镜头重构与 V3.0–V3.5 机械定型（Agent 2 及后续机械轮次）**：
   - 基于实购 `4.0 mm` 镜头完成光学联合优化与真实 21 张棋盘格标定（`config/calib_camera.yaml`，RMS `0.103114 px`）；
   - 演进 V3.0 → V3.1 → V3.2 → V3.3（零 CNC 全 3D 打印）→ **V3.5**（适配张大头 `42ZDT48A + X42S`），SolidWorks 2024 SP5 全量验证 `ROTOR_R (19) / internal (342) / full (478) / check_R (479)` 全部 0 干涉、0 特征错误、105 份 STL 闭合、109 份 STEP 有效、950 条采样光路 0 遮挡；
   - 完成已有 22 件库存专用 14 盘 81 件补打包（A1 0.4 mm PLA 离线试切估算 `1.664 kg / 50.4 h`），用户已确认主体结构零件打印完成。
3. **软件 E1–E4 迭代与裸板验证**：完成中文工作站原型、虚拟整机、NPZ 截面格式、CPU AVX2 与 CUDA PTX 混合加速、前后半圈与多重回波复核，并完成本机蓝板原固件备份、无序列号 USB 兼容固件烧录（`Opto3D_E2_USB_NoSerial.hex`）与 COM4 裸板回环。

---

## 5. 本轮（领先 `origin/main` 及工作区）新增完成的内容

自远端 `origin/main`（`4a2c333`）以来的未推送提交与当前工作区新增成果完整汇总如下：

1. **F 版精简控制底板（提交 `0712fe3` + 工作区本地修订）**：
   - 单板器件从 47 件精简至 40 件，采用 `74AHCT125` 硬件互斥选通 + `AP2152A` 双路 5 V 驱动 + `PB14` 共用低有效故障检测；完成嘉立创 EDA 原理图/PCB、Gerber、BOM/CPL 与独立铜层核验（154 焊盘 / 32 过孔 / 28 网络）。
   - 工作区另含用户在嘉立创 EDA 中对 `Opto3D_F.epcb2` 的丝印/图样微调（新增“半截的诗”及两处图样）及新导出的 `pcb/Gerber_Opto3D_F.zip`（**尚未同步更新 `SHA256SUMS.txt` 与下单包，详见第 9 节**）。
2. **E5 与 E6 工作站及蓝板固件升级（提交 `5a5e1ee`、`ec7b041`）**：
   - E5/E6 固件接入 `PB14` 故障锁存、待机 `DIAG?` 查询、USB DTR 关闭安全中止、驱动稳定后二次到位核验与 14,400 脉冲复查；主机 C 状态机覆盖率达 100%。
   - 算法新增双精度有界空间索引、逐面四面体网格积分、多重回波敏感性对照（`echo_sensitivity`）、凹区定位与离线交互“截面复核.html”；三件 720 工位合成回放中位耗时 CPU 从 `2.910 s → 1.880 s`，CUDA 协同从 `2.179 s → 1.524 s`。
3. **光测实验室 OptoLab 1.0 → 1.1 → 1.2（提交 `f74c6c8` + 当前工作区未提交代码）**：
   - **1.0**：建立独立 `optolab` 桌面端，包含复测统计、刚性高度对照与三维复核页、P1 曲线端点与径向积分复算、光条诊断、停机记录及 Three.js `双光扫描实验台.html`。
   - **1.1（工作区）**：在 `src/opto3d/reconstruction/fusion.py` 中新增 `_FrameLayout` 帧边界追踪，在多重回波剔除（`multipath.py`）、跨通道过滤与离群点剔除时同步更新帧边界，使 `optolab/polar.py` 径向复核直接复用已筛选点云并按穿过的高度格分段加权；六组配对基准在 RTX 4060 Laptop GPU 上复算中位总耗时由 **`17.144 s` 降至 `8.338 s`（降幅 51.4%）**，误差基本一致（`~0.06979%`）。
   - **1.2（工作区）**：新增 `optolab/contour.py`（**P2 双光轮廓与平边轮廓修正**）与 `optolab/validate_features.py`、`scripts/check_hidden_floor.py`。95 组离线复核（独立成像 15 + 留出 8 + 几何扰动 64 + 遮挡压力 8）平均绝对相对误差由 P1 的 `0.08839%` 降至 `0.06624%`（69 改善 / 21 持平 / 5 变差，6 组触发复核）；新增“同图异体积”遮挡反例（Ø15×32 mm 盲孔 vs Ø15×70 mm 通孔，1,440 对亮场逐像素一致但真值相差 `6.71515 cm³`），明确论证“未观测到孔底时不可当作通孔”。
4. **V3.5 P03 光学定角叉选件（工作区 `cad/fixed_optics_v3_5_clean/18_P03定角/`）**：
   - 新增一体定角叉（`01F`）与旧叉复用 6 片定角盖（`01T` 试装 2 片 + `01R` 补齐 4 片 / `01K` 全套 6 片），无需废弃已打印 `01` 盘，完成 SolidWorks 装配无干涉校验、工具量杆校验、950 光路无遮挡与 A1 试切数据。
5. **本轮交接整理与实测回归**：
   - 完整实跑 `optolab/tests`、主程序离线回归、`test_v35_release.py`、蓝板主机测试与镜像校验、`test_rev_f_board.py`，暴露并定位了 RevF PCB 哈希漂移与新增图样层归属问题；
   - 重写 `PROJECT_HANDOFF.md` 快照、追加 `docs/AGENT_HISTORY.md`，并将全量最新代码、文档与资产统一提交推送至 `origin/main`。

---

## 6. 本轮工作区新增或修改的关键文件及其作用

### 核心代码与测试修改
- `src/opto3d/reconstruction/fusion.py`：新增 `_FrameLayout` 帧边界结构及 `fuse(..., on_profiles=...)` 回调，在滤波剔除时无拷贝同步维护各通道各角度帧切片，供 OptoLab 1.1/1.2 复用。
- `src/opto3d/reconstruction/multipath.py`、`src/opto3d/scanning/analysis.py`：透传 `on_removed` / `on_profiles` 回调，保持 E6 主值与原接口完全兼容。
- `optolab/contour.py`（新增）：实现 P2 径向边界节距修正、平边外轮廓面积修正、外部盘面稀疏正噪声（5×5 邻域 ≥21 个实测零值且 ≤0.15 mm）处理及严格的缺测/偏离拒判门槛。
- `optolab/polar.py`、`optolab/precision.py`、`optolab/experiments.py`、`optolab/reports.py`、`optolab/window.py`、`optolab/__init__.py`、`optolab/build_app.py`、`optolab/release.py`、`optolab/smoke.py`、`optolab/verify_io.py`、`optolab/verify_source.py`：升级至 `VERSION = "1.2"`，接入帧复用径向分段积分、P2 轮廓复核、5 项独立孔槽/遮挡成像演练及 `Lab1.2` 打包与报告字段。
- `optolab/benchmark_replay.py`、`optolab/validate_features.py`（新增）：6 组径向复算耗时配对基准与 95 组特征/遮挡验证脚本。
- `optolab/tests/test_contour.py`、`optolab/tests/test_radial_replay.py`（新增）：覆盖 P2 轮廓、跨格分段、缺测拒判、角点、反向射线、多级筛选的单元测试。
- `scripts/check_hidden_floor.py`（新增）与 `scripts/verify_generalization.py`（修改）：新增同图异体积反例验证脚本，支持可调增益与噪声渲染。
- `启动光测实验室.cmd`：更新默认启动优先级指向 `dist/Lab1.2/OptoLab/OptoLab.exe`。

### 机械、硬件与文档资料
- `cad/fixed_optics_v3_5_clean/18_P03定角/` 及 `scripts/p03_*.py`、`cad/fixed_optics_v3_5_clean/README.md`：P03 定角叉与旧叉定角盖选件全套 3MF/STL/STEP/SLDASM/HTML/PDF 与脚本。
- `docs/validation/lab1_1/`、`docs/validation/lab1_2/`、`docs/OptoLab_使用指南.md`、`optolab/README.md`：Lab 1.1/1.2 验证记录、交互误差图表及使用/构建文档。
- `hardware/RevF_精简版/工程/Opto3D_Switch_F/{Opto3D_Switch_F.eprj3, pcb/Opto3D_F.epcb2}`、`pcb/Gerber_Opto3D_F.zip`：本地 EasyEDA 修订工程与导出 Gerber（待与下单包核对同步）。
- `hardware/` 下历史板卡归档（RevA–RevE1、装配参考）及 `docs/E1_QUICKSTART.md`、`docs/V35_E版*`、`docs/validation/{e2,station}/`：纳入仓库归档以保持工作区干净与历史可追溯。
- `PROJECT_HANDOFF.md`、`README.md`、`docs/AGENT_HISTORY.md`：同步最新状态快照与交接历史。

---

## 7. 当前已验证正常运行的功能

### A. 实测验证通过（含真实硬件数据）
- 海康 `MV-CS016-10UC` 采集、无损中文路径读写及 21 张实拍棋盘格相机内参标定（`config/calib_camera.yaml`，1440×1080，RMS `0.103114 px`）。
- 5 组实拍 650 nm 激光开关图的 Steger `all_ridge` 中心线提取与原生加速逐点一致校验。
- 本机 STM32F103 蓝板原固件备份、`Opto3D_E2_USB_NoSerial.hex` 刷写及 COM4 无负载裸板回环通信。

### B. 离线 / 合成验证通过（本轮 2026-12-29 实跑确认，无实机硬件接入）
- **OptoLab 1.2 单元测试**：`optolab/tests` **124 passed**（12.28 s）。
- **主程序离线软件回归**：`scripts/verify_offline.py --software-only` **500 passed, 1 skipped**（85.13 s；跳过 1 项因本机未装 Poppler）。
- **V3.5 机械交付检查**：`tests/test_v35_release.py` **5 passed**（8.46 s）。
- **蓝板 E6 固件主机状态机与镜像检验**：`firmware/bluepill/check_host.py --coverage` 全部通过（`controller.h` 200/200 行、246/246 分支 100%，`sequence.h` 75/75 行、91/91 分支 100%）；`verify_image.py` 校验 `Opto3D_E6_USB_NoSerial.hex`（19,728 B，`usb_serial_index=0`）通过。
- **既有离线精度与速度基准（历史验证记录）**：
  - E6 虚拟三件、17 组完整模拟流程、25 组独立成像、5 组 X02 摆位复核（`docs/validation/e6/`）；
  - OptoLab 1.1 6 组配对耗时（`17.144 s → 8.338 s`）与 OptoLab 1.2 95 组特征复核（`0.08839% → 0.06624%`）及 2,160 张 PNG 归档读写检验（`docs/validation/lab1_1/`、`docs/validation/lab1_2/`）。

> **严正说明**：上述 B 项均未接入真实相机、激光、电机、底板或实物标定件，**不可**据此推定实机测量精度或现场总耗时。

---

## 8. 当前编译、启动、运行和测试命令

所有命令均在仓库根目录 `f:\光电设计大赛` 下通过 PowerShell 执行。固定软件 Python 环境为 `D:\anaconda\anaco\envs\yolov8\python.exe`，SolidWorks COM 独立环境为 `D:\anaconda\anaconda3\python.exe`。

### 启动程序
```powershell
$py = 'D:\anaconda\anaco\envs\yolov8\python.exe'

# 1. 启动 E6 虚拟整机（无需硬件）
& $py -B scripts/workstation.py --virtual

# 2. 启动 E6 离线演示 / 现场工作站
& $py -B scripts/workstation.py --offline
& $py -B scripts/workstation.py

# 3. 启动光测实验室 1.2（源码方式；便携版可直接双击 启动光测实验室.cmd）
& $py -B -m optolab
```

### 可选原生加速、固件与独立打包构建
```powershell
$py = 'D:\anaconda\anaco\envs\yolov8\python.exe'

# 可选：构建 CPU AVX2 图像库（需 GCC）与 CUDA 点云 PTX（需 NVRTC），不构建则自动退回 CPU/OpenCV
& $py -B scripts/build_optics.py
& $py -B scripts/build_cuda.py

# 可选：构建 STM32F103 固件（需 STM32CubeF1 1.8.7 + arm-none-eabi-gcc）
& $py -B firmware/bluepill/build.py

# 可选：打包 E6 工作站 / OptoLab 1.2（需 PyInstaller 6）
& $py -B scripts/build_workstation.py --dist dist/E6_new
& $py -B -m optolab.build_app
```

### 离线测试与回归命令（推荐每次改动后必跑）
```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:QT_QPA_PLATFORM = 'offscreen'
$py = 'D:\anaconda\anaco\envs\yolov8\python.exe'

# 1. OptoLab 1.2 单元测试（124 项）
& $py -B -m pytest optolab/tests -q

# 2. 主程序离线软件回归（500+ 项，自动排除实机相机/SW/CAD/PCB）
& $py -B scripts/verify_offline.py --software-only

# 3. 蓝板固件主机状态机覆盖率 + E6 HEX 镜像校验（需 GCC）
& $py -B firmware/bluepill/check_host.py --coverage
& $py -B firmware/bluepill/verify_image.py firmware/bluepill/Opto3D_E6_USB_NoSerial.hex

# 4. V3.5 机械交付检查（5 项）与 RevF PCB 生产包校验（4 项）
& $py -B -m pytest tests/test_v35_release.py -q
& $py -B -m pytest tests/test_rev_f_board.py -q

# 5. 合成体积快速演练 & 同图异体积反例核验
& $py -B scripts/run_volume.py --synthetic B_pockets --step 0.5 --output data/results/pockets.json
& $py -B scripts/check_hidden_floor.py --out build/feature-run/hidden_floor.json
```
*(注意：运行完离屏测试后，若在同一 PowerShell 窗口启动图形界面，请先执行 `Remove-Item Env:QT_QPA_PLATFORM`。禁止直接对整个根目录裸跑 `pytest`，否则会尝试枚举海康相机并调用 SolidWorks COM。)*

---

## 9. 当前仍存在的问题、Bug 和风险

1. **【当前测试失败项】RevF PCB 工程与下单归档哈希不一致（`tests/test_rev_f_board.py` 1 失败 / 3 通过）**：
   - `test_manifest_and_order_archive` 失败，原因是 `hardware/RevF_精简版/工程/Opto3D_Switch_F/Opto3D_Switch_F.eprj3` 和 `pcb/Opto3D_F.epcb2` 在嘉立创 EDA 中被本地编辑保存（修改了 `updateTime`、微调了 `"调试 SWD →"` 位置，并新增了文字 `"半截的诗"` 与两处 `IMAGE` 图样），同时在根目录生成了 `pcb/Gerber_Opto3D_F.zip`，但**尚未同步更新** `hardware/RevF_精简版/01_裸板下单/Gerber_Opto3D_RevF.zip`、`Opto3D_Switch_F.epro2` 与 `SHA256SUMS.txt`。
   - **电气安全风险提醒**：`Opto3D_F.epcb2` 中新增的两处 `IMAGE` 和文字 `"半截的诗"` 的 `layerId` 为 **`1`（顶层铜皮层 TopLayer）** 而非 `3`（顶层丝印层 TopSilkLayer）！打样前必须在嘉立创 EDA 中核实是否误放在顶层走线层以及是否触发 DRC/电气间距风险！
2. **整机尚未完成物理装配、打样与上电联调**：
   - 机械主体打印完成但未装配接线；F 版控制板尚未下单打样与假负载测试；本机蓝板仍为 `E2_USB_NoSerial` 固件（尚未刷入 `E6`）；尚未执行真实电机运动、门联锁/急停硬件断光、双光切换时序和 `PB14` 过流锁存实测。
3. **缺少实机标定数据与独立真值验证**：
   - 仓库内尚无真实双光平面标定、真实回转轴与盘面标定、实机连续扫描数据、排水法/千分尺真值误差数据及三件 600 s 现场计时记录。
4. **光学与几何固有限制**：
   - `X03` 含局部倒扣，几何不可见体积约 `1.573 cm³`，无法仅靠顶面观测恢复；
   - 深盲孔与通孔存在“同图异体积”遮挡盲区（反例真值差 `6.715 cm³`），未观测到孔底时严禁按通孔处理。
5. **机械装配与运动开环风险**：
   - 扫描以步进脉冲推算角度，系统无法在扫描中实时感知同步带打滑、联轴滑移或失步（须靠装机前五标记靶测角复核）；
   - X42S 尾板实长与插头干涉余量、4 个联锁安装孔距、紧固件实长和遮光防护仍需到货后实物卡尺核对（详见 `cad/fixed_optics_v3_5_clean/17_未确认参数与风险清单/`）。
6. **环境与仓库工程细节**：
   - 本机未安装 Poppler，`tests/test_e2_reporting.py::test_pdf_print_scale` 被跳过（1 skipped）；
   - 根目录目前不存在 `AGENTS.md`（长期开发规则目前分散在本文件第 15 节与 `README.md` 中）；
   - 根目录无 `pytest.ini`，且 `hardware/` 下存在较多历史旧版压缩包（总计 ~134 MB）。

---

## 10. 本轮尝试过但没有成功的方案及失败原因

- **未直接“修绿” `test_rev_f_board.py`**：本轮检测到 `Opto3D_F.epcb2` 与 `SHA256SUMS.txt` 哈希不匹配后，检查 diff 发现是用户在嘉立创 EDA 中主动添加的个性化文字与图样（且置于 `layerId: 1` 顶层铜皮层），无法在脱离嘉立创 EDA DRC 检查的前提下擅自回滚用户编辑或盲目重算 `SHA256SUMS.txt` / 替换下单 Gerber，故如实保留现状并在文档中标红预警。
- **未推送至 `origin aerospaceboy` 分支**：检查 `git ls-remote --heads origin` 后确认远程仓库仅存在 `main` 分支，`aerospaceboy` 是 GitHub 仓库所有者账号名而非分支名，故按项目规定推送至 `origin main`。
- **算法层面确认无法突破物理遮挡边界**：在 OptoLab 1.2 中通过 `scripts/check_hidden_floor.py` 证实，当两束激光与相机均被孔口遮挡而未照到孔底时，不同孔深/通孔可产生逐像素完全一致的 1,440 对亮场图像，因此放弃了“通过先验假设自动猜孔底”的思路，改为严格保留缺测 `NaN` 并报告缺测体积上界。

---

## 11. 尚未完成的任务

- [ ] **RevF PCB 下单前最终核验**：在嘉立创 EDA 中核查 `Opto3D_F.epcb2` 新增图样/文字所在图层（TopLayer vs TopSilkLayer）并跑完 DRC，决定保留或回退后同步重新导出 `Gerber_Opto3D_RevF.zip`、`Opto3D_Switch_F.epro2` 与 `SHA256SUMS.txt`，使 `tests/test_rev_f_board.py` 4/4 全绿。
- [ ] **V3.5 机械试装与实物核查**：按 [电机试配表](cad/fixed_optics_v3_5_clean/10_关键尺寸参数表/V35_X42S_现场试配.html) 和 [未确认参数清单](cad/fixed_optics_v3_5_clean/17_未确认参数与风险清单/V35_未确认参数与风险清单.md) 实测电机尾板/插头、紧固件、联锁孔与 P03 定角盖（先打 `01T` 2 片试装），完成整机装配与走线。
- [ ] **F 版底板打样、焊接与假负载上电测试**：验证上电默认关断、互斥选通、消光延时、压降/温升、`PB14` 故障锁存、门联锁与急停独立断光，确认电脑 USB 已隔断 VBUS。
- [ ] **STM32 蓝板升级烧录至 E6**：烧录 `firmware/bluepill/Opto3D_E6_USB_NoSerial.hex`，验证 `BOARD?`、`LSTAT?`、`DIAG?`、`JOG`、`POSE` 与带载转动。
- [ ] **实机光学对准与全套真实标定**：固定焦距核验相机内参，完成真实双光平面标定、空盘与偏心平顶圆柱转轴标定、五标记靶转台闭合/往返/重复性测角。
- [ ] **标准件独立真值对标与 600 s 竞赛验收**：对已知真值（千分尺/排水法）的规则体、浅盲孔、窄槽、可见盘面通孔及喷砂自由曲面开展独立重复采集，分别评估 E6 与 OptoLab P1/P2 实测误差；完成 4 件拟合 + 2 件独立验证的标准件补偿门禁测试（如需）及三件全流程 600 s 实机计时。

---

## 12. 需要继续优化或重构的内容

1. **规范化 RevF PCB 发布流程**：合并根目录零散的 `pcb/Gerber_Opto3D_F.zip` 与 `hardware/RevF_精简版/01_裸板下单/Gerber_Opto3D_RevF.zip`，确保单一事实来源且哈希自洽。
2. **仓库瘦身与工程规范补齐**：
   - 在根目录新增 `AGENTS.md`（沉淀长期工程红线）和 `pytest.ini`（限制默认 `testpaths = tests`，隔离硬件/COM 用例）；
   - 后续如不再需要 RevA–RevE1 历史压缩包直接留存在 Git 主分支，可迁移至 GitHub Releases 资产以减少克隆体积。
3. **补齐本地验证环境**：安装 Poppler 解除 `tests/test_e2_reporting.py` 的 1 项跳过，使软件离线回归达到 501/501 无跳过。
4. **实机驱动下的算法参数校准**：待获取真实双光扫描原图与反光数据后，复核 E6 多重回波阈值、Steger 曝光门限以及 OptoLab 1.2 P2 的外缘/缺测拒判阈值在真实材料上的泛化表现。

---

## 13. 下一位 Agent 应优先完成的任务

1. **【P0 · 立即排查】解决 `tests/test_rev_f_board.py` 失败项与 PCB 铜皮层安全隐患**：
   - 向用户确认 `hardware/RevF_精简版/工程/Opto3D_Switch_F/pcb/Opto3D_F.epcb2` 中新增的 `"半截的诗"` 与两处 `IMAGE` 是否应改放到顶层丝印层（`layerId: 3`），以及是以 `pcb/Gerber_Opto3D_F.zip` 为新打样版重新同步 `hardware/RevF_精简版/` 与 `SHA256SUMS.txt`，还是恢复到原已核验的 `0712fe3` 下单版。
2. **【P1 · 装机即做】协助用户完成 V3.5 装机前尺寸核对、P03 定角盖 `01T` 试装与 F 版底板假负载上电检查**，并在确认安全后引导刷入 `Opto3D_E6_USB_NoSerial.hex`。
3. **【P1 · 上机即做】开展实机双光平面标定、回转轴标定与五标记靶转角复核**，首批采集务必按 `0.5°` 保留完整 BMP 原图与同圈标定副本，供 E6 与 OptoLab 1.2 同步验证。
4. **【P2 · 工程清理】在根目录建立 `AGENTS.md` 与 `pytest.ini`**，并在验证阶段引入真实标准件（含浅盲孔、窄槽、通孔）对比 E6 / P1 / P2 与独立真值的偏差。

---

## 14. 推荐的后续实施顺序

```text
1. 解决 RevF PCB 图层核查与哈希同步（确保打样文件零失误）
   ↓
2. 机械件试装 + P03(01T) 定角试配 + X42S 尾板/联锁孔实物核对
   ↓
3. RevF 底板打样焊接 → 假负载上电/互斥/消光/PB14 锁存/门联锁与急停测试（断 USB VBUS）
   ↓
4. 蓝板烧录 E6 固件 → 裸板回环 & DIAG? 验证 → 带载电机点动与五标记靶测角复核
   ↓
5. 固定相机焦距复核内参 → 实机双光平面标定 → 空盘与偏心圆柱转轴标定
   ↓
6. 规则体 + 孔槽件 + 自由曲面（保留 0.5° BMP 原图）实采 → 独立真值对比 E6 / P1 / P2
   ↓
7. 标准件独立补偿门禁评估（4 拟合 + 2 验证）→ 三件 600 s 竞赛全流程反复演练与封版
```

---

## 15. 开发过程中必须遵守的限制和注意事项

1. **严禁混淆模拟与实测**：合成示例、虚拟整机耗时、OptoLab 95 组离线误差仅用于算法开发与回归，**绝对禁止**将模拟参数作为实机标定使用，或将合成误差/网格体积当作实物真值。
2. **数据诚实与缺测红线**：未观测到的区域必须保持 `NaN`（导出留空，实测零高度写 `0`），严禁在体积积分中无依据补满缺测或将未照亮孔底的盲孔当作通孔；三维页面中的推断侧壁仅作示意，不能作为测量证据。
3. **E6 现场与 OptoLab 实验严格隔离**：OptoLab（P1/P2）只读 E6 数据并导出到独立新目录，禁止回写 E6 采集数据、比赛记录或补偿配置；任何算法/标定/曝光/步距变动后旧补偿系数自动失效，不得跨版本套用。
4. **硬件与激光安全红线**：
   - 软件启动默认待机，禁止开机自动开光、运动或自动烧录；
   - 电脑与控制板之间 USB **必须隔断 VBUS**；
   - 屏幕弹窗不能代替实体门联锁与硬件急停；串口超时严禁重发相对位移指令，防止双倍位移撞机；
   - 不要刷回旧版 `Opto3D_E2.hex`（仅使用 `*_USB_NoSerial.hex` 镜像）。
5. **坐标与数据约定**：
   - 全项目三维单位统一为 `mm`，角度为 `deg`，右手坐标系；中文路径一律通过 `image_io.py` 读写；
   - 整圈清单覆盖 `[0, 360)` 不重复录入 `360°`，相机系截面 CSV 禁止提前反旋转；
   - 标定未通过门槛（光平面 ≥5 独立位姿、内点率 ≥90%、RMSE ≤0.10 mm、留组 ≤0.20 mm；转轴 ≥6 角度、最大间隔 ≤90°、轨迹半径 ≥2 mm）时必须拒绝覆盖旧 YAML。
6. **机械与 CAD 操作约束**：
   - 当前唯一机械主目录为 `cad/fixed_optics_v3_5_clean/`，`V3.4` 本地资料不纳入交付；
   - 使用 SolidWorks COM 时仅操作空会话中新建或本项目打开的文档，保持退出时无残留打开文档；右激光尾线须沿内侧向后折下，禁止按左线镜像布线。
7. **Git 与测试约束**：
   - `dist/`、`build/`、`data/raw/`、`data/results/` 等大体积本机产物由 `.gitignore` 忽略，不提交入库；
   - 离线回归统一使用 `scripts/verify_offline.py --software-only` 和 `pytest optolab/tests`，禁止无条件全仓裸跑 `pytest`。

---

## 16. 当前 Git 分支、最新提交和远程仓库信息

- **本地与远端目标分支**：`main`（注：远程仓库仅存在 `main` 分支，`aerospaceboy` 为仓库所属账号名）
- **远程仓库地址**：`origin = https://github.com/aerospaceboy/guangdian.git`
- **本地留档标签**：`save/v35-e1-e4-20261227`、`save/v35-f-e5-20261227`
- **近期提交链（由旧到新）**：
  - `4a2c333` — `feat(e4): 加速双激光重建并加入多重回波复核与离线验收`（此前远端 `origin/main` 位置）
  - `0712fe3` — `feat(pcb): 精简 V3.5 底板并验证 F 版互斥选光、插座和生产文件`
  - `5a5e1ee` — `feat(e5): 加速三维复算、隔离局部伪影并接入 F 版 PB14 故障锁存`
  - `ec7b041` — `feat(e6): 加速三维复算，加入截面复核、回波对照和蓝板停机记录`
  - `f74c6c8` — `feat(optolab): 新增 P1 精度复算、复测配准和交互式双光实验台`
  - **本轮最新提交**：`chore: update project progress and handoff`（包含 OptoLab 1.1/1.2、V3.5 P03 定角选件、历史硬件归档、最新交接快照与工作记录，推送至 `origin/main`）

---

## 17. 给下一位 Agent 的明确接手说明

1. **接手前 3 分钟必读**：先阅读本文件与 [开发历史](docs/AGENT_HISTORY.md) 末尾最新两条记录，再运行以下命令确认本地环境健康：
   ```powershell
   git status -sb
   $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'; $env:QT_QPA_PLATFORM='offscreen'
   D:\anaconda\anaco\envs\yolov8\python.exe -B -m pytest optolab/tests -q
   D:\anaconda\anaco\envs\yolov8\python.exe -B -m pytest tests/test_rev_f_board.py -q
   ```
2. **首要确认点**：向用户确认 `hardware/RevF_精简版/工程/Opto3D_Switch_F/pcb/Opto3D_F.epcb2` 的本地修改（特别是 `layerId: 1` 上新增的图样和文字）该如何处理，以决定同步重打下单包还是回退至已核验的 `0712fe3` 版本。
3. **项目状态一句话总结**：软件（E6 工作站 + E6 蓝板固件 + OptoLab 1.2）、机械（V3.5 + P03 定角选件）与 F 版精简底板离线设计与验证已全部收口，当前核心瓶颈已全面转向**实物装配、F 版底板打样上电与实机标定/真值验收**。请严格守住“离线仿真不代表实测精度、缺测不补满、安全联锁优先”的工程底线推进下一阶段。
