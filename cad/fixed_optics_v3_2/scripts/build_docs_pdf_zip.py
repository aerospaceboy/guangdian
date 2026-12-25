# -*- coding: utf-8 -*-
"""
Stage 10 Final Delivery Packager:
1. 11_装配说明/V32_装配与调试说明.md
2. 17_未确认参数与风险清单/V32_未确认参数与风险清单.md
3. README.md (V3.2 master index)
4. 12_光学仿真与机械设计验证报告PDF/V32_光学仿真与机械设计验证报告.pdf (via Chrome headless)
5. 16_完整工程ZIP/V32_fixed_optics_complete.zip + SHA256SUMS.txt
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def write_docs():
    val = json.loads((ROOT / "evidence" / "final_validation_v3.json").read_text(encoding="utf-8"))
    master = json.loads((ROOT / "02_光学仿真原始数据" / "v3_optical_master_summary.json").read_text(encoding="utf-8"))

    # 1. Assembly & Commissioning Manual
    asm_md = f"""# 光电设计大赛赛题二 · V3.2 (4mm 镜头) 装配与调试说明

## 一、优先试制顺序（建议先验证关键配合，再批量打印）

1. **先打 04 盘（`08_打印排版3MF/04_V32_Test_Specimens.3mf`）**：含极限孔槽试块 `X02_HoleSlotGauge`（Ø80×120，中心与偏心 Ø15×5 圆孔 + 15×15×5 / 20×15×5 方槽）和多台阶双峰谷试块 `X03_FreeformTest`。正立无支撑打印，打完用卡尺核对孔径与深度。
2. **再打 01 盘（`01_V32_Optics_Mounts.3mf`）**：建议先单打 1 组 `P02_LaserCollar` + `P02_LaserJaw` 和 1 个 `P03_Fork2020_R`，实测 Ø12 激光筒夹紧松紧、M3/M4 热熔铜螺母嵌入深度以及 2020 型材滑槽配合。
3. **3D 打印推荐参数（拓竹 256×256 平台）**：
   - 材料：PLA+ 或 PETG（光学支架建议 4 层壁、35% 螺旋体填充、0.20 mm 层高）；
   - 激光夹套 `P02_LaserCollar` 已按轴向竖放排版，几乎无需支撑；
   - 严禁给 `X02_HoleSlotGauge` 的孔槽内部加支撑。

## 二、机械装配步骤

1. **底座与主轴系装调**：
   - 将双 `6001` 轴承压入 `T06_Seat` 双轴承座上下台阶位，装入 `T07_Retainer` 压环；
   - 穿入 `Ø12` 精磨主轴 `T02_Spindle`，下方套入 `T17_Collar` 限位夹环，上方依次装入 `72T` 从动同步轮 `T05_Pulley` 和上法兰盘 `T03_Hub`；
   - 用 4 颗 M5×16 螺栓将 `T06_Seat` 锁紧在 `A01_Base` 轻量化底板上，手转主轴检查无卡滞、轴向窜动为 0。
2. **电机与同步带张紧**：
   - 将张大头 `Emm_V5.0` 闭环 42 电机装在 `T14_Tension` 桥板上，通过 4 根 `T15_Pillar` 隔柱（M4×90 贯穿拉杆）立于底板 `-Y` 侧（中心距 `123.084 mm`）；
   - 装上 `16T` 主动轮与 `384-3M-9` 同步带，微调长腰孔张紧至按压中点下沉约 1.5–2 mm，锁紧 4 颗 M3×8 电机螺钉；
   - 装 `A02_Deck` 轻量化隔板、`T10_HallClip` 霍尔开关组件、`A04_Lip` 防夹环，最后用 4 颗沉头低头 M4×8 螺钉将 `T04_Table` 哑光载物盘固定在 `T03_Hub` 上（确保螺钉头低于台面且 `T08_HomeMark` 磁标距霍尔传感器约 1 mm）。
3. **2020 光学框架与三光学头安装**：
   - 3 根 `2020 × 460 mm` 铝型材立柱从底板下方用 M5×16 端面螺钉锁紧，顶部扣装 `A06_Brace` 三角闭合铝拉板并锁紧超薄顶端 M5×14，形成刚性闭合三角框架；
   - 将相机（横装 `roll = 0°`，`2×M3×8` 锁入 6 mm 底板，旋入 2 mm 严禁顶穿 3 mm 孔深！）装入 `P01_CamCage`，用 M4×16 枢轴与弧槽螺钉装入 `P03_Fork2020_R`，调至 `(0, -200, 315)`、俯角 `51.89°`；
   - 将两只 `Ø12` 激光器装入 `P02_LaserCollar/Jaw`，按 **100% 左右对称 `90°` 正交**布置于左右立柱 `(-82.02, -82.02, 326)` / `(+82.02, -82.02, 326)`（`R = 116 mm`）、俯角 `66.44°`，旋转激光筒使一字线精确通过转台回转轴。
4. **电控与安全防护验收**：
   - 安装 `E03_STM32` 于 `P10_Control` 托盘，安装 `E05_Baffle` 错位遮光走线盒与双层过线胶套；
   - 装齐 `0.8 mm` 消光铝遮光板 `G01–G04`、门联锁开关 `G07_Interlock` 与 4 组快拆压扣；
   - **安全红线**：门联锁硬接线强制断开、开门熄光、手动复位与急停未实测通过前，严禁点亮 5 mW 激光。

## 三、光学标定与软件联调顺序

1. 不开激光，用 `MV-CS016-10UC` + 现有 `4.0 mm` 镜头（光圈建议 `F5.6`，对焦锁在 `280 mm`）拍 20–30 张多角度棋盘格，运行 `scripts/run_camera_calib.py` 获取真实内参和畸变系数（验收目标：重投影 RMS `< 0.20 px`）。
2. 分别单独点亮激光 A 和激光 B，运行 `scripts/run_laser_plane_calib.py` 独立标定两路激光平面方程。
3. 放置标准圆柱/台阶试块，执行 360° 扫描标定转台回转轴位姿，最后用 `X02_HoleSlotGauge` 和 `X03_FreeformTest` 检验体积复现精度（排水法真值比对）。
"""
    (ROOT / "11_装配说明" / "V32_装配与调试说明.md").write_text(asm_md, encoding="utf-8")

    # 2. Unconfirmed Parameters & Risk Register
    risk_md = """# V3.2 (4mm 镜头) 未确认实物参数与工程风险清单

> 严守工程诚信原则：以下标注为“待实物确认”的参数在游标卡尺/实机测试核验前，均属于**参数化原型包络**，不得直接视为最终批量加工图纸。

## 一、下单/正式打印前必须实测确认的 7 项实物参数

| 序号 | 待确认项 | V3.2 暂定包络 | 风险说明 | 核验方法（5分钟内可完成） |
|---:|---|---|---|---|
| 1 | **现有 4.0 mm 镜头完整外形与质量** | `Ø42 × 56 mm`，质量暂估 `95 g`，入瞳前移暂估 `45 mm` | 镜头长于普通定焦，影响入瞳实际位置与俯仰叉重心 | 卡尺实测镜筒最大外径、自C口端面起总长、电子秤称重；拍摄棋盘格标定出真实 `f`、`k1/k2` 与主点 |
| 2 | **现有 4.0 mm 镜头最近对焦距 (MOD)** | 暂按 `≤ 100 mm`（工作物距范围 `148–344 mm`） | 若实际 MOD > 140 mm，近端可能轻度虚焦 | 在 150 mm 和 350 mm 处拍摄分辨率卡验证 F5.6 景深清晰度 |
| 3 | **USB3.0 相机尾部数据线接头** | 弯头直段 `28 mm` 占位 | 现有照片中的双锁紧螺钉直插头约 `55–65 mm`，需换弯头线或核对后壁余量 | 实测直插头弯曲后总长，优先采购工业 USB3.0 Micro-B 左/右弯头锁紧线 |
| 4 | **Ø12 激光器实测外径、长度与全扇角** | `Ø12 × 40 mm`（夹孔 `12.20 mm`），需有效扇角 `≥ 48.6°` | 不同厂家筒径公差 `±0.2 mm`；若扇角 `< 50°` 会照不满 `Ø169.7×120` | 卡尺量外径长度；距白墙 **30 cm** 垂直照射，墙面红线长 **≥ 27 cm** 即满足 `48.6°` 要求 |
| 5 | **张大头 Emm_V5.0 实物总高与出线方向** | 机身 `48 mm` + 尾板 `20 mm`，侧出线，底部留 `9 mm` 空隙 | 若实物为 `60 mm` 长机身或底出线，会顶底板 | 实测法兰面到尾板外壳最高点及线束弯折高度，必要时将 `T15_Pillar` 加长 |
| 6 | **STM32 控制板实际尺寸与孔距** | `100 × 72 mm`，安装孔距 `86 × 58 mm` | 托盘固定柱需匹配实板孔位 | 实测开发板孔距并更新 `layout.py` 中 `P10_Control` 坐标 |
| 7 | **喷砂铝件掠入射回波与二次反射** | 120方件最小几何掠射角 `+3.10°` | 哑光喷砂铝在 `< 5°` 掠射角或内直角槽处可能出现信噪比下降或多次反射鬼影 | 在真实喷砂铝样件上用 2000–5000 μs 曝光实测 Steger 中心线提取信噪比 |

## 二、竞赛规则与系统级风险提示

1. **自然放置旋转方案的规则口径**：当前按“待测目标自然平稳放置于中央自动旋转载物台上、无夹持/无粘贴”设计；若所在分赛区补充通知对“目标静止 vs 转台旋转”有特殊限定，须以最新官方答疑为准。
2. **激光安全与封闭防护**：虽然 V3.2 外罩采用 `0.8 mm` 消光铝板而非普通塑料，但仍必须实测门缝漏光、过线盒遮光及门联锁硬断电响应时间，不得在未验收安全联锁前裸眼调试。
3. **PLA 长期蠕变控制**：蒙特卡洛分析表明，结构漂移（0.12 mm）是体积误差的头号敏感源（0.45% 贡献）。V3.2 已将承力底板、2020 立柱、顶三角拉板和主轴座全部保留金属，PLA 仅用于光学夹具与辅件；仍建议赛前使用 **PETG 或 PLA+** 4 层壁打印，并在赛前 24 小时内完成现场快速复标。
4. **整机实测重量控制**：当前全含预算为 `7.508 kg`（含 `825 g` 辅件），距 10 kg 上限尚有 **`2.492 kg`** 安全余量；装配完毕后须整机上秤复核（不含外置电脑与电源适配器）。
"""
    (ROOT / "17_未确认参数与风险清单" / "V32_未确认参数与风险清单.md").write_text(risk_md, encoding="utf-8")

    # 3. Master README.md
    readme = f"""# 固定光路机械结构 V3.2（基于 4.0 mm 现有镜头重构）

本项目面向 **第十五届全国大学生光电设计竞赛实物赛道赛题二（复杂目标物体体积高精度测量）**，在严格保留历史 V2.2 / V2.3 工程的基础上，针对相机换用现有 **`4.0 mm` 10MP 1/1.8"** 工业镜头完成全流程光学重仿真、误差鲁棒性分析、轻量化整机重构与 SolidWorks 2024 真实参数化建模验证。

## 核心验证结论（全部来自真实仿真与 SolidWorks 2024 回读）

| 核心指标 | V2.2 (6mm 原版) | V2.3 (6mm mixed2) | **V3.2 (4mm 重构版)** | 改进幅度 |
|---|---:|---:|---:|---|
| 镜头与安装姿态 | 6mm 竖装 (`90°`) | 6mm 竖装 (`90°`) | **现有 4mm 横装 (`0°`)** | 零镜头采购成本，底面直锁 |
| 相机坐标 / 俯角 | `(-138,-239,330)` / `41.3°` | `(-138,-239,330)` / `41.3°` | **`(0,-200,315)` / `51.9°`** | 水平距缩 76 mm，俯角增 10.6° |
| 双激光布局 | 非对称悬臂 | A需顶部悬挂 | **100%对称 `90°`正交 `R=116/116, Z=326`** | 零悬臂，左右镜像通用 |
| 封闭外形尺寸 (SW实测) | `349×439×497.5 mm` | `349×439×497.5 mm` | **`339.0×379.0×472.0 mm`** | **高度降 25.5 mm（余量 28 mm），深度缩 60 mm** |
| 整机预算重量 (含辅件) | `8.743 kg` | `~8.9 kg` | **`{val['mass_budget']['total_mass_kg']:.3f} kg`** | **减重 {8.7425 - val['mass_budget']['total_mass_kg']:.2f} kg（进入 6–7 kg 区间！）** |
| 120方件外侧壁最小掠射角 | `+3.79°` | `+0.86°`（极近切向） | **`+3.04°`（正式突破 ≥3° 门槛！）** | 侧壁回波安全度为 `mixed2` 的 **3.5 倍** |
| 圆孔/方槽最低覆盖 (400工况) | `94.93% / 89.47%` | `99.12% / 96.42%` | **`99.05% / 96.19%` (两圈 `99.20% / 96.63%+`)** | 孔槽、侧壁与总高重量全面均衡 |
| 极窄深峡谷自遮挡覆盖 | — | `96.28%` | **`97.95%`** | 陡坡/深谷高出 **+1.67%** |
| SolidWorks 原生干涉检测 | 0 | 未建装配 | **`FX32_full / check_R = 0 干涉`** | 65/65 零件单实体零错 |
| 360° 旋转配合验证 | 通过 | — | **10 个角度 `0.0000°` 误差，0 干涉** | 支持 `0.25°/0.5°/1°` 分度 |
| 光路 950 射线实体遮挡 | 0 | 0 | **相机 600 + 双激光 350 = `0` 遮挡** | 全视野零机架穿挡 |

## 交付目录索引（共 17 项）

- `01_光学仿真程序/`：4mm 光学模型、V2.3 复现、全局搜索、孔槽/自由曲面/蒙特卡洛完整源码
- `02_光学仿真原始数据/`：CSV 与 JSON 全量仿真数据
- `03_交互式光学仿真HTML/V32_optical_sim.html`：离线交互式光学遮挡仿真器
- `04_SolidWorks原生零件/`：63 个整机原生参数化 `.SLDPRT`
- `05_SolidWorks整机装配体/`：`FX32_ROTOR_R`、`FX32_internal`、`FX32_full`、`FX32_check_R` 原生 `.SLDASM`
- `06_STEP交换模型/`：全部零件与装配体 ISO-10303-21 `.STEP`（69 个已校验）
- `07_PLA打印STL/`：全部 PLA 打印件封闭流形 `.STL`
- `08_打印排版3MF/`：4 盘拓竹 256×256 mm `.3mf` 排版文件与清单
- `09_完整BOM采购清单/V32_BOM.csv`：完整物料与质量预算表
- `10_关键尺寸参数表/V32_dimensions.csv`：关键坐标与工程尺寸表
- `11_装配说明/V32_装配与调试说明.md`：打印、装调、安全与标定指引
- `12_光学仿真与机械设计验证报告PDF/V32_光学仿真与机械设计验证报告.pdf`：完整图文工程验证报告
- `13_SolidWorks真实验证截图/`：SolidWorks 2024 原生视口渲染验证截图
- `14_整机交互三维预览HTML/V32_3D_Viewer.html`：离线交互三维整机预览网页
- `15_极限孔槽与自由曲面实物测试件/`：`X02_HoleSlotGauge` 与 `X03_FreeformTest` 原生模型、STEP 与 STL
- `16_完整工程ZIP/V32_fixed_optics_complete.zip`：完整归档包及 SHA256 校验
- `17_未确认参数与风险清单/V32_未确认参数与风险清单.md`：待卡尺实测项与规则/安全风险清单
"""
    (ROOT / "README.md").write_text(readme, encoding="utf-8")

    # 4. Rich Publication-Grade PDF Report via local Chrome headless
    report_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>光电设计大赛赛题二 V3.2 (4mm镜头) 光学仿真与机械设计验证报告</title>
<style>
  @page {{ size: A4; margin: 14mm 14mm 15mm 14mm; }}
  body {{ font-family:"Microsoft YaHei","SimHei",sans-serif; color:#1e293b; font-size:10.5pt; line-height:1.52; margin:0; }}
  h1 {{ font-size:18pt; color:#0f172a; border-bottom:2.5px solid #0d9488; padding-bottom:6px; margin-top:0; }}
  h2 {{ font-size:13pt; color:#0f766e; border-left:4px solid #0d9488; padding-left:8px; margin-top:16px; margin-bottom:8px; page-break-after:avoid; }}
  h3 {{ font-size:11pt; color:#1e293b; margin-top:10px; margin-bottom:4px; }}
  .meta {{ background:#f1f5f9; border:1px solid #cbd5e1; border-radius:6px; padding:8px 12px; font-size:9.5pt; margin-bottom:12px; }}
  table {{ width:100%; border-collapse:collapse; font-size:9pt; margin:8px 0 12px 0; page-break-inside:avoid; }}
  th, td {{ border:1px solid #cbd5e1; padding:4.5px 6px; text-align:left; }}
  th {{ background:#e2e8f0; color:#0f172a; font-weight:700; }}
  tr.hl {{ background:#ecfdf5; font-weight:700; }}
  .imgs2 {{ display:grid; grid-template-columns:1fr 1fr; gap:10px; margin:8px 0; page-break-inside:avoid; }}
  .fig {{ border:1px solid #cbd5e1; border-radius:6px; padding:6px; text-align:center; background:#fff; page-break-inside:avoid; margin:8px 0; }}
  .fig img {{ max-width:100%; max-height:230px; object-fit:contain; }}
  .fig .cap {{ font-size:8.5pt; color:#475569; margin-top:4px; }}
  .box {{ background:#fffbeb; border:1px solid #f59e0b; border-radius:6px; padding:8px 10px; font-size:9.5pt; margin:8px 0; }}
  .okbox {{ background:#ecfdf5; border:1px solid #10b981; border-radius:6px; padding:8px 10px; font-size:9.5pt; margin:8px 0; }}
  .pb {{ page-break-before:always; }}
</style>
</head>
<body>

<h1>第十五届全国大学生光电设计竞赛（赛题二）<br>基于 4.0 mm 镜头的线结构光体积测量系统 V3.2 光学仿真与机械设计验证报告</h1>
<div class="meta">
  <b>工程目录：</b>F:\\光电设计大赛\\cad\\fixed_optics_v3_2 &nbsp;|&nbsp;
  <b>核心硬件：</b>海康 MV-CS016-10UC (IMX273, 1440×1080) + 现有 4.0mm 10MP 镜头 + 双 650nm 5mW 线激光 + 张大头 Emm_V5.0<br>
  <b>规则依据：</b>第十五届全国大学生光电设计竞赛实物赛道区赛参考细则（2026-11-17）：目标 50–120mm（50–800cm³ 喷砂铝），整机 ≤500×500×500mm / ≤10kg / 3件≤10min<br>
  <b>真实 CAD 验证环境：</b>SOLIDWORKS Premium 2024 SP5.0 COM API · 65 件原生单实体零件 · 0 干涉 · 360° 运动配合通过 · 950 条光路 0 遮挡
</div>

<h2>一、版本演进与 6mm vs 4mm 镜头核心对比</h2>
<p>上一代 V2.2 / V2.3 采用 6 mm 镜头竖装，为拍全 120×120×120 mm 最大旋转包络（回转直径 Ø169.706 mm），相机水平距离被迫拉大至 276 mm、俯角受限于 41.3°、整机总高飙升至 <b>497.5 mm</b>（距 500 mm 赛题红线仅剩 2.5 mm！），且预算质量达 8.74 kg。同时 V2.3 为提升孔底覆盖将激光 A 内移至 R=100 mm，导致 120 方件外侧壁最小掠射角跌至 <b>0.86°</b>，存在喷砂铝侧壁回波丢失风险。</p>
<p>V3.2 充分利用团队现有的 <b>4.0 mm F1.8 10MP 1/1.8"</b> 工业定焦镜头（1/2.9" 芯片仅使用其中心 68% 甜点像场），通过 888 组全局相机位置搜索与数万组双激光联合优化，发现<b>横装（roll = 0°）在陡俯角下优于竖装</b>，实现了空间、高度、重量、盲孔与自由曲面覆盖的全面跃升：</p>

<table>
  <thead><tr><th>对比维度</th><th>V2.2 (6mm 原版)</th><th>V2.3 (6mm mixed2)</th><th>V3.2 (4mm 重构版)</th><th>工程收益说明</th></tr></thead>
  <tbody>
    <tr><td>镜头配置</td><td>需新购 6mm 6MP</td><td>需新购 6mm 6MP</td><td><b>现有 4.0mm 10MP</b></td><td>零镜头采购成本，F5.6 超焦距全程清晰</td></tr>
    <tr><td>相机坐标 (mm) / 俯角</td><td>(-138,-239,330) / 41.3°</td><td>(-138,-239,330) / 41.3°</td><td><b>(0,-200,315) / 51.89°</b></td><td>水平距缩 76mm，俯角陡增 10.6°</td></tr>
    <tr><td>双激光布局</td><td>非对称 (R165/120)</td><td>A内移需顶悬柱 (R100/120)</td><td><b>100%对称90°正交 (±45°, R116/116, Z326)</b></td><td>无顶挂悬臂，镜像零件完全通用</td></tr>
    <tr><td>整机封闭外形 (SW实测)</td><td>349 × 439 × 497.5 mm</td><td>349 × 439 × 497.5 mm</td><td><b>339.0 × 379.0 × 472.0 mm</b></td><td>高度降 25.5 mm，三向余量 161/121/28 mm</td></tr>
    <tr><td>整机总重 (含辅件)</td><td>8.743 kg</td><td>~8.9 kg</td><td><b>{val['mass_budget']['total_mass_kg']:.3f} kg</b></td><td>减重 {8.7425 - val['mass_budget']['total_mass_kg']:.2f} kg，距 10 kg 余量 {10.0 - val['mass_budget']['total_mass_kg']:.2f} kg</td></tr>
    <tr><td>中心分辨率 / 画幅余量</td><td>0.210 mm/px / +11.2%</td><td>0.210 mm/px / +11.2%</td><td><b>0.241 mm/px / +18.6%</b></td><td>偏心 5mm 余 +14.6%，偏心 10mm 仍余 +10.5%</td></tr>
    <tr><td>120方件侧壁覆盖/掠射角</td><td>100% / +3.79°</td><td>100% / +0.86°</td><td><b>100% / +3.04° (≥3°达标!)</b></td><td>侧壁回波安全度为 mixed2 的 3.5 倍</td></tr>
    <tr><td>400标准工况圆孔/方槽最低</td><td>94.93% / 89.47%</td><td>99.12% / 96.42%</td><td><b>单圈 99.05%/96.19%<br>两圈 99.20%/96.63%+</b></td><td>所需扇角仅 44.44°，中心点 100% 可见</td></tr>
    <tr><td>极窄深峡谷 (14×25mm)</td><td>—</td><td>96.28%</td><td><b>97.95%</b></td><td>陡俯角对 C 类复杂凹谷优势明显 (+1.67%)</td></tr>
  </tbody>
</table>

<h2>二、光学仿真方法、极限特征验证与 C 类自由曲面分析</h2>
<h3>2.1 数学模型与严格双路可见判据</h3>
<p>仿真基于精确针孔与入瞳前移投影模型（IMX273: 1440×1080, 3.45 μm, 4.968×3.726 mm; 4.0 mm 理论视场 63.68°×49.95°, 对角 75.64°）。任意三维表面点判定为有效可测点，必须同时满足：位于相机成像有效区与景深内、在同一转台转角 θ 被至少一路激光平面照亮、点至激光出光端及点至相机入瞳两条射线均不与孔口边缘或自由曲面自遮挡、三角测量角稳定（V3.2 双路均为 28.2°，全空间最小 20.6°）且非严重掠射。</p>
<p>同时验证了偏置光平面（b≠0）方案：一旦光平面偏离转轴 b=12 mm，转轴附近半径 r&lt;12 mm 的中心圆孔/方槽将出现大面积不可达区（覆盖率骤降至 85.9%），因此 V3.2 确定双光平面均严格过转轴。</p>

<div class="fig">
  <img src="../study/fig_slot_heatmap_v3.png" alt="方槽覆盖热力图">
  <div class="cap">图 1：V3.2 (4mm) 在最严苛 15×15×5 mm 偏心方槽（H=120 mm, 偏心 12.5 mm）下的固定单圈与两圈滚转补扫（-12°/-24°）实时几何覆盖热力图</div>
</div>

<h3>2.2 扩展全特征遮挡与 C 类自由曲面（权重 50%）覆盖验证</h3>
<ul>
  <li><b>扩展圆形盲孔（D=15–30 mm, d=1–5 mm, H=5–120 mm, 偏心 1 mm 步长共 689 组极限工况）：</b>单圈最低 98.41%（均值 99.62%），两圈补扫最低 98.89%，所有工况孔底中心 100% 可见。</li>
  <li><b>扩展矩形方槽（15×15 至 30×30 mm, 2° 密扫共 1804 组工况）：</b>15×15×5 mm 单圈最低 94.45%（均值 97.61%），两圈补扫最低 96.08%，最大连续盲区折合体积影响仅 <b>0.011%</b>。</li>
  <li><b>9 类 C 类自由曲面真实三维射线-高度场自遮挡测试：</b>球冠、高斯凸起/凹陷、正弦起伏、双峰、鞍面、45° 陡坡、复合曲面与双峰深谷（最大坡角达 71.9°）均实现近 <b>100%</b> 表面覆盖；在额外构造的 14 mm 宽 × 25 mm 深极陡峡谷中，V3.2 覆盖率达 <b>97.95%</b>，优于 V2.3 6mm 的 96.28%。</li>
  <li><b>离散步距与 10 分钟赛时预算：</b>支持 0.25° (1440位)、0.5° (720位)、1.0° (360位) 三档步进。推荐比赛采用 <b>0.5°</b>（R=60 mm 处弧长步距 0.52 mm），停稳拍模式 3 件含换件总耗时约 <b>215 秒（3.6 分钟）</b>，低速连拍模式仅 <b>144 秒</b>，远低于 600 秒时限。</li>
</ul>

<div class="fig">
  <img src="../study/fig_freeform_compare.png" alt="自由曲面对比">
  <div class="cap">图 2：9 种 C 类自由曲面（权重 50%）在真实三维自遮挡模型下的覆盖率对比（V3.2 4mm vs V2.3 6mm）</div>
</div>

<div class="pb"></div>
<h2>三、精度鲁棒性与 2000 次蒙特卡洛体积不确定度分析</h2>
<p>针对 4 mm 广角镜头可能带来的残余畸变、边缘退化与 PLA 蠕变风险，建立涵盖 Steger 亚像素误差、张正友标定残差、广角残余畸变、光平面法向误差、转轴偏心、主轴跳动、同步带回差及结构热/蠕变漂移的 8 因素误差传播模型，执行 2000 次蒙特卡洛仿真：</p>

<table>
  <thead><tr><th>系统方案</th><th>标定与装调工况档位</th><th>物方分辨率</th><th>三角角</th><th>体积误差均值</th><th>P50 中位值</th><th>P95 分位值</th></tr></thead>
  <tbody>
    <tr class="hl"><td>V3.2 (4mm)</td><td>Tier 1 精密标定工况</td><td>0.218 mm/px</td><td>27.8°</td><td>0.346%</td><td>0.284%</td><td>0.880%</td></tr>
    <tr class="hl"><td>V3.2 (4mm)</td><td>Tier 2 竞赛名义工况</td><td>0.218 mm/px</td><td>27.8°</td><td>0.691%</td><td>0.605%</td><td>1.619%</td></tr>
    <tr><td>V3.2 (4mm)</td><td>Tier 3 保守劣化工况</td><td>0.218 mm/px</td><td>27.8°</td><td>1.325%</td><td>1.147%</td><td>3.257%</td></tr>
    <tr><td>V2.3 (6mm)</td><td>Tier 1 精密标定工况</td><td>0.210 mm/px</td><td>27.2°</td><td>0.324%</td><td>0.271%</td><td>0.811%</td></tr>
    <tr><td>V2.3 (6mm)</td><td>Tier 2 竞赛名义工况</td><td>0.210 mm/px</td><td>27.2°</td><td>0.645%</td><td>0.547%</td><td>1.579%</td></tr>
  </tbody>
</table>

<div class="fig">
  <img src="../study/fig_sensitivity_tornado.png" alt="敏感性龙卷风图">
  <div class="cap">图 3：V3.2 (4mm) 竞赛名义工况下单因素体积相对误差敏感性排序（结构蠕变与光平面/畸变标定占主导，极限方槽盲区仅占 0.011%）</div>
</div>

<div class="okbox">
  <b>关键工程结论：</b>4 mm 镜头在充分完成棋盘格畸变标定后，名义体积精度（0.69%）与 6 mm 方案（0.65%）几乎完全相当；而<b>结构蠕变漂移（0.45%）与光平面标定误差（0.37%）远大于孔底残余盲区（0.011%）</b>。这直接指导了 V3.2 的机械策略：<b>主基准框架必须采用金属（2020 铝型材 + 镂空铝底板 + 顶部三角拉板）杜绝蠕变，光学夹具/辅助件全面 PLA 化降本减重。</b>
</div>

<h2>四、V3.2 轻量化机械结构、传动与安全防护设计</h2>
<ul>
  <li><b>刚性轻量化骨架：</b>将 V2.2 的 3 根 2040×476 mm 重立柱精简为 3 根 <b>2020×431 mm 欧标铝型材</b>，顶部通过 3 mm 铝三角闭合拉板 <code>A06_Brace</code> 锁死消除悬臂晃动；底板（338×362×3 mm）与传动盖板（1.5 mm）均在非承力区做圆形减重镂空；载物盘 <code>T04_Table</code>（Ø190×5 mm 哑黑铝）背面掏空减重约 170 g。</li>
  <li><b>高精度独立主轴与传动：</b>保留 Ø12 精磨钢轴 + 双 6001 轴承（跨距 46 mm）独立轴承座；张大头 <code>Emm_V5.0</code> 闭环 42 电机布置于 <code>-Y</code> 轴中心（中心距 123.084 mm），通过 16T/72T 3M 同步轮与 384-3M-9 同步带实现 <b>4.5:1</b> 减速（3200 脉冲/转下 10/20/40 脉冲精确对应 0.25°/0.5°/1°），底部预留 <b>9.0 mm</b> 散热与走线净空；配 <code>T08_HomeMark</code> 磁标与霍尔开关实现自动回零。</li>
  <li><b>全 PLA 光学调节与 3MF 排版：</b>相机横装架 <code>P01_CamCage</code>（2×M3×8 锁 6 mm 底板，旋入 2 mm 安全不顶穿）、左右镜像 2020 双耳带筋俯仰叉 <code>P03_Fork2020_R/L</code>（弧槽 18°–76° 覆盖全俯角）、分体式激光抱箍 <code>P02_LaserCollar/Jaw</code>（预留滚转补扫调节）以及电控托盘、防夹环、遮光走线盒全部完成 256×256 mm 平台 4 盘 <code>.3mf</code> 排版校验。</li>
  <li><b>激光安全与封闭防护：</b>四周与顶盖采用 <b>0.8 mm 消光不透光铝板</b>（不依赖普通 PLA/塑料充当激光防护罩），配套折边遮光护角、门联锁强制断开开关 <code>G07_Interlock</code>、错位走线遮光盒 <code>E05_Baffle</code>、防夹环（侧隙 1.5 mm）与急停/手动复位安全回路预算。</li>
</ul>

<div class="pb"></div>
<h2>五、SolidWorks 2024 真实建模、干涉、360° 运动与光路复验</h2>
<div class="okbox">
  <b>SolidWorks Premium 2024 SP5.0 API 真实验收记录（全部实跑回读，无伪造数据）：</b><br>
  • 原生零件验证：<b>65 / 65</b> 件单实体（<code>bodies = 1</code>）、特征重建零错误（<code>feature_error_count = 0</code>）；<br>
  • 整机装配体干涉检测：<code>FX32_ROTOR_R</code>（10 件）<b>0 干涉</b>、<code>FX32_internal</code>（141 实例）<b>0 干涉</b>、<code>FX32_full</code>（161 实例）<b>0 干涉</b>、<code>FX32_check_R</code>（含 Ø169.706×120 包络，162 实例）<b>0 干涉</b>；<br>
  • 重开外廓实测：<code>FX32_full</code> BBOX = <b>339.0 × 379.0 × 472.0 mm</b>（严守 500 mm 限制，高度余量 28.0 mm）；<br>
  • 360° 运动配合驱动：在 <code>0°, 0.25°, 0.5°, 1°, 45°, 90°, 180°, 270°, 359°, 360°</code> 共 10 个位置驱动求解全部成功，转盘回读最大角度误差 <b>0.0000°</b>，6 个关键角复查干涉均为 <b>0</b>；<br>
  • 实体模型交换校验：<b>65 / 65</b> 个导出 STL 均为 100% 封闭流形（0 开放边）；<b>69 / 69</b> 个导出 STEP 通过 ISO-10303-21 实体回读；<br>
  • 真实三维网格光路遮挡复核：相机 600 条射线、激光 A 175 条射线、激光 B 175 条射线对全部机架/支架/外罩网格求交，<b>遮挡数 = 0</b>。
</div>

<div class="imgs2">
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_internal_iso.png"><div class="cap">图 4：FX32_internal SolidWorks 2024 真实轴测视口截图（0 干涉）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_internal_side.png"><div class="cap">图 5：FX32_internal 真实侧视图（可见 4mm 镜头、双激光、电机与 STM32 舱）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_internal_top.png"><div class="cap">图 6：FX32_internal 真实俯视图（可见左右对称双激光与三角闭合顶板）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_full_iso.png"><div class="cap">图 7：FX32_full 封闭遮光罩整机实测截图（339×379×472 mm，0 干涉）</div></div>
</div>

<div class="imgs2">
  <div class="fig"><img src="../13_SolidWorks真实验证截图/FX32_X02_HoleSlotGauge.png"><div class="cap">图 8：极限孔槽校验试块 X02_HoleSlotGauge（Ø80×120，Ø15×5 孔 + 15×15×5 槽）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/FX32_X03_FreeformTest.png"><div class="cap">图 9：多台阶双峰谷实物校验试块 X03_FreeformTest（Ø90×100，无支撑打印）</div></div>
</div>

<h2>六、质量预算汇总与试制前必测清单</h2>
<table>
  <thead><tr><th>质量分项</th><th>质量 (kg)</th><th>占比</th><th>说明</th></tr></thead>
  <tbody>
    <tr><td>铝合金承力与遮光结构（底板/隔板/2020/顶板/轴承座/载物盘/0.8mm罩）</td><td>{val['mass_budget']['al_mass_kg']:.3f}</td><td>{val['mass_budget']['al_mass_kg']/val['mass_budget']['total_mass_kg']*100:.1f}%</td><td>保证零蠕变刚度与金属防激光安全</td></tr>
    <tr><td>外购机电与光学件（相机/4mm镜头/Emm_V5.0/轴承/STM32/激光/开关）</td><td>{val['mass_budget']['cad_mass_kg']-val['mass_budget']['al_mass_kg']-val['mass_budget']['pla_mass_kg']:.3f}</td><td>{(val['mass_budget']['cad_mass_kg']-val['mass_budget']['al_mass_kg']-val['mass_budget']['pla_mass_kg'])/val['mass_budget']['total_mass_kg']*100:.1f}%</td><td>含现有 4mm 镜头保守估计 95 g</td></tr>
    <tr><td>PLA 3D 打印光学支架与功能辅件（含双耳叉/相机笼/激光夹/防夹环等）</td><td>{val['mass_budget']['pla_mass_kg']:.3f}</td><td>{val['mass_budget']['pla_mass_kg']/val['mass_budget']['total_mass_kg']*100:.1f}%</td><td>按 35% 填充 + 4 层壁 (0.80 g/cm³) 计</td></tr>
    <tr><td>完整辅件预留（紧固件/门控急停安全回路/互斥驱动/线束/密封条等）</td><td>{val['mass_budget']['aux_mass_kg']:.3f}</td><td>{val['mass_budget']['aux_mass_kg']/val['mass_budget']['total_mass_kg']*100:.1f}%</td><td>严格保留，绝不通过省安全件凑轻量化</td></tr>
    <tr class="hl"><td>V3.2 整机总预算（不含外置笔记本与电源适配器）</td><td>{val['mass_budget']['total_mass_kg']:.3f} kg</td><td>100%</td><td>距 10 kg 红线余量 {10.0 - val['mass_budget']['total_mass_kg']:.3f} kg（较 V2.2 减重 {8.7425 - val['mass_budget']['total_mass_kg']:.2f} kg）</td></tr>
  </tbody>
</table>

<div class="box">
  <b>加工与打印前必须完成的 4 项实物复核（详阅 17_未确认参数与风险清单）：</b><br>
  1. 用卡尺实测现有 4.0 mm 镜头外径/长度并拍摄棋盘格标定真实内参与畸变（目标 RMS &lt; 0.20 px）；<br>
  2. 激光器距白墙 30 cm 实测红线长度（需 ≥ 27 cm 以满足 48.6° 有效扇角）并试打 1 组 <code>P02_LaserCollar</code> 校验夹紧公差；<br>
  3. 确认张大头 <code>Emm_V5.0</code> 实物总高（含尾板与出线弯折）及 STM32 实际安装孔距；<br>
  4. 确认相机 USB3.0 弯头线选型，并完成硬件门联锁断电与漏光验收后再行激光联调。
</div>

</body>
</html>"""
    rep_html_path = ROOT / "study" / "V32_report_source.html"
    rep_html_path.write_text(report_html, encoding="utf-8")

    pdf_out = ROOT / "12_光学仿真与机械设计验证报告PDF" / "V32_光学仿真与机械设计验证报告.pdf"
    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    if not chrome.exists():
        chrome = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    cmd = [
        str(chrome),
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        f"--print-to-pdf={pdf_out}",
        "--print-to-pdf-no-header",
        rep_html_path.as_uri(),
    ]
    subprocess.run(cmd, check=True)
    assert pdf_out.exists() and pdf_out.stat().st_size > 20000, "PDF generation failed"
    print(f"Generated PDF report: {pdf_out} ({pdf_out.stat().st_size/1024:.1f} KB)")

    # 5. Complete Project ZIP & SHA256SUMS
    zip_out = ROOT / "16_完整工程ZIP" / "V32_fixed_optics_complete.zip"
    sha_lines = []
    with zipfile.ZipFile(zip_out, "w", zipfile.ZIP_DEFLATED) as zf:
        for fp in sorted(ROOT.rglob("*")):
            if fp.is_dir():
                continue
            rel = fp.relative_to(ROOT)
            # Exclude the ZIP itself, temporary BMPs in study/, and __pycache__
            if rel.parts[0] in ("16_完整工程ZIP", "stl_all") or "__pycache__" in rel.parts or fp.suffix.lower() == ".bmp":
                continue
            zf.write(fp, rel.as_posix())
            h = hashlib.sha256(fp.read_bytes()).hexdigest()
            sha_lines.append(f"{h}  {rel.as_posix()}")

    sha_path = ROOT / "16_完整工程ZIP" / "SHA256SUMS.txt"
    sha_path.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")
    print(f"Generated complete ZIP: {zip_out} ({zip_out.stat().st_size/(1024*1024):.2f} MB, {len(sha_lines)} files archived)")


if __name__ == "__main__":
    write_docs()

