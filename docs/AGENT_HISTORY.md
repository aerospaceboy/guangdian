# Agent 工作历史记录（AGENT_HISTORY.md）

本文件按时间顺序持续追加每位 Agent 的接手状态、实干成果、测试记录与交接事项，禁止删除历史记录。

---

## Agent 1（含早期阶段与并行 Codex V2 迭代）工作记录摘要

- **完成内容**：
  - 建立模块化工程架构与 Git 仓库（`origin = https://github.com/aerospaceboy/guangdian.git`, 分支 `main`）。
  - 完成阶段一真实硬件采集与验收（`75a61ea`, `6b662eb`, `0b1a384`）：连通海康 `MV-CS016-10UC`，实现 `1440×1080 @ 98.17 FPS` 零丢帧采集、无损 PNG/BMP 中文路径读写、真实 650nm 激光开关差分与 `all_ridge` Steger (`sigma=3.0`, RMSE `0.123 px`) 提取。
  - 搭建 SolidWorks 2024 COM API 参数化建模库并完成批次一原型零件/可打印 2040 实验支架及 3MF 排版（`bc44d46`, `9911d4d`, `9346f8c`）。
  - 实现阶段二相机标定、双激光平面独立标定及单截面 3D 三角测量与合成验证测试（`b7a0161`）。
  - 并行机械迭代（Codex 生成，未提交）：`cad/orbit_v2..v4`（旋转龙门架演进）、`cad/fixed_optics_v2_0..v2_2`（6 mm 镜头固定光路+中央转台）、`cad/optics_v2_3_sim`（6 mm 400 工况孔槽遮挡仿真）。
- **遗留问题**：`9346f8c` 与 `b7a0161` 尚未推送至 `origin/main`；V2.2/V2.3 依赖需新购的 6 mm 镜头且整机高达 `497.5 mm`（余量仅 2.5 mm）、预算重 `8.74 kg`，尚未开展基于用户现有 4.0 mm 镜头的重构与真机标定。

---

## Agent 2 工作记录

### 接手时的状态
- 项目已完成阶段一真机采集/单激光差分验收、SolidWorks 2024 COM API 建模基础设施、阶段二标定与单截面重建代码（合成测试通过，本地提交 `b7a0161` 未推送）。
- 机械侧刚由 Codex 完成 6 mm 镜头版 `fixed_optics_v2_1`、`fixed_optics_v2_2` 与 `optics_v2_3_sim`，存在以下问题：
  1. V2.1 预算质量高达 `9.738 kg`（紧贴 10 kg 红线），V2.2 封闭总高达 `497.5 mm`（距 500 mm 仅 2.5 mm）且重 `8.743 kg`；
  2. V2.3 `mixed2` 为追求孔底覆盖将 120 方件外侧壁最小掠射角压至 `+0.86°`，且激光 A 需额外顶部悬挂结构；
  3. 用户实际已拥有一颗 `4.0 mm F1.8 10MP 1/1.8"` 工业定焦镜头，尚未针对该 4 mm 镜头重新评估光学与轻量化整机架构；
  4. 仓库中存在大量未跟踪的大体积临时 CAD 文件（未建 `PROJECT_HANDOFF.md` 与 `docs/AGENT_HISTORY.md`）。

### 本轮完成内容
1. **对 V2.1 / V2.2 / V2.3 进行了完整定量工程评审**，识别并量化了重量红线、0.5 mm 薄铝罩刚度矛盾、总高 497.5 mm 贴边、电机底部净空仅 4 mm、侧壁 0.86° 掠射风险等核心隐患。
2. **完成现有 4.0 mm 镜头光学建模与全局联合优化**（`01_光学仿真程序/optics_model_4mm.py`、`stage3b_4_5_full_sim.py`）：
   - 完整复现 V2.2 / V2.3 (6 mm) 5 组基准（400 工况结果与 Codex 吻合 `< 0.1%`）；
   - 执行 888 组 4 mm 相机位姿搜索，证实陡俯角下**横装（`roll = 0°`）优于竖装**；
   - 验证偏置光平面（`b ≠ 0`）会导致中心孔覆盖跌至 `85.9%`，确定双光平面严格过转轴；
   - 完成扩展圆形盲孔（689 组，1 mm 偏心步进）、扩展矩形槽（1804 组，2° 密扫）、9 类 C 类自由曲面 + 14×25 mm 极陡深峡谷真实三维自遮挡仿真，以及 2000 次蒙特卡洛体积误差与单因素敏感性分析。
3. **通过 SolidWorks 2024 COM API 实际完成两代 4 mm 整机重构与 0 干涉闭环验证**：
   - **V3.0（超紧凑对照版，`cad/fixed_optics_v3_0/`）**：`340.0 × 364.0 × 448.0 mm`，`7.508 kg`，定位并清零初版 51 处干涉至 **0 干涉**，完成 360° 运动验证与 950 射线 0 遮挡复核；
   - **V3.1（升级版 A · 最终推荐定版，`cad/fixed_optics_v3_1/`）**：相机 `(0, -200, 312)` 横装 + 90° 正交双激光 `R = 105 / 115, Z = 314`，封闭尺寸 **`340.0 × 380.0 × 477.0 mm`**、总重 **`7.772 kg`**，偏心圆孔最低 **`99.05%`**（两圈 `99.18%`）、方槽最低 **`96.21%`**（两圈 `98.10%`）、120 方件侧壁 **`100.0% @ +1.58°`**（安全度近 `mixed2` 两倍）；一次通过 SolidWorks 65/65 单实体、4 套装配体 **0 干涉**、10 角度 360° 运动 `0.0000°` 回读、65/65 封闭 STL、69/69 STEP、950 射线 **0 遮挡**验收。
4. **交付完整 17 项工程文件**（V3.0 与 V3.1 均完备）：原生 `.SLDPRT`/`.SLDASM`、STEP、PLA STL、4 盘 256×256 拓竹 `.3mf`（含 `X02_HoleSlotGauge` 与 `X03_FreeformTest` 试块）、完整 BOM、关键尺寸表、装配说明、未确认参数与风险清单、零 CDN 离线交互式光学仿真 HTML、离线交互 3D 预览 HTML、Chrome Headless PDF 验证报告及本地归档 ZIP。
5. **整理项目交接快照与 Git 忽略策略**：编写 `PROJECT_HANDOFF.md` 与 `docs/AGENT_HISTORY.md`，整理大体积临时二进制过滤规则并完成提交与推送。

### 修改的文件
- 新增 `PROJECT_HANDOFF.md`：项目当前完整状态快照与接手指引。
- 新增 `docs/AGENT_HISTORY.md`：Agent 历史交接日志。
- 修改 `config/mech_params_batch1.yaml`：更新海康相机 M3 孔深 3 mm 约束与镜头参数记录。
- 新增 `cad/fixed_optics_v3_1/`（最终定版完整工程与 17 项交付）及 `.gitignore`。
- 新增 `cad/fixed_optics_v3_0/`（448 mm 超紧凑对照版完整工程）及 `.gitignore`。
- 新增 `cad/optics_v2_3_sim/.gitignore`（排除大体积重复 ZIP）。
- 同步纳入工作区历史演进工程（`cad/fixed_optics_v2_0..v2_2`、`cad/optics_v2_3_sim`、`cad/orbit_v2..v4`，配合 `.gitignore` 过滤掉临时 `study/*.bmp` 与重复 `*.zip`）。

### 测试结果
- `D:\anaconda\anaco\envs\yolov8\python.exe -m pytest tests/test_config_and_io.py tests/test_laser_extractor.py tests/test_camera_sdk_probe.py tests/test_stage2_calibration_and_triangulation.py -v`：**11 passed, 1 skipped**（3.36s；跳过项为需实时插接相机的单帧硬件采集用例）。
- `optics_model_4mm.py` & `stage3b_4_5_full_sim.py`：**退出码 0**，全部 CSV/JSON/高分图表生成完毕。
- V3.1 SolidWorks 2024 建模与检验（`generate.py` → `assembly.py` → `motion.py` → `verify_sightlines_and_mass.py`）：
  - 65/65 零件单实体 0 特征错；
  - `FX31_ROTOR_R` / `FX31_internal` / `FX31_full` / `FX31_check_R` 全部 **0 干涉、0 报错**；
  - 10 角度 360° 运动求解全部通过，回读最大误差 **`0.0000°`**；
  - 65/65 STL 水密（0 开放边），69/69 STEP 校验通过，950 射线遮挡 **0 命中**；
  - 4 盘 3MF（22 件）全部通过 256×256 边距与防碰撞校验；
  - `V31_optical_sim.html`、`V31_3D_Viewer.html`、`V31_光学仿真与机械设计验证报告.pdf`（7 页无缺图）、`V31_fixed_optics_complete.zip`（285 文件）全部成功生成。

### 遇到的问题
1. **V3.0 初版 2020 型材多实体与 51 处装配干涉**：原因在于 2020 槽深切穿角筋、左挂叉切槽方向反了、弧槽参数顺序把半径写成起止角、以及顶拉板高度略低碰擦尾线。已逐项查明并在 V3.0/V3.1 中全部修至 **0 干涉**。
2. **用户在 SolidWorks 中打开 `FX30_internal.SLDASM` 导致覆盖保存与 `SaveBMP` 失败**：原因在于 SolidWorks 对已打开装配体引用的子零件加内存锁。通过创建独立 `cad/fixed_optics_v3_1/`（`FX31_*`）并在 `look()` 中显式激活文档彻底解决，既不打断用户查看又实现首版 0 干涉。
3. **PowerShell 5.1 `Set-Content -Encoding UTF8` 写入 UTF-8 BOM 导致 `json.loads` 报错**：已用 Python `utf-8-sig` 清洗所有复制的 JSON 文件。
4. **裸跑 `pytest` 与历史 `cad/fixed_optics_v2_*` 脚本重名冲突**：暂通过显式指定 `tests/` 下文件运行，建议下一位 Agent 在根目录增加 `pytest.ini`。
5. **仓库存在 1.16 GB 临时/冗余 CAD 文件（547 MB 临时 BMP + 142 MB 重复 ZIP + 246 MB 可再生 STEP）**：通过配置合理的 `.gitignore` 过滤临时二进制产物，保障 GitHub 推送稳定成功。

### 未完成内容
- 现有 `4.0 mm` 镜头与高精度标定板的真机标定（等待用户现场拍摄标定图像）；
- 7 项实物卡尺尺寸复核（镜头外形、激光张角、`Emm_V5.0` 总高、STM32 孔距等）与首轮 3D 打印试装配；
- 阶段三（双激光交替硬件控制）、阶段四（`Emm_V5.0` 串口驱动与转台同步）、阶段五（转轴标定、360° 点云融合、网格重建与体积计算）、阶段六（PySide6 离线竞赛上位机与排水法对标验收）。

### 交给下一位 Agent 的任务
1. **【最高优先级】开发阶段四/五核心算法与合成验证闭环**：实现张大头 `Emm_V5.0` 串口驱动（含 Mock）、转台回转轴标定、360° 多视角双激光点云融合、滤波、封闭网格重建+底面封口+双方法体积计算，并通过合成 A/B/C 三类物体（含 `X02`/`X03`）完成 `pytest` 验收。
2. **【硬件就绪即做】协助用户完成现有 4.0 mm 镜头真机棋盘格标定与双激光平面标定**（验证 RMS `< 0.20 px`），并根据实物卡尺数据确认或微调 V3.1 `parameters.json`。
3. **【工程整理】补充 `pytest.ini` (`testpaths = tests`)** 并推进阶段三双激光控制与阶段六 PySide6 离线竞赛上位机。

### 本轮提交信息
- 目标分支：`main`（注：远程仓库 `origin` 仅存在 `main` 分支，`aerospaceboy` 为仓库所有者账号名）
- 远程仓库：`https://github.com/aerospaceboy/guangdian.git`
- 提交说明：`chore: update project progress and handoff`（最终提交 ID 将于提交后回填至本行并在汇报中给出）
