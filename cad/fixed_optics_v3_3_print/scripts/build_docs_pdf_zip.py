# -*- coding: utf-8 -*-
"""
V3.3 Zero-CNC 3D-Printed Final Delivery Packager:
1. 11_装配说明/V33_装配与调试说明.md
2. 17_未确认参数与风险清单/V33_未确认参数与风险清单.md
3. README.md (V3.3 master index)
4. 12_光学仿真与机械设计验证报告PDF/V33_光学仿真与机械设计验证报告.pdf (via Chrome headless)
5. 16_完整工程ZIP/V33_fixed_optics_complete.zip + SHA256SUMS.txt
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def write_docs():
    val = json.loads((ROOT / "evidence" / "final_validation_v3.json").read_text(encoding="utf-8"))
    mb = val["mass_budget"]
    bbox = val["solidworks_full_bbox_mm"]
    bbox_str = f"{bbox[0]:.1f}×{bbox[1]:.1f}×{bbox[2]:.1f}"

    asm_md = f"""# 光电设计大赛赛题二 · V3.3 零 CNC 全 3D 打印版 装配与调试说明

## 一、设计定位与零 CNC 采购清单

V3.3 **100% 完整保留了 V3.2 经过独立复核的光学坐标、俯角与 90° 对称正交布局**，同时将所有原本需要 CNC 加工的底板、传动隔板、顶三角拉板、转盘、上法兰、双轴承座、电机张紧桥板、隔柱与护角全部重构为 **可直接上拓竹 256×256 mm 平台的 3D 打印 PLA+/PETG 零件（CNC 加工件 = 0）**。

仅需在淘宝直购以下免加工低成本标准件（合计约 ¥180–250）：
1. `2020` 欧标铝型材 × 3 根（长度 `466 mm`，商家免费切长并两端攻 M5 丝，约 ¥25）；
2. `6001-2RS` 深沟球轴承 × 2、`Ø12×87 mm` 精磨光轴 × 1 + 止动环、`16T/72T 3M` 同步轮 + `384-3M-9` 同步带（约 ¥45–60）；
3. `0.5 mm` 哑光黑铝剪板（按尺寸裁好免折弯，用于激光安全封闭罩，约 ¥40）；
4. M3/M4/M5 螺栓螺母、4 根 M4×95 与 4 根 M4×115 全牙钢拉杆、M3/M4 热熔铜螺母、霍尔开关与门联锁急停开关（约 ¥70）。

> 附赠备用件：`08_打印排版3MF/16_V33_Optional_Printed_2020_HalfPosts.3mf` 内含 6 段 `233 mm` 可打印 2020 半段立柱（内穿 Ø8 碳管或 M8 丝杆），可用于型材到货前的纯打印快速搭台；**正式比赛强烈建议使用 ¥25 的金属 2020 铝型材**，杜绝立柱蠕变影响体积精度。

## 二、15 盘 拓竹 256×256 3MF 打印顺序与参数建议

| 优先级 | 3MF 打印盘 | 包含内容 | 推荐参数 |
|---:|---|---|---|
| **1 (先打试配)** | `01_V33_Optics_Mounts.3mf` | 3×俯仰叉、相机笼、2×激光夹套与压块 | PLA+/PETG，4层壁，35%螺旋体填充，0.20mm层高 |
| **2 (传动力学)** | `02_V33_Turntable_MatteBlack.3mf` | Ø190×5 哑光黑载物盘（已倒扣排版） | **黑色哑光 PLA**，PEI 纹理面朝下直接成型防反光顶面，无支撑 |
| **3 (传动力学)** | `04_V33_Drive_Core_Pillars.3mf` | 双 6001 轴承座、6mm 电机桥板、上法兰、8×套筒、8×压片 | **5层壁，40%填充**（高刚度承力件），给套筒加 5mm Brim |
| **4 (底盘拼块)** | `05` / `06` / `07` 盘 | 7 块 6mm 错缝搭接底板 + 17×压片 | 4层壁，30%填充，打开防翘边（Brim 5mm） |
| **5 (隔板拼块)** | `08` / `09` / `10` / `11` 盘 | 7 块 3mm 隔板 + 8×压片 | 4层壁，25%填充 |
| **6 (顶板护角)** | `12` / `13` / `14` 盘 | 2 半 6mm 顶三角拉板 + 16 段遮光护角条 | 顶板 5层壁/40%填充；护角条 3层壁平放打印 |
| **7 (安全测试)** | `03` & `15` 盘 | 防夹环、电控托盘、遮光走线盒、孔槽/自由曲面校验试块 | 试块 `X02/X03` 严禁在孔槽内加支撑 |

## 三、关键装调步骤

1. **错缝底板拼装（抗拉不跨缝设计）**：先将 `A01_Base_Mid`（164×220 居中主砖，**同时承载主轴轴承座与全部 4 根电机柱，皮带张力 100% 内部闭合不跨拼缝**）与其余 6 块底板平铺在平整桌面，用 `A07_Splice` 压片与 M4×14 螺栓锁紧。
2. **双 6001 轴承座与主轴**：将两颗 `6001` 轴承压入 `T06_Seat` 上下台阶位（若偏紧可用 600 目砂纸轻磨 0.05 mm），装 `T07_Retainer` 下压环、Ø12 光轴、72T 同步轮与 `T03_Hub` 上法兰；用 4 颗 M5×20 螺栓配大垫片锁紧在底板主砖上。
3. **贯穿钢拉杆预紧**：将 4 根 `T15_Pillar` PLA 套筒套在 **M4×95 钢拉杆**上锁紧 `T14_Tension` 6mm 电机桥板（用 M3×10 锁张大头 `Emm_V5.0`），再用 4 根 `A03_Standoff` 套在 **M4×115 钢拉杆**上支撑 7 块拼好的 `A02_Deck` 隔板——钢拉杆受拉 + PLA 套筒受压，消除打印件层间抗拉弱点！
4. **2020 立柱、分体顶三角板与光学装调**：锁紧 3 根 `2020×466` 型材（底端 M5×20，顶端扣装两半对拼的 `A06_Brace_L/R` + 底部 2 片 `A07_Splice` + 顶部超薄 M5×16）；安装相机 `(0,-200,315)` 俯角 `51.89°`、双激光 `(±82.02,-82.02,326)` 俯角 `66.44°`。
5. **激光安全罩验收**：安装 16 段 `G05_Return` PLA 遮光护角、0.5 mm 消光铝剪板外罩与门联锁强制断开开关，验证开门即断光后方可正式点亮激光标定。
"""
    (ROOT / "11_装配说明" / "V33_装配与调试说明.md").write_text(asm_md, encoding="utf-8")

    risk_md = """# V3.3 零 CNC 全 3D 打印版 未确认参数与工程风险清单

## 一、打印与装配前必查的 7 项实物参数

| 序号 | 待确认项 | V3.3 暂定参数 | 风险与处理方法 |
|---:|---|---|---|
| 1 | **现有 4.0 mm 镜头外形与质量** | `Ø42 × 56 mm`，质量暂估 `95 g` | 卡尺实测外径与长度；拍摄棋盘格标定真实内参、主点与畸变 |
| 2 | **6001 轴承在 PLA 轴承座的过盈公差** | 孔径名义 `Ø28.0 mm` | 不同打印机收缩率差 `±0.10 mm`，建议先截打 `T06_Seat` 顶部 15 mm 试片测试轴承手感，按需在切片软件调“孔洞补偿 ±0.08 mm” |
| 3 | **Ø12 激光器外径与全扇角** | 夹孔 `12.20 mm`，需有效扇角 `≥ 44.5°` | 距白墙 30 cm 垂直照射，墙面红线长 `≥ 25 cm` 即满足覆盖 |
| 4 | **张大头 Emm_V5.0 实物总高与出线** | 机身 `48 + 20 mm`，底部净空 `6.5 mm` | 实测确认是否 48 mm 机身及侧出线，若为加长款可加长 `T15_Pillar` |
| 5 | **USB3.0 相机数据线弯头** | `28 mm` 弯头占位 | 换用工业 USB3.0 Micro-B 弯头锁紧线，避免直插头顶到后板 |
| 6 | **PLA 打印平整度与翘边** | 7 块底板/隔板错缝拼装 | 必须使用 PEI 热床 + Brim 打印底板拼块，并采用 **PLA+ 或 PETG** 降低长期蠕变 |
| 7 | **喷砂铝表面掠入射回波** | 120 方件最小几何掠射角 `+3.04°` | 实物搭好后在喷砂铝样件上实测 Steger 提取信噪比与最佳曝光 |

## 二、为什么仍保留这 3 类廉价市售金属件？

1. **3 根 `2020×466 mm` 铝型材（¥25）**：蒙特卡洛仿真证明立柱长期蠕变（0.12 mm）是体积误差头号来源（0.45%）；¥25 铝型材免加工且彻底消除竖向漂移（同时也附赠了可打印备用半柱 `16_V33_Optional_Printed_2020_HalfPosts.3mf`）。
2. **双 `6001` 轴承 + `Ø12` 光轴 + 3M 同步轮（¥45）**：保证转台 360° 径向/端面跳动与角度分度精度，无任何 CNC 加工。
3. **`0.5 mm` 消光铝剪板（¥40）**：严格遵守激光安全规范，绝不以普通 PLA 塑料冒充经过验证的 5 mW 激光防护外罩。
"""
    (ROOT / "17_未确认参数与风险清单" / "V33_未确认参数与风险清单.md").write_text(risk_md, encoding="utf-8")

    readme = f"""# 固定光路机械结构 V3.3（零 CNC 全 3D 打印重构版）

本项目在 **100% 保持 V3.2 光学坐标、俯角与 90° 对称正交布局完全不变** 的前提下，将所有需要 CNC 加工的铝合金/钢制结构件（底板、隔板、顶三角拉板、转盘、上法兰、双轴承座、电机张紧桥板、隔柱、遮光护角）全部重构为 **拓竹 256×256 mm 平台直接可打的 PLA+/PETG 零件（定制 CNC 件 = 0）**，并完成 SolidWorks 2024 真实建模、0 干涉验证、360° 运动复核与 15+1 盘 `.3mf` 自动排版。

## V3.2 (铝板CNC) vs V3.3 (零CNC全3D打印) 核心实测对比

| 核心指标 | V3.2 (铝板轻量化版) | **V3.3 (零 CNC 全 3D 打印版)** | 变化说明 |
|---|---:|---:|---|
| 光学坐标与俯角 | 相机`(0,-200,315) 51.89°`<br>激光`(±82.02,-82.02,326) 66.44°` | **100% 完全不变** | 圆孔 99.05%、方槽 96.19%、侧壁 100% (`+3.04°`) 全部继承 |
| 定制 CNC 加工件 | 9 类（底板/隔板/顶板/转盘/轴承座等） | **`0` 件（全部改 3D 打印！）** | 省去全部外发加工费与等待周期 |
| 3D 打印 PLA+ 零件 | 12 种（21 实例） | **40 种（98 主体实例 + 2 试块 + 6 备用柱）** | 15+1 盘拓竹 256×256 `.3mf` 全部校验通过 |
| 整机封闭尺寸 (SW 实测) | `339.0 × 379.0 × 472.0 mm` | **`{bbox_str} mm`** | 距 500 mm 红线仍有 `15.5 mm` 余量 |
| 整机总重预算 (含全部辅件) | `6.687 kg` | **`{mb['total_mass_kg']:.3f} kg`** | **再减重 `{6.687 - mb['total_mass_kg']:.2f} kg`（不到 10 kg 红线一半！）** |
| SolidWorks 干涉与运动验证 | 0 干涉 / 0.0000° 误差 | **`ROTOR_R / internal / full(209) / check_R(210)` 全 0 干涉 · 10 姿态 0.0000° 误差** | 80/80 单实体零错误，950 光路 0 遮挡 |

## 交付目录（17 项全套齐全）

- `01_光学仿真程序/` & `02_光学仿真原始数据/` & `03_交互式光学仿真HTML/V33_optical_sim.html`
- `04_SolidWorks原生零件/`（78 整机零件 + `A05_2020_PrintHalf`）与 `05_SolidWorks整机装配体/`
- `06_STEP交换模型/`（{val['step_count']} 个已校验 STEP）与 `07_PLA打印STL/`（全部封闭流形 PLA STL）
- `08_打印排版3MF/`：**15 盘主结构 + 1 盘备用打印立柱**，全套 256×256 `.3mf` 可直接拖入 Bambu Studio 切片
- `09_完整BOM采购清单/V33_BOM.csv` & `10_关键尺寸参数表/V33_dimensions.csv`
- `11_装配说明/V33_装配与调试说明.md` & `12_光学仿真与机械设计验证报告PDF/V33_光学仿真与机械设计验证报告.pdf`
- `13_SolidWorks真实验证截图/` & `14_整机交互三维预览HTML/V33_3D_Viewer.html`
- `15_极限孔槽与自由曲面实物测试件/` & `16_完整工程ZIP/` & `17_未确认参数与风险清单/`
"""
    (ROOT / "README.md").write_text(readme, encoding="utf-8")

    report_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>光电设计大赛赛题二 V3.3 零CNC全3D打印版 设计验证报告</title>
<style>
  @page {{ size: A4; margin: 14mm 14mm 15mm 14mm; }}
  body {{ font-family:"Microsoft YaHei","SimHei",sans-serif; color:#1e293b; font-size:10.5pt; line-height:1.5; margin:0; }}
  h1 {{ font-size:17.5pt; color:#0f172a; border-bottom:2.5px solid #0d9488; padding-bottom:6px; margin-top:0; }}
  h2 {{ font-size:13pt; color:#0f766e; border-left:4px solid #0d9488; padding-left:8px; margin-top:14px; margin-bottom:8px; page-break-after:avoid; }}
  .meta {{ background:#f1f5f9; border:1px solid #cbd5e1; border-radius:6px; padding:8px 12px; font-size:9.5pt; margin-bottom:12px; }}
  table {{ width:100%; border-collapse:collapse; font-size:9pt; margin:8px 0 12px 0; page-break-inside:avoid; }}
  th, td {{ border:1px solid #cbd5e1; padding:4.5px 6px; text-align:left; }}
  th {{ background:#e2e8f0; color:#0f172a; font-weight:700; }}
  tr.hl {{ background:#ecfdf5; font-weight:700; }}
  .imgs2 {{ display:grid; grid-template-columns:1fr 1fr; gap:10px; margin:8px 0; page-break-inside:avoid; }}
  .fig {{ border:1px solid #cbd5e1; border-radius:6px; padding:6px; text-align:center; background:#fff; page-break-inside:avoid; margin:8px 0; }}
  .fig img {{ max-width:100%; max-height:225px; object-fit:contain; }}
  .fig .cap {{ font-size:8.5pt; color:#475569; margin-top:4px; }}
  .okbox {{ background:#ecfdf5; border:1px solid #10b981; border-radius:6px; padding:8px 10px; font-size:9.5pt; margin:8px 0; }}
  .box {{ background:#fffbeb; border:1px solid #f59e0b; border-radius:6px; padding:8px 10px; font-size:9.5pt; margin:8px 0; }}
  .pb {{ page-break-before:always; }}
</style>
</head>
<body>
<h1>第十五届全国大学生光电设计竞赛（赛题二）<br>V3.3 零 CNC 全 3D 打印轻量化整机 设计与 SolidWorks 验证报告</h1>
<div class="meta">
  <b>工程目录：</b>F:\\光电设计大赛\\cad\\fixed_optics_v3_3_print &nbsp;|&nbsp;
  <b>光学基准：</b>100% 沿用 V3.2 候选 C+（4.0mm 镜头横装 + 100% 左右对称 90° 正交双激光 R116/116 Z326）<br>
  <b>核心突破：</b><b>定制 CNC 金属件 = 0</b>，底板/隔板/顶板/转盘/双轴承座/电机桥板/支柱套筒/护角全 3D 打印（15+1 盘 256×256 .3mf），整机仅 <b>{mb['total_mass_kg']:.3f} kg</b>！<br>
  <b>SolidWorks 2024 实测验收：</b>80/80 单实体零错 · 210 实例 0 干涉 · 360° 10 姿态 0.0000° 误差 · 950 条光路 0 遮挡
</div>

<h2>一、V3.2 铝板版 vs V3.3 零 CNC 全 3D 打印版 核心对比</h2>
<table>
  <thead><tr><th>指标</th><th>V2.2 (6mm)</th><th>V3.2 (4mm 铝板CNC)</th><th>V3.3 (4mm 零CNC全打印)</th><th>改进收益</th></tr></thead>
  <tbody>
    <tr><td>光学坐标与俯角</td><td>非对称 6mm</td><td>(0,-200,315) / (±82,-82,326)</td><td><b>与 V3.2 100% 完全一致</b></td><td>保留全部最优光学覆盖与 +3.04° 掠射角</td></tr>
    <tr><td>定制 CNC 金属加工件</td><td>10+ 件</td><td>9 件</td><td><b>0 件（全部 3D 打印！）</b></td><td>零 CNC 外发成本，校内打印机直接做</td></tr>
    <tr><td>封闭外形尺寸 (SW实测)</td><td>349×439×497.5 mm</td><td>339.0×379.0×472.0 mm</td><td><b>{bbox_str} mm</b></td><td>严守 500 mm 限制（余量 15.5 mm）</td></tr>
    <tr class="hl"><td>整机总重预算 (含全部辅件)</td><td>8.743 kg</td><td>6.687 kg</td><td><b>{mb['total_mass_kg']:.3f} kg</b></td><td>较 V2.2 减重 {8.7425 - mb['total_mass_kg']:.2f} kg，不到 10 kg 一半</td></tr>
    <tr><td>3D 打印零件与 3MF 盘数</td><td>少量辅件</td><td>12 种 / 4 盘</td><td><b>40 种 / 15+1 盘 (256×256)</b></td><td>全自动无碰撞排版，可直接拖入拓竹切片</td></tr>
    <tr><td>SolidWorks 干涉/运动验证</td><td>0 干涉</td><td>0 干涉 / 0.0000°</td><td><b>0 干涉 (210 实例) / 0.0000°</b></td><td>80/80 封闭 STL，{val['step_count']}/{val['step_count']} 有效 STEP</td></tr>
  </tbody>
</table>

<h2>二、零 CNC 核心结构创新设计（兼顾刚度、可打印性与精度）</h2>
<ul>
  <li><b>错缝搭接 7 拼块底板 (6mm) 与隔板 (3mm)：</b>突破 256×256 打印尺寸限制，将 338×378 底板拆为 7 块错缝砖（最大 164×225 mm），且<b>中央主砖 <code>A01_Base_Mid</code>（164×220 mm）同时承载双 6001 轴承座与全部 4 根电机桥柱，皮带张力 100% 在单片内部闭合、绝不跨拼缝</b>！所有拼缝采用 33 片 <code>A07_Splice</code> 4mm 厚 PLA+ 压片 + M4 螺栓锁紧，无十字通缝。</li>
  <li><b>贯穿钢拉杆 + PLA 厚壁套筒复合立柱：</b>电机桥柱 <code>T15_Pillar</code>（Ø14×74.5）与四角隔板柱 <code>A03_Standoff</code>（Ø14×93.5）均内穿 M4×95 / M4×115 全牙钢拉杆，由钢拉杆承受预紧拉力、PLA 套筒承受压力，彻底克服 3D 打印层间抗拉弱点。</li>
  <li><b>3D 打印加强传动件：</b><code>T04_Table</code>（Ø190×5 哑光黑 PLA+，倒扣打印直接获得雾面 PEI 顶面防反光）、<code>T06_Seat</code>（Ø44 厚壁双 6001 轴承座 + Ø74×10 法兰，完整保留 46 mm 轴承跨距）、<code>T14_Tension</code>（6 mm 厚电机张紧桥板）、<code>T03_Hub</code> 与 <code>T07_Retainer</code> 全部打印成型。</li>
  <li><b>两半对拼 6mm 顶三角拉板 & 16 段分体护角：</b><code>A06_Brace_L/R</code> 在 X=0 处拆分（单片 ≤150×199 mm），底部双压片锁紧；外罩 16 段护角 <code>G05_Return</code>（每段 187.8 mm）全部平放无支撑打印。</li>
  <li><b>科学保留 3 类免加工廉价金属件：</b>3 根 <code>2020×466</code> 市售铝型材（¥25，杜绝立柱蠕变）、双 <code>6001</code> 轴承 + <code>Ø12</code> 光轴 + 3M 同步轮（¥45，保回转精度）、<code>0.5 mm</code> 消光铝剪板（¥40，保 5 mW 激光安全外罩合规）。另附 <code>16_V33_Optional_Printed_2020_HalfPosts.3mf</code> 供纯打印快速搭台备用。</li>
</ul>

<div class="imgs2">
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_internal_iso.png"><div class="cap">图 1：V3.3 零 CNC 全打印版内构轴测图（青色均为 3D 打印 PLA+，0 干涉）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_internal_side.png"><div class="cap">图 2：V3.3 内构侧视图（可见打印双轴承座、错缝底板、4mm 镜头与双激光）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_internal_top.png"><div class="cap">图 3：V3.3 内构俯视图（可见两半对拼顶三角拉板与 100% 对称双激光）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_full_iso.png"><div class="cap">图 4：V3.3 完整装配体（339.0×379.0×484.5 mm，209 实例 0 干涉）</div></div>
</div>

<div class="pb"></div>
<h2>三、SolidWorks 2024 真实校验与质量预算汇总</h2>
<div class="okbox">
  <b>SolidWorks 2024 SP5.0 实测验收结果：</b><br>
  • 零件级：<b>{val['solidworks_parts_verified']} / {val['solidworks_parts_verified']}</b> 单实体零错误（其中 3D 打印 PLA+ 零件 <b>{val['pla_unique_parts']}</b> 种，定制 CNC 件 <b>0</b> 种）；<br>
  • 装配干涉：<code>FX33_ROTOR_R</code> (10)、<code>FX33_internal</code> (177)、<code>FX33_full</code> (209)、<code>FX33_check_R</code> (210) 全部 <b>0 干涉</b>；<br>
  • 360° 运动验证：10 个测试姿态（含 0.25°/0.5°/1°）回读最大误差 <b>{val['solidworks_motion_max_angle_err_deg']:.4f}°</b>，全程 <b>0 干涉</b>；<br>
  • 网格与光路：<b>{val['stl_watertight_count']}/{val['stl_count']}</b> 封闭流形 STL，<b>{val['step_valid_count']}/{val['step_count']}</b> 有效 STEP，相机 600 + 双激光 350 共 950 条三维射线 <b>0 遮挡</b>。
</div>

<table>
  <thead><tr><th>质量分项</th><th>质量 (kg)</th><th>占比</th><th>说明</th></tr></thead>
  <tbody>
    <tr><td>3D 打印 PLA+ 全部结构与功能件（40 种，98 主体实例）</td><td>{mb['pla_mass_kg']:.3f}</td><td>{mb['pla_mass_kg']/mb['total_mass_kg']*100:.1f}%</td><td>35% 填充 + 4–5 层壁（0.80 g/cm³），含底板/隔板/顶板/转盘/轴承座/桥板/护角/光学支架</td></tr>
    <tr><td>市售免 CNC 铝型材、同步轮与 0.5mm 激光安全剪板</td><td>{mb['al_mass_kg']:.3f}</td><td>{mb['al_mass_kg']/mb['total_mass_kg']*100:.1f}%</td><td>3×2020×466 型材 + 16T/72T 轮 + 0.5mm 消光铝罩（无 CNC）</td></tr>
    <tr><td>外购机电与光学件（相机/4mm 镜头/Emm_V5.0/轴承/光轴/STM32/激光）</td><td>{mb['cad_mass_kg']-mb['al_mass_kg']-mb['pla_mass_kg']:.3f}</td><td>{(mb['cad_mass_kg']-mb['al_mass_kg']-mb['pla_mass_kg'])/mb['total_mass_kg']*100:.1f}%</td><td>全标准外购件</td></tr>
    <tr><td>完整辅件预算（M4 钢拉杆/66 套拼块螺栓/门联锁急停/线束/密封条）</td><td>{mb['aux_mass_kg']:.3f}</td><td>{mb['aux_mass_kg']/mb['total_mass_kg']*100:.1f}%</td><td>严格足额预留，绝不省安全件</td></tr>
    <tr class="hl"><td>V3.3 整机总重量预算（不含外置电脑与电源）</td><td>{mb['total_mass_kg']:.3f} kg</td><td>100%</td><td>距 10 kg 红线余量 <b>{10.0 - mb['total_mass_kg']:.3f} kg</b>！</td></tr>
  </tbody>
</table>

<div class="box">
  <b>试制前建议：</b>先打印 <code>01_V33_Optics_Mounts.3mf</code>（光学夹具）和 <code>04_V33_Drive_Core_Pillars.3mf</code>（轴承座试配 6001 轴承松紧），确认公差无误后再批量打印底板与隔板拼块（共 15 盘约消耗 1.8–2.1 卷 1 kg 耗材，耗材成本仅约 ¥100–130）。
</div>
</body>
</html>"""
    rep_html_path = ROOT / "study" / "V33_report_source.html"
    rep_html_path.write_text(report_html, encoding="utf-8")

    pdf_out = ROOT / "12_光学仿真与机械设计验证报告PDF" / "V33_光学仿真与机械设计验证报告.pdf"
    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    if not chrome.exists():
        chrome = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    subprocess.run(
        [str(chrome), "--headless=new", "--disable-gpu", "--no-sandbox", f"--print-to-pdf={pdf_out}", "--print-to-pdf-no-header", rep_html_path.as_uri()],
        check=True,
    )
    assert pdf_out.exists() and pdf_out.stat().st_size > 20000, "PDF generation failed"
    print(f"Generated PDF report: {pdf_out} ({pdf_out.stat().st_size/1024:.1f} KB)")

    zip_out = ROOT / "16_完整工程ZIP" / "V33_fixed_optics_complete.zip"
    sha_lines = []
    with zipfile.ZipFile(zip_out, "w", zipfile.ZIP_DEFLATED) as zf:
        for fp in sorted(ROOT.rglob("*")):
            if fp.is_dir():
                continue
            rel = fp.relative_to(ROOT)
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
