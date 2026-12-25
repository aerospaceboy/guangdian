# 项目交接文档（PROJECT_HANDOFF.md）

> **文档性质**：当前项目最新真实状态快照（截至 `2026-12-25`）。下一位 Agent（Agent 3）可直接依据本文档接手，无需翻阅此前对话记录。
> **工程纪律**：本文档所有硬件指标、标定/提取精度、SolidWorks 建模及验证数据均来自本机真实运行记录，严禁将模拟数据或未实测尺寸当作真机验收结果。

---

## 1. 项目背景和最终目标

- **竞赛项目**：2027 年第十五届全国大学生光电设计竞赛实物赛道 **赛题二：基于光电技术的复杂目标物体体积高精度测量**（由中国光学学会主办、天津大学承办）。
- **最新赛题规则依据**（核对至 `2026-11-17` 发布的第十五届实物赛道区赛参考细则，具体分赛区补充以官网 `gd.moocollege.com` 通知为准）：
  - **待测目标**：外形尺寸 **`50–120 mm`**、体积 **`50,000–800,000 mm³`（50–800 cm³）**、材质为**灰色喷砂哑光铝**的不透明刚性体；标准真值由组委会现场**排水法**测定。
  - **三类目标及成绩权重**：
    - **A 类（基本立体，20%）**：圆柱、棱柱、圆锥、三/四棱锥、长方体、球冠体；
    - **B 类（组合体，30%）**：台阶、凹槽、斜面、通孔、圆形盲孔、锥形盲孔（极限特征：**最小圆孔 Ø15 mm、最小方槽 15×15 mm、最大孔/槽深 5 mm**，可偏心分布、上方可见、无倒扣）；
    - **C 类（连续自由曲面体，50%）**：表面连续平滑起伏、无垂向内倾遮挡、下表面单一平面、存在局部高曲率与陡坡。
  - **整机硬约束**：
    - 外形尺寸 **`≤ 500 × 500 × 500 mm`**（外置电脑、显示器、通用电源适配器除外）；
    - 总质量 **`≤ 10 kg`**（同上除外）；
    - 三件目标总测量时间 **`≤ 10 分钟（600 s）`**；
    - **完全离线运行**，严禁接触/夹持/粘贴标记/喷涂/人工干预，严禁使用商用三维扫描仪或深度相机等成熟体积测量模块。
- **最终目标**：交付一套低成本、可离线运行、高精度、高重复性的**固定单相机 + 固定双一字线激光 + 中央闭环电动转台**线结构光三维重建与体积测量系统。

---

## 2. 当前整体架构

项目已从早期“旋转龙门架”方案正式收敛为**固定光学 + 中央自动旋转载物台**架构（已获用户确认允许待测目标自然平稳放置于转台上旋转）：

```text
[硬件层]
  海康 MV-CS016-10UC (IMX273, 1440×1080, USB3.0, 全局快门)
    + 现有 4.0 mm 10MP 1/1.8" F1.8-F16 定焦镜头 (横装 roll=0°)
    + 2 × 650nm 5mW φ12 氧化黑一字线激光器 (90°正交过轴布局, 交替点亮)
    + 张大头 42 闭环步进电机 Emm_V5.0 (4.5:1 3M同步带传动, 16T/72T, 双6001轴承, Ø190载物台)
    + STM32 控制板 + 霍尔零位开关 + 强制断开门联锁安全回路
        │
[软件流水线 (src/opto3d/)]
  图像采集 (camera/) ──▶ 激光开关差分 + 红通道增强 + all_ridge Steger亚像素 (laser/)
        │
        ▼
  张正友相机标定 + 双激光平面独立标定 (calibration/) ──▶ 单截面射线-光平面求交 (reconstruction/)
        │
        ▼  [下一阶段待开发]
  Emm_V5.0 串口同步控制 + 转台回转轴标定 ──▶ 360° 多视角点云融合 ──▶ 封闭网格/曲面重建与体积计算 ──▶ PySide6 离线竞赛上位机
```

**当前两大定版并行可选（100% 共享完全一致的最优光学布局 C+）**：
1. **`cad/fixed_optics_v3_3_print/`（V3.3 · 零 CNC 全 3D 打印版，`FX33_*` —— 低成本快速打样首选！）**
   - **定制 CNC 金属加工件 = `0`**：底板（7 块错缝搭接 6 mm PLA+，中央主砖 `164×220 mm` 同时承载主轴与全部 4 根电机柱，皮带张力绝不跨拼缝）、传动隔板（7 块 3 mm PLA+）、顶三角拉板（2 半 6 mm PLA+）、Ø190×5 哑光黑载物盘、上法兰、双 6001 轴承座、6 mm 电机张紧桥板、8 根贯穿钢拉杆 PLA 套筒与 16 段遮光护角全部 3D 打印；
   - 仅保留廉价免加工市售金属件：3× `2020×466` 铝型材（¥25，附备用可打印半柱 `16_V33_Optional_Printed_2020_HalfPosts.3mf`）、双 `6001` 轴承 + `Ø12` 光轴 + 3M 同步轮（¥45）、`0.5 mm` 消光铝剪板（¥40，保激光安全合规）；
   - 封闭外形（SW 实测）：**`339.0 × 379.0 × 484.5 mm`**（距 500 mm 余 `15.5 mm`）；整机总预算重量（含 `956 g` 完整辅件）：**`6.084 kg`**（距 10 kg 余 **`3.916 kg`**）；
   - SolidWorks 2024 实跑通过：80/80 单实体 0 错、`ROTOR_R (10) / internal (177) / full (209) / check_R (210)` 全 0 干涉、10 角度 360° 误差 `0.0000°`、950 条光路 0 遮挡、**15+1 盘 256×256 mm 拓竹 `.3mf`**（98 主体实例 + 2 试块 + 6 备用柱）。
2. **`cad/fixed_optics_v3_2/`（V3.2 · 4.0 mm 镜头候选 C+ 铝板轻量化版，`FX32_*` —— 高刚度金属底盘版）**
   - 封闭外形（SW 实测）：**`339.0 × 379.0 × 472.0 mm`**；整机总预算重量：**`6.687 kg`**；
   - 共同光学参数（V3.2 & V3.3 100% 相同）：相机 `(0.0, -200.0, 315.0)` 俯角 `51.89°` 横装 `roll = 0°`；双激光 `(-82.02, -82.02, 326.0)` / `(+82.02, -82.02, 326.0)`（`R = 116/116 mm, ±45°`）俯角 `66.44°`，400 标准工况圆孔最低 **`99.045%`**（两圈 `99.204%`）、方槽最低 **`96.190%`**（两圈 `96.63%+`）、120 方件侧壁 **`100.0% @ +3.042°`**（跨过 ≥3° 门槛）。

---

## 3. 核心目录、模块和文件的作用

| 路径 | 作用 | 状态 |
|---|---|---|
| `config/camera_default.yaml` | 海康 `MV-CS016-10UC` 默认采集参数（分辨率/曝光/增益/ROI） | 已实机验证 |
| `config/laser_stage1.yaml` | 激光开关差分、红通道系数 `alpha=0.55`、`all_ridge` Steger (`sigma=3.0`) 配置 | 已实机验证 |
| `config/calib_stage2.yaml` | 阶段二棋盘格/圆形标定板、相机与激光平面标定配置 | 合成测试通过，待实机标定 |
| `config/mech_params_batch1.yaml` | 阶段一/批次一原型支架与相机/镜头/激光基础尺寸表 | 已更新实机孔深与参数 |
| `src/opto3d/utils/` | YAML 配置读取、Windows 中文路径无损 PNG/BMP 读写、统一日志 | 已通过测试 |
| `src/opto3d/camera/` | 海康 MVS SDK 动态加载、设备枚举、`HikCamera` 封装与实时窗口 | 已真机验收（98.17 FPS, 0 丢帧） |
| `src/opto3d/laser/extractor.py` | 激光开关差分、红通道提取、重心法与旋转不变 `all_ridge` Steger 亚像素提取 | 已真机验收（0.12–0.35 px RMSE） |
| `src/opto3d/calibration/` | `target_detector.py`、`camera_calib.py`、`laser_plane_calib.py`（RANSAC+SVD光平面拟合） | 合成测试 100% 通过，待实机标定 |
| `src/opto3d/reconstruction/triangulation.py` | 去畸变像素射线与标定激光平面解析求交（单截面 3D 重建） | 合成测试通过（25mm 台阶误差 <0.08mm） |
| `src/opto3d/cad/` | SolidWorks 2024 COM API 参数化建模库（`sw_session`、`part_builder`、`assembly_builder`、`competition_parts`、`batch1_parts`） | 已在 SW2024 SP5.0 实跑验收 |
| `scripts/` | 环境体检、阶段一采集/诊断/差分调试、阶段二采集/标定/单截面重建、批次一 CAD 建模与 3MF 导出 | 可直接运行 |
| `tests/` | 阶段一/二算法与 SDK 探测单元测试、SolidWorks API 参数化测试 | 全部通过（见第 8 节） |
| `docs/` | 阶段一风险方案、阶段二标定指南、SolidWorks 自动化指南、批次一机械说明、`AGENT_HISTORY.md` | 持续维护 |
| `cad/fixed_optics_v3_3_print/` | **零 CNC 全 3D 打印定版（V3.3，`6.084 kg / 484.5 mm / 0 CNC / 15+1 盘 3MF`）**，100% 沿用 V3.2 光学坐标，含完整 17 项交付 | **已通过 SW 0 干涉(210 实例)、360° 运动、950 射线 0 遮挡验收** |
| `cad/fixed_optics_v3_2/` | 铝板轻量化定版（V3.2 · 4mm 候选 C+，`6.687 kg / 472 mm / +3.04°`），含完整 17 项交付 | **已通过 SW 0 干涉、360° 运动、950 射线 0 遮挡验收** |
| `cad/fixed_optics_v3_1/` | V3.1 · 4mm 升级版 A（`477 mm / 7.772 kg / +1.58°`），保留对照 | 已通过 SW 0 干涉验收 |
| `cad/fixed_optics_v3_0/` | V3.0 · 4mm 超紧凑版（448 mm 高、7.51 kg、+3.10° 侧壁掠射角，孔槽略保守），保留对照 | 已通过 SW 0 干涉验收 |
| `cad/fixed_optics_v2_2/` & `cad/optics_v2_3_sim/` | 历史 6 mm 镜头定版机械与 400 工况遮挡仿真基准（Codex 生成） | 历史对照，禁止覆盖 |
| `cad/batch1_proto/`、`cad/orbit_v2..v4/`、`cad/fixed_optics_v2_0..v2_1/` | 早期实验支架、旋转龙门架演进与 6 mm 早期迭代原型 | 历史归档，禁止覆盖 |
| `data/` | `raw/`（实机采集原图，已 gitignore）、`results/`、`logs/`、`calibration/`（待放真实标定图） | 目录已建，暂无实机标定数据 |

---

## 4. 此前阶段（阶段一 / 批次一 / V2 早期）已经完成的内容

1. **阶段一工业相机与单激光真实硬件验收（已完成并推送 `75a61ea` / `6b662eb` / `0b1a384`）**：
   - 真机连通海康 `MV-CS016-10UC (SN=DA9372465)`，解决开机 ROI 退化为 `1440×128` 与 Windows 中文路径 `cv2.imwrite` 失败问题；实测 `1440×1080 @ 98.17 FPS`、0 丢帧、时间噪声 `0.77 DN`、PNG==BMP 逐像素无损一致。
   - 真实 650 nm 激光开关采集验证：`2000 us` 曝光下 `SNR > 60:1`，`all_ridge` Steger (`sigma=3.0`) 在纸箱平面直线拟合 RMSE 为 `0.1233 px`（近处宽光条 `0.3539 px`）。
2. **SolidWorks 2024 COM API 参数化引擎与批次一实验支架（已完成 `bc44d46` / `9911d4d` / `9346f8c`）**：
   - 跑通 `SOLIDWORKS Premium 2024 SP5.0` 自动化建零件、导 STEP/STL、B-Rep 精确选边、装配体早绑定变换、零干涉校验与 3MF 排版。
3. **阶段二标定与单截面 3D 三角重建代码（已完成本地提交 `b7a0161`）**：
   - 完成棋盘格/圆形标定板检测、张正友相机标定、双激光平面 RANSAC+SVD 独立标定、射线-光平面求交及 CLI 脚本，合成数据验证 RMS `< 0.08 px`、台阶高度误差 `< 0.08 mm`。
4. **并行 CAD 演进（Codex 6 mm 路线，保留在 `cad/orbit_*`、`cad/fixed_optics_v2_0..v2_2`、`cad/optics_v2_3_sim`）**：
   - 完成从旋转龙门架向固定光路+中央转台演进，引入 `2026-11-17` 赛区 `120×120×120 mm` 与 `15×5 mm` 孔槽参考细则，并建立 400 工况遮挡仿真基准（V2.3 `mixed2`：圆孔 `99.12%` / 方槽 `96.42%` / 侧壁 `100% @ +0.86°`，但 6 mm 镜头导致整机高达 `497.5 mm` 且需新购镜头）。

---

## 5. 本轮（Agent 2）新增完成的内容

1. **实物镜头核查与 4.0 mm 镜头光学重设计**：
   - 从用户实拍照片确认现有镜头为 **`10Mega Pixels`, `f = 4.0 mm`, `1/1.8"`, `F1.8–F16` 手动带锁紧螺钉工业定焦镜头**，同时发现相机尾部双滚花螺钉 USB3.0 直插头较长（约 55–65 mm，需改直角弯头线或预留净空）。
   - 独立复现 V2.2 / V2.3 (6 mm) 全部 5 组基准的 400 工况覆盖率（误差 `< 0.1%`），并完成 888 组 4 mm 相机全局搜索与数万组双激光联合优化。
   - **关键发现**：在 `120×120×120 mm` 包络与陡俯角下，**4 mm 镜头横装（`roll = 0°`）优于竖装**；偏置光平面（`b ≠ 0`）会造成中心孔覆盖骤降至 `85.9%`，故确定双光平面严格过转轴。
2. **全特征遮挡、C 类自由曲面与蒙特卡洛误差分析**：
   - 完成扩展圆形盲孔（`D=15–30, d=1–5, H=5–120`，1 mm 偏心步进共 689 组）、扩展方槽（`15×15..30×30`，2° 密扫共 1804 组）、9 类 C 类自由曲面 + 极窄深峡谷（14×25 mm）真实三维射线-高度场自遮挡仿真（V3 4mm 达 `97.95%` 优于 V2.3 6mm `96.28%`）。
   - 完成 2000 次蒙特卡洛体积不确定度仿真（4mm 精密标定均值误差 `0.346%`、名义竞赛工况 `0.691%`，与 6mm `0.645%` 几乎持平）及单因素敏感性排序（**结构/PLA 蠕变漂移 `0.45%` 为第一敏感源**，极限方槽盲区仅 `0.011%`）。
3. **V3.0 与最终定版 V3.1（4 mm 升级版 A）SolidWorks 2024 真实整机重构与全套 17 项交付**：
   - 完成 **V3.0（超紧凑版 `340×364×448 mm / 7.508 kg`）** 与 **V3.1（升级版 A 主推定版 `340×380×477 mm / 7.772 kg`，90° 正交双激光，圆孔 `99.05%/99.18%`、方槽 `96.21%/98.10%`、侧壁 `100% @ +1.58°`）** 两套独立 SolidWorks 2024 工程。
   - 主动排查并清零初版 51 处装配干涉，在 V3.1 上一次达成：**65/65 单实体 0 错零件、`FX31_ROTOR_R / internal / full / check_R` 全部 0 干涉、10 角度 360° 运动回读 `0.0000°` 误差、65/65 封闭流形 STL、69/69 有效 STEP、950 条三维光路射线 0 遮挡**。
   - 生成全部 4 盘拓竹 256×256 mm `.3mf` 排版（含极限孔槽试块 `X02_HoleSlotGauge` 与多台阶双峰谷试块 `X03_FreeformTest`）、零 CDN 离线交互式光学仿真 HTML、离线整机 3D 预览 HTML、Chrome Headless 排版验证报告 PDF、完整 BOM/尺寸表/装配说明/风险清单与归档 ZIP。
4. **工程规范与交接文档**：
   - 新增根目录 `PROJECT_HANDOFF.md` 与 `docs/AGENT_HISTORY.md`，配置 `cad/fixed_optics_v3_0/.gitignore`、`cad/fixed_optics_v3_1/.gitignore`、`cad/optics_v2_3_sim/.gitignore` 过滤大体积临时 BMP/ZIP/重复 STL 缓存，使全仓库可干净提交推送。

---

## 6. 本轮新增或修改的文件及其具体作用

- **`PROJECT_HANDOFF.md`**（新增）：本交接快照文档。
- **`docs/AGENT_HISTORY.md`**（新增）：跨 Agent 历史工作记录日志。
- **`config/mech_params_batch1.yaml`**（修改）：补充实测核对后的海康相机 `M3 Depth 3mm` 孔深上限与镜头参数。
- **`cad/fixed_optics_v3_1/`**（新增，**主推最终定版**）：
  - `parameters.json`、`README.md`、`scripts/{layout,generate,assembly,motion,verify_sightlines_and_mass,build_interactive_htmls,build_docs_pdf_zip}.py`
  - `01_光学仿真程序/{optics_model_4mm.py, stage3b_4_5_full_sim.py}`、`02_光学仿真原始数据/`（全量 CSV/JSON）
  - `03_交互式光学仿真HTML/V31_optical_sim.html`、`14_整机交互三维预览HTML/V31_3D_Viewer.html`
  - `04_SolidWorks原生零件/`（63 件 `FX31_*.SLDPRT`）、`05_SolidWorks整机装配体/`（4 套 `FX31_*.SLDASM`）、`15_极限孔槽与自由曲面实物测试件/`（`X02`/`X03`）
  - `07_PLA打印STL/`、`08_打印排版3MF/`（4 盘已验 3MF）、`09_完整BOM采购清单/V31_BOM.csv`、`10_关键尺寸参数表/V31_dimensions.csv`
  - `11_装配说明/V31_装配与调试说明.md`、`12_光学仿真与机械设计验证报告PDF/V31_光学仿真与机械设计验证报告.pdf`、`13_SolidWorks真实验证截图/`、`17_未确认参数与风险清单/V31_未确认参数与风险清单.md`
  - `.gitignore`（排除临时 `study/*.bmp`、`stl_all/`、`16_完整工程ZIP/*.zip` 及大体积再生 STEP 缓存；完整 ZIP 保留在本地）
- **`cad/fixed_optics_v3_0/`**（新增，超紧凑 448 mm 对照版，完整保留 17 项结构）。
- **`cad/optics_v2_3_sim/.gitignore`**（新增，排除 `*.zip`）。

---

## 7. 当前已验证正常运行的功能

| 模块/验证项 | 验证方式 | 最新实测结果 |
|---|---|---|
| 阶段一相机采集与无损存图 | 真机 `MV-CS016-10UC` + MVS SDK `4.9.1.2` | `1440×1080 @ 98.17 FPS`，0 丢帧，PNG==BMP 逐字节一致 |
| 阶段一激光差分与亚像素提取 | 真机 650nm 激光 ON/OFF (`2000 us`) + `pytest` | `SNR > 60:1`，`all_ridge` Steger RMSE `0.123 px`（中距）/`0.354 px`（近距） |
| 阶段二标定与单截面 3D 重建 | `pytest` 合成 IMX273 端到端测试 | `11 passed, 1 skipped`（跳过项为需在线相机的 `test_real_camera_single_frame_capture`） |
| SolidWorks 2024 API 自动化建模 | 本机 `SOLIDWORKS Premium 2024 SP5.0` 实跑 | `FX31_` 65/65 零件 `bodies=1, errs=0`；4 套装配体 **0 干涉** |
| 转台 360° 运动与分度精度 | SolidWorks `SetTransformAndSolve2` 驱动 10 角度 | `0°/0.25°/0.5°/1°/45°/90°/180°/270°/359°/360°` 回读误差 `0.0000°`，0 干涉 |
| 3D 实体光路遮挡复核 | 65 件封闭 STL 真实射线求交 | 相机 600 射线 + 激光 A 175 + 激光 B 175 = **0 遮挡** |
| 离线交互仿真与 3D 预览 | 无 CDN 纯本地 HTML/JS + Chrome Headless PDF | `V31_optical_sim.html`、`V31_3D_Viewer.html`、`V31_光学仿真与机械设计验证报告.pdf` 全部生成并检查 |

---

## 8. 当前编译、启动、运行和测试命令

> **双 Python 环境注意（极重要，勿混用！）**：
> - **视觉/算法/相机/仿真环境**：`D:\anaconda\anaco\envs\yolov8\python.exe`（Python 3.10.19，含 `cv2 / numpy / scipy / pandas / matplotlib / yaml / pytest`，兼容海康 MVS SDK）
> - **SolidWorks COM API 环境**：`D:\anaconda\anaconda3\python.exe`（Python 3.13.5，含 `pywin32 / pythoncom / numpy / PIL / pytest`）

```powershell
# 1. 运行阶段一 & 阶段二自动化单元测试（不要直接运行无路径 pytest，避免扫入 cad/v2_* 历史脚本）
D:\anaconda\anaco\envs\yolov8\python.exe -m pytest tests/test_config_and_io.py tests/test_laser_extractor.py tests/test_camera_sdk_probe.py tests/test_stage2_calibration_and_triangulation.py -v

# 2. 运行 SolidWorks 2024 COM API 单元测试（需本地已安装/打开 SolidWorks 2024）
D:\anaconda\anaconda3\python.exe -m pytest tests/test_solidworks_parametric.py -v

# 3. 环境与海康 MVS SDK 体检
D:\anaconda\anaco\envs\yolov8\python.exe scripts\check_environment.py

# 4. 阶段一相机实时采集（运行前务必先关闭海康 MVS 客户端，否则 0x80000203 独占报错）
D:\anaconda\anaco\envs\yolov8\python.exe scripts\run_camera_stage1.py

# 5. 阶段二标定图像采集 -> 相机标定 -> 激光平面标定 -> 单截面 3D 重建
D:\anaconda\anaco\envs\yolov8\python.exe scripts\capture_calib_pairs.py
D:\anaconda\anaco\envs\yolov8\python.exe scripts\run_camera_calib.py --config config\calib_stage2.yaml
D:\anaconda\anaco\envs\yolov8\python.exe scripts\run_laser_plane_calib.py --config config\calib_stage2.yaml
D:\anaconda\anaco\envs\yolov8\python.exe scripts\run_single_profile_3d.py --config config\calib_stage2.yaml

# 6. 复现 V3.1 (4mm) 光学仿真、SolidWorks 建模与验收打包
D:\anaconda\anaco\envs\yolov8\python.exe cad\fixed_optics_v3_1\01_光学仿真程序\optics_model_4mm.py
D:\anaconda\anaco\envs\yolov8\python.exe cad\fixed_optics_v3_1\01_光学仿真程序\stage3b_4_5_full_sim.py
D:\anaconda\anaconda3\python.exe cad\fixed_optics_v3_1\scripts\generate.py
D:\anaconda\anaconda3\python.exe cad\fixed_optics_v3_1\scripts\assembly.py internal full check_R
D:\anaconda\anaconda3\python.exe cad\fixed_optics_v3_1\scripts\motion.py internal full check_R
D:\anaconda\anaco\envs\yolov8\python.exe cad\fixed_optics_v3_1\scripts\verify_sightlines_and_mass.py
D:\anaconda\anaco\envs\yolov8\python.exe cad\fixed_optics_v3_1\scripts\build_interactive_htmls.py
D:\anaconda\anaco\envs\yolov8\python.exe cad\fixed_optics_v3_1\scripts\build_docs_pdf_zip.py
```

---

## 9. 当前仍存在的问题、Bug 和风险

### 已解决的问题（无需重复排查）
- ~~海康相机开机 ROI 退化为 1440×128~~ → 已在 `HikCamera.set_roi()` 中先归零 Offset 再设全幅。
- ~~Windows 中文路径 `cv2.imwrite` 写入静默失败~~ → 已统一改用 `cv2.imencode + Path.write_bytes`。
- ~~宽激光条纹导致 Steger 双脊偏差~~ → 已改为旋转不变 `all_ridge` + `sigma=3.0`（实测 `0.123 px`）。
- ~~V2.1 总重 9.74 kg 贴边 + V2.2 总高 497.5 mm 贴边 + 6 mm 镜头采购成本~~ → 已通过 V3.1（现有 4 mm 镜头 + 2020 框架）降至 `477.0 mm / 7.772 kg`。
- ~~V3.0 初版 51 处 SolidWorks 装配干涉~~ → 全部 6 类根源已修正，V3.0 与 V3.1 均已实测 **0 干涉**。

### 当前仍存在的未确认实物参数与工程风险
1. **7 项实物尺寸尚未用卡尺/真机核验**（详见 `cad/fixed_optics_v3_1/17_未确认参数与风险清单/V31_未确认参数与风险清单.md`）：
   - 现有 `4.0 mm` 镜头准确外径/长度/入瞳位置/最近对焦距（MOD）/真实畸变系数（`data/calibration/` 目前尚无真实标定图像）；
   - `φ12` 激光器 30 cm 照墙实测有效张角（需 `≥ 47°`，即 30 cm 处红线 `≥ 26 cm`）及外径公差；
   - 张大头 `Emm_V5.0` 实物总高（含尾板与出线方向，当前按 `48 + 20 mm` 留 `9 mm` 净空）；
   - STM32 控制板实际尺寸与固定孔距；
   - 相机尾部 USB3.0 线目前为长直插带锁紧螺钉（需换直角弯头锁紧线）。
2. **`pytest` 直接无参运行会因 `cad/fixed_optics_v2_0..v2_2/scripts/test_output.py` 重名冲突报错**：必须显式指定 `tests/` 下对应测试文件（或在后续添加 `pytest.ini` 配置 `testpaths = tests`）。
3. **喷砂铝件真实回波与二次反射**：尚未在真实喷砂铝样件上实测 `+1.58°` 掠射角下的激光回波信噪比与内直角槽多次反射干扰。
4. **阶段三至阶段六软件尚未编写**：双激光交替硬件控制、张大头 `Emm_V5.0` 串口驱动、转台回转轴标定、360° 点云融合/网格重建/体积计算、PySide6 竞赛离线 GUI 均待开发。

---

## 10. 本轮尝试过但没有成功的方案及失败原因

1. **纯 100% PLA 无金属骨架方案**：经 2000 次蒙特卡洛分析验证，结构/PLA 蠕变漂移（0.12 mm）是体积误差第一敏感源（贡献 `0.45%`），纯 PLA 450 mm 级立柱在多日运输和温漂下极易失标定，且受限 256×256 打印尺寸必须拼接；最终采用“2020 铝型材+镂空铝板+顶三角铝拉板+90%光学/辅件PLA”混合方案（总重 `7.772 kg`）。
2. **偏置激光光平面（`b ≠ 0`）方案**：仿真验证当光平面偏离转轴 `b = 12 mm` 时，转轴中心附近半径 `r < 12 mm` 区域出现不可达死区，圆孔最低覆盖骤降至 `85.86%`；因此放弃偏置平面，确定双激光严格过转轴。
3. **4 mm 双激光对称极内移方案（`R = 100 / 108`）**：虽可将孔槽覆盖刷至 `99.26% / 96.80%`，但 120 方件外侧壁最小掠射角跌至 `+0.88°`，对占 70% 权重的 A/C 类喷砂铝外轮廓回波风险过大；最终选定均衡的 **升级版 A（`R = 105 / 115`，掠射角 `+1.58°`）**。
4. **直接在打开着 `FX30_internal.SLDASM` 的 SolidWorks 会话中覆盖 `FX30_*.SLDPRT`**：SolidWorks 内存文件锁会导致旧几何残留及 `SaveBMP` 失败；改为独立命名空间 `cad/fixed_optics_v3_1/`（`FX31_*`）后一次零报错通过。

---

## 11. 尚未完成的任务

- [ ] **实物核验与阶段二真机标定**：使用现有 `4.0 mm` 镜头 + 高精度标定板完成真实相机内参/畸变标定（目标 RMS `< 0.20 px`）与双激光平面独立标定，并将实测结果存入 `data/calibration/`。
- [ ] **首轮 3D 打印试件验证**：打印 `04_V31_Test_Specimens.3mf`（`X02`/`X03`）及 1 组 `P02_LaserCollar/Jaw` 核对配合公差，实测激光张角与 `Emm_V5.0` 外形后按需微调 `cad/fixed_optics_v3_1/parameters.json`。
- [ ] **阶段三（双激光交替采集与融合）**：实现 STM32 控制两路 5V 激光互斥开关 + 双光平面数据融合与对比实验。
- [ ] **阶段四（旋转机构与张大头 `Emm_V5.0` 控制）**：实现 `Emm_V5.0` UART/串口通信协议驱动、霍尔回零、0.25°/0.5°/1° 分度同步拍摄与实际转台重复定位误差验证。
- [ ] **阶段五（360° 完整三维重建与体积计算）**：实现旋转轴位姿标定、多视角点云配准融合、异常点与二次反射滤波、水密曲面重建（如 Poisson / Ball-Pivoting / 切片积分双算法交叉校验）、底面平面封口及带盲区不确定度的实体体积计算；用标准件排水法真值做误差验收。
- [ ] **阶段六（竞赛离线上位机与系统验收）**：开发 PySide6 一键全自动测量软件（满足 3 件 `< 10 分钟`）、完全离线打包验证、多轮重复性实验与最终技术报告。

---

## 12. 需要继续优化或重构的内容

1. **添加根目录 `pytest.ini`**（设置 `testpaths = tests`），避免裸跑 `pytest` 误收集 `cad/` 下的历史脚本。
2. **更新根目录 `README.md`**：目前仍停留在阶段一描述，待阶段三/五软件落地后统一刷新。
3. **如实测 `Emm_V5.0` 长度或镜头长度变化**：仅需修改 `cad/fixed_optics_v3_1/parameters.json` 后重跑 `scripts/generate.py` → `assembly.py` → `motion.py` → `verify_sightlines_and_mass.py` 即可全自动更新全部零件、装配与验证报告。
4. **实机算法鲁棒性**：针对喷砂铝高曲率自由曲面与内直角槽的二次反射鬼影，需在 `src/opto3d/laser/extractor.py` 中增加多峰激光条纹主峰甄别与光强一致性门控。

---

## 13. 下一位 Agent 应优先完成的任务（按优先级）

1. **【P0 · 软件先行，不阻塞硬件等待】开发阶段四/五核心算法模块**（置于 `src/opto3d/` 并配套 `tests/` 合成验证）：
   - `src/opto3d/motion/emm_v5.py`：张大头 `Emm_V5.0` 闭环步进电机串口控制协议封装（位置模式、速度、回零、实时角度读取、模拟 Mock 后端）；
   - `src/opto3d/calibration/axis_calib.py`：基于多视角标准圆柱/标定球扫描的**转台回转轴位置与姿态标定**；
   - `src/opto3d/reconstruction/volume_pipeline.py`：360° 多视角双激光点云全局坐标变换、去噪滤波、水密网格重建 + 底面封口 + **双方法体积计算（封闭三角网散度定理 + 分层切片积分交叉校验）**，并用合成 A/B/C 三类标准件（含 `X02_HoleSlotGauge` 和自由曲面）验证相对体积误差 `< 0.5%`。
2. **【P1 · 用户提供实机标定图后立即执行】完成 4.0 mm 镜头真机标定**：
   - 运行 `scripts/capture_calib_pairs.py` 与 `scripts/run_camera_calib.py`，检验现有 4.0 mm 镜头畸变校正 RMS 是否 `< 0.20 px`；若发现真实外径/入瞳/MOD 与暂定包络有偏差，更新 `cad/fixed_optics_v3_1/parameters.json` 重跑 CAD 校验。
3. **【P2 · 硬件装调同步】开发阶段三双激光互斥控制与阶段六 PySide6 离线竞赛上位机**。

---

## 14. 推荐的后续实施顺序

```text
Step 1: 编写 Emm_V5.0 驱动 + 转轴标定 + 360° 点云融合与体积计算核心算法（合成数据跑通 pytest 验收）
   ↓
Step 2: 协助用户用现有 4.0mm 镜头完成真实棋盘格相机标定 + 双激光平面标定（确认 4mm 镜头定案）
   ↓
Step 3: 核对卡尺实测尺寸（镜头/激光张角/Emm_V5.0/STM32），如无变更直接打印 V3.1 4盘 3MF 并采购标准件装机
   ↓
Step 4: 整机通电联调（先验收门联锁断电安全 → 霍尔回零 → 双激光交替采集 → 单件 360° 扫描）
   ↓
Step 5: 使用标准量块 + X02/X03 试块 + 真实喷砂铝样件做排水法体积真值对标与误差迭代优化
   ↓
Step 6: 封装 PySide6 一键自动测量离线软件，完成 3 件 < 10 分钟全流程压力测试与重复性报告
```

---

## 15. 开发过程中必须遵守的限制和注意事项

1. **严禁伪造数据**：不得伪造相机图像、标定精度、CAD 干涉结果、排水法对比或硬件验收记录；所有测试必须明确区分“合成模拟测试”和“真实硬件测试”。
2. **核心硬件红线**：仅允许 **1 台海康 MV-CS016-10UC + 1 颗镜头（当前为现有 4.0 mm）+ 2 只 650nm 5mW 激光器 + 1 套张大头 Emm_V5.0 + 1 块 STM32 + 中央转台**；禁止擅自增加相机、第三只激光器、深度相机或商用扫描仪。
3. **非破坏性 CAD 纪律**：严禁修改、覆盖或关闭用户在 SolidWorks 中已打开的其他文档；严禁删除或覆盖 `cad/fixed_optics_v2_*`、`cad/optics_v2_3_sim`、`cad/orbit_*`、`cad/fixed_optics_v3_0` 等历史目录。
4. **Windows 环境约束**：
   - Shell 为 Windows PowerShell 5.1（无 `&&`/`||` 链式符，须用 `;` 配合 `$LASTEXITCODE`）；
   - 中文路径下禁止直接 `cv2.imread/imwrite`，务必调用 `src/opto3d/utils/image_io.py`；
   - SolidWorks API 所有长度单位均为**米（m）**，封装层已做 mm→m 转换，新增底层 API 调用时务必留意；
   - 比赛全程要求**完全离线运行**，新增 Python 依赖必须提前安装并测试无外网运行。
5. **激光安全纪律**：650 nm 5 mW 属 Class 3R 激光，硬件门联锁强制断电与不透光遮光罩未验收前不得裸眼直视或随意联调；不得将普通黑色 PLA/塑料默认视作合格激光防护罩。

---

## 16. 当前 Git 分支、最新提交和远程仓库信息

- **远程仓库**：`origin` → `https://github.com/aerospaceboy/guangdian.git`
- **目标分支**：`main`（远程仓库仅存在 `refs/heads/main` 分支；`aerospaceboy` 为 GitHub 仓库所有者用户名，非分支名）
- **本轮提交前最新本地提交**：`b7a0161`（此前远程 `origin/main` 停留在 `9911d4d`，本地超前 2 个未推送提交 `9346f8c` 和 `b7a0161`）
- **本轮提交**：紧接本交接文档后以 `chore: update project progress and handoff` 提交全部本轮新增/修改并推送至 `origin main`（精确 commit ID 见 `docs/AGENT_HISTORY.md` 及 `git log -1`）。

---

## 17. 给下一位 Agent 的明确接手说明

1. 接手后先执行第 8 节中的 `pytest` 命令确认测试环境绿色（`11 passed, 1 skipped`），并查看 `git log -5 --oneline` 与 `git status`。
2. 浏览 `cad/fixed_optics_v3_1/README.md` 与 `cad/fixed_optics_v3_1/17_未确认参数与风险清单/V31_未确认参数与风险清单.md`，快速掌握定版机械坐标与待实测项。
3. **如果用户此时尚未拿标定板或实物连机**：不要干等，直接启动 **P0 任务**——在 `src/opto3d/motion/`、`src/opto3d/calibration/axis_calib.py` 与 `src/opto3d/reconstruction/volume_pipeline.py` 中实现张大头 `Emm_V5.0` 控制协议、转台轴标定及 360° 完整点云融合与双方法体积计算，并写完整合成闭环测试验证 A/B/C 三类物体的重建体积误差。
4. **如果用户已接好相机和标定板**：立刻切入 **P1 任务**，引导并协助运行 `scripts/capture_calib_pairs.py` 与 `scripts/run_camera_calib.py` 完成现有 4.0 mm 镜头真实标定验收。
