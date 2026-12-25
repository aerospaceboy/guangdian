# -*- coding: utf-8 -*-
"""
V3.5 Zero-CNC 3D-Printed Final Delivery Packager:
1. 11_装配说明/V35_装配与调试说明.md
2. 17_未确认参数与风险清单/V35_未确认参数与风险清单.md
3. README.md (V3.5 master index)
4. 12_光学仿真与机械设计验证报告PDF/V35_光学仿真与机械设计验证报告.pdf (via Chrome headless)
5. 16_完整工程ZIP/V35_fixed_optics_complete.zip + SHA256SUMS.txt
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
    audit = json.loads((ROOT/"evidence"/"print_audit.json").read_text("utf8"))
    mb = val["mass_budget"]
    bbox = val["solidworks_full_bbox_mm"]
    bbox_str = f"{bbox[0]:.1f}×{bbox[1]:.1f}×{bbox[2]:.1f}"

    asm_md = f"""# 光电设计大赛赛题二 · V3.5 精简 4 块 2×2 底盘（零 CNC 全 3D 打印 + M6 端孔）装配说明

## 补打与装配

- 保留 01 盘及旧 04 盘的 T14、T07、4 根 A03、8 片 A07。04B 是补丁，已有上述零件无需再打完整 04。首次打印使用新版 04 即可。
- 04B 包含 T06、T03、4 根 70.5 mm T15、2 件 2 mm T19（一用一备）。02 盘配合端压螺钉，14 盘更新试块。3 根 2020×466 立柱、M6 端孔、四块底板和四块隔板保持原位。
- 先试打轴承孔和开口法兰。S6001-2Z 双轴承跨距 46 mm，SCCAW-Φ12×20×8 固定环在下端，上轴承与 72T 轮间只装一只 T19。光轴模型的 Ø18 台阶表示该隔套，不加工轴肩。实购 3M72-11AF-P12、3M16-11AF 及盖茨 384-3M-9 保持原位置。
- 先装隔板再装法兰。先将 4 颗对边 7、高 3.2 mm 的 M4 螺母预置在底面 7.3 mm 六角槽并临时防脱。轴端与法兰上表面齐平，侧锁 M4×16（头径不超过 7 mm）配第五颗螺母，螺母上下两面须平行于台面。检查夹缝仍有余量。台面定位凸台落入 Ø16.4 沉台，4 颗低头 M4×8 交叉拧紧。
- GCr15 Ø12×100 轴端与法兰顶面均在 Z=-5 mm。中心 M8 经台面 Ø8.6 孔进入轴内牙。螺钉按 Ø16×3 超薄头 M8×10 建模，沉孔深 3.25 mm，理论旋入 8.25 mm，轴孔仅为螺纹包络。实测有效牙深、头高及不顶底后再紧固。不能以模型代替防滑和承载试验。
- 先断电手转检查摩擦和磁标间隙。随后验证端跳、径跳、满载角度重复性、开门断光、急停与复位。网格公差见 evidence/print_audit.json，实打印件需另测。
"""
    (ROOT / "11_装配说明" / "V35_装配与调试说明.md").write_text(asm_md, encoding="utf-8")

    risk_md = """# V3.5 零 CNC 全 3D 打印版 未确认参数与工程风险清单

## 一、打印与装配前必查的 7 项实物参数

| 序号 | 待确认项 | V3.5 暂定参数 | 风险与处理方法 |
|---:|---|---|---|
| 1 | **现有 4.0 mm 镜头外形与质量** | `Ø42 × 56 mm`，质量暂估 `95 g` | 真实内参已标定。待卡尺核对外径、长度及锁焦状态 |
| 2 | **6001 轴承在 PLA 轴承座的过盈公差** | 孔径名义 `Ø28.10 mm` | 不同打印机收缩率差 `±0.10 mm`，建议先截打 `T06_Seat` 顶部 15 mm 试片测试轴承手感，按需在切片软件调“孔洞补偿 ±0.08 mm” |
| 3 | **Ø12 激光器外径与全扇角** | 夹孔 `12.20 mm`，需有效扇角 `≥ 44.5°` | 距白墙 30 cm 垂直照射，墙面红线长 `≥ 25 cm` 即满足覆盖 |
| 4 | **张大头 Emm_V5.0 实物总高与出线** | 机身 `48 + 20 mm`，底部净空 `2.5 mm` | 实测确认是否 48 mm 机身及侧出线，不得改动 70.5 mm 的 T15，若不符请暂停并复核安装净空 |
| 5 | **USB3.0 相机数据线弯头** | `28 mm` 弯头占位 | 换用工业 USB3.0 Micro-B 弯头锁紧线，避免直插头顶到后板 |
| 6 | **PLA 打印平整度与翘边** | 4 块 2×2 错缝底板/隔板拼装 | 必须使用 PEI 热床 + Brim 打印大底板拼块，并采用 **PLA+ 或 PETG** 降低长期蠕变 |
| 7 | **喷砂铝表面掠入射回波** | 120 方件最小几何掠射角 `+3.04°` | 实物搭好后在喷砂铝样件上实测 Steger 提取信噪比与最佳曝光 |

## 二、为什么仍保留这 3 类廉价市售金属件？

1. **3 根 `2020×466 mm` 铝型材（¥25，中心孔 Ø5.0 攻 M6 丝）**：蒙特卡洛仿真证明立柱长期蠕变（0.12 mm）是体积误差头号来源（0.45%）；¥25 铝型材免加工，漂移仍需实测（同时也附赠了可打印备用半柱 `15_V35_Optional_Printed_2020_HalfPosts.3mf`）。
2. **双 `6001` 轴承 + `Ø12` 光轴 + 3M 同步轮（¥45）**：径向/端面跳动与角度分度精度待测，无任何 CNC 加工。
3. **`0.5 mm` 消光铝剪板（¥40）**：遮光和门联锁仍需实测。
"""
    (ROOT / "17_未确认参数与风险清单" / "V35_未确认参数与风险清单.md").write_text(risk_md, encoding="utf-8")

    readme = f"""# 固定光路机械结构 V3.5（精简 4 块 2×2 错缝底盘 · 全 M6 立柱端孔 · 零 CNC 全 3D 打印版）

本项目在 **100% 保持 V3.2 光学坐标、俯角与 90° 对称正交布局完全不变** 的前提下，将底板与隔板各精简为 **4 块 2×2 错缝大板**（压片由 33 片精简至 **23 片**，四角脚垫与立柱 100% 实板落地，2020 端孔全面升级为 **M6 `Ø6.5 mm`**），完成 SolidWorks 2024 真实建模、0 干涉验证、360° 运动复核与 **14+1 盘及 04B 补丁** `.3mf` 自动排版。

{asm_md[asm_md.index("## 补打"):]}
## V3.2 (铝板CNC) vs V3.5 (4 块 2×2 零CNC全打印) 核心实测对比

| 核心指标 | V3.2 (铝板轻量化版) | **V3.5 (4 块 2×2 零 CNC 全打印版)** | 变化说明 |
|---|---:|---:|---|
| 光学坐标与俯角 | 相机`(0,-200,315) 51.89°`<br>激光`(±82.02,-82.02,326) 66.44°` | **100% 完全不变** | 圆孔 99.05%–99.10%、方槽 96.19%–96.30%、侧壁 100% (`+3.04°`) 全部继承 |
| 定制 CNC 加工件 | 9 类（底板/隔板/顶板/转盘/轴承座等） | **`0` 件（全部改 3D 打印！）** | 省去全部外发加工费与等待周期 |
| 3D 打印 PLA+ 零件 | 12 种（21 实例） | **35 种（82 主体实例 + 2 隔套 + 2 试块 + 6 备用柱）** | **14+1 盘及 04B 补丁**拓竹 256×256 `.3mf` 全部校验通过 |
| 整机封闭尺寸 (SW 实测) | `339.0 × 379.0 × 472.0 mm` | **`{bbox_str} mm`** | 距 500 mm 限制仍有 `15.5 mm` 余量 |
| 整机总重预算 (含全部辅件) | `6.687 kg` | **`{mb['total_mass_kg']:.3f} kg`** | **再减重 `{6.687 - mb['total_mass_kg']:.2f} kg`（距 10 kg 余 `{10.0 - mb['total_mass_kg']:.2f} kg`）** |
| SolidWorks 干涉与运动验证 | 0 干涉 / 0.0000° 误差 | **`ROTOR_R(17) / internal(161) / full(193) / check_R(194)` 全 0 干涉 · 10 姿态 0.0000° 误差** | 78/78 单实体零错误，950 光路 0 遮挡 |

## 交付目录（17 项全套齐全）

- `01_光学仿真程序/` & `02_光学仿真原始数据/` & `03_交互式光学仿真HTML/V35_optical_sim.html`
- `04_SolidWorks原生零件/`（76 整机零件含 `A05_2020_PrintHalf`）与 `05_SolidWorks整机装配体/`
- `06_STEP交换模型/`（{val['step_count']} 个已校验 STEP）与 `07_PLA打印STL/`（全部封闭流形 PLA STL）
- `08_打印排版3MF/`：**14 盘主结构 + 1 盘备用打印立柱**，全套 256×256 `.3mf` 可直接拖入 Bambu Studio 切片
- `09_完整BOM采购清单/V35_BOM.csv` & `10_关键尺寸参数表/V35_dimensions.csv`
- `11_装配说明/V35_装配与调试说明.md` & `12_光学仿真与机械设计验证报告PDF/V35_光学仿真与机械设计验证报告.pdf`
- `13_SolidWorks真实验证截图/` & `14_整机交互三维预览HTML/V35_Assembly_Animation.html`（10步拼装动画）& `V35_3D_Viewer.html`
- `15_极限孔槽与自由曲面实物测试件/` & `16_完整工程ZIP/` & `17_未确认参数与风险清单/`
"""
    (ROOT / "README.md").write_text(readme, encoding="utf-8")

    report_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>光电设计大赛赛题二 V3.5 零CNC全3D打印版 设计验证报告</title>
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
<h1>第十五届全国大学生光电设计竞赛（赛题二）<br>V3.5 传动与打印件设计验证报告</h1>
<div class="meta">
  <b>工程目录</b> cad/fixed_optics_v3_5_clean &nbsp;|&nbsp;
  <b>光学基准：</b>100% 沿用 V3.2 候选 C+（现有 4.0mm 镜头实测标定 f=4.196mm / RMS=0.1031px + 100% 左右对称 90° 正交双激光 R116/116 Z326）<br>
  <b>装配方案：</b><b>4 块 2×2 错缝底板 + 4 块 2×2 错缝隔板（全 M6 立柱端孔、0 CNC 件、压片减至 23 片、14+1 盘及 04B 补丁 3MF）</b>，整机预算 <b>{mb['total_mass_kg']:.3f} kg</b>！<br>
  <b>SolidWorks 2024 实测验收：</b>{val['solidworks_parts_verified']}/{val['solidworks_parts_verified']} 单实体零错 · 194 实例 0 干涉 · 360° 10 姿态 0.0000° 误差 · 950 条光路 0 遮挡
</div>

<h2>一、V3.2 铝板版 vs V3.5 零 CNC 全 3D 打印版 核心对比</h2>
<table>
  <thead><tr><th>指标</th><th>V2.2 (6mm)</th><th>V3.2 (4mm 铝板CNC)</th><th>V3.5 (4mm 零CNC全打印)</th><th>改进收益</th></tr></thead>
  <tbody>
    <tr><td>光学坐标与俯角</td><td>非对称 6mm</td><td>(0,-200,315) / (±82,-82,326)</td><td><b>与 V3.2 100% 完全一致</b></td><td>保留全部最优光学覆盖与 +3.04° 掠射角</td></tr>
    <tr><td>定制 CNC 金属加工件</td><td>10+ 件</td><td>9 件</td><td><b>0 件（全部 3D 打印！）</b></td><td>零 CNC 外发成本，校内打印机直接做</td></tr>
    <tr><td>封闭外形尺寸 (SW实测)</td><td>349×439×497.5 mm</td><td>339.0×379.0×472.0 mm</td><td><b>{bbox_str} mm</b></td><td>严守 500 mm 限制（余量 15.5 mm）</td></tr>
    <tr class="hl"><td>整机总重预算 (含全部辅件)</td><td>8.743 kg</td><td>6.687 kg</td><td><b>{mb['total_mass_kg']:.3f} kg</b></td><td>较 V2.2 减重 {8.7425 - mb['total_mass_kg']:.2f} kg，低于 10 kg 预算</td></tr>
    <tr><td>3D 打印零件与 3MF 盘数</td><td>少量辅件</td><td>12 种 / 4 盘</td><td><b>35 种 / 14+1 盘及 04B 补丁 (256×256)</b></td><td>全自动无碰撞排版，可直接拖入拓竹切片</td></tr>
    <tr><td>SolidWorks 干涉/运动验证</td><td>0 干涉</td><td>0 干涉 / 0.0000°</td><td><b>0 干涉 (194 实例) / 0.0000°</b></td><td>78/78 封闭 STL，{val['step_count']}/{val['step_count']} 有效 STEP</td></tr>
  </tbody>
</table>

<h2>二、零 CNC 核心结构创新设计（兼顾刚度、可打印性与精度）</h2>
<ul>
  <li><b>错缝搭接 4 块 2×2 底板 (6mm) 与 4 块 2×2 隔板 (3mm)：</b>突破 256×256 打印尺寸限制，前后 X 拼缝错开 130 mm（<code>X=-58 / +72</code>，无弱十字缝），四角脚垫与立柱 100% 实板落地；右前主大块 <code>FR</code>（227×209 mm）承载轴承座+激光B，左后主大块 <code>RL</code>（241×169 mm）一体承载 4 根电机柱+STM32+相机立柱；整机仅需 <b>23 片</b> <code>A07_Splice</code> 压片（含 3 片并排跨越主轴-电机皮带拉力缝）。</li>
  <li><b>贯穿钢拉杆 + PLA 厚壁套筒复合立柱：</b>电机桥柱 <code>T15_Pillar</code>（Ø14×70.5）与四角隔板柱 <code>A03_Standoff</code>（Ø14×93.5）均内穿 M4×95 / M4×115 全牙钢拉杆，由钢拉杆承受预紧拉力、PLA 套筒承受压力，降低层间拉伸风险。</li>
  <li><b>3D 打印加强传动件：</b><code>T04_Table</code>（Ø190×5 哑光黑 PLA+，倒扣打印直接获得雾面 PEI 顶面防反光）、<code>T06_Seat</code>（Ø44 厚壁双 6001 轴承座 + Ø74×10 法兰，完整保留 46 mm 轴承跨距）、<code>T14_Tension</code>（6 mm 厚电机张紧桥板）、<code>T03_Hub</code> 与 <code>T07_Retainer</code> 全部打印成型。</li>
  <li><b>两半对拼 6mm 顶三角拉板（M6 端孔）& 16 段分体护角：</b><code>A06_Brace_L/R</code> 在 X=0 处拆分（单片 ≤150×199 mm），立柱端孔全面升级为 <b>M6（Ø6.5 mm）</b>；外罩 16 段护角 <code>G05_Return</code>（每段 187.8 mm）全部平放无支撑打印。</li>
  <li><b>科学保留 3 类免加工廉价金属件：</b>3 根 <code>2020×466</code> 市售铝型材（¥25，中心孔 Ø5.0 攻 M6 丝，降低蠕变风险）、双 <code>6001</code> 轴承 + <code>Ø12</code> 光轴 + 3M 同步轮（¥45，回转精度待测）、<code>0.5 mm</code> 消光铝剪板（¥40，实物遮光和联锁待测）。另附 <code>15_V35_Optional_Printed_2020_HalfPosts.3mf</code> 供纯打印快速搭台备用。</li>
</ul>

<div class="pb"></div>
<h2>装配视图与补打清单</h2>
<div class="imgs2">
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_internal_iso.png"><div class="cap">图 1：V3.5 精简 4 块 2×2 底盘内构轴测图（青色均为 3D 打印 PLA+，0 干涉）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_internal_side.png"><div class="cap">图 2：V3.5 内构侧视图（可见打印双轴承座、4 块 2×2 错缝底板、4mm 镜头与双激光）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_internal_top.png"><div class="cap">图 3：V3.5 内构俯视图（可见两半对拼顶三角拉板与 100% 对称双激光）</div></div>
  <div class="fig"><img src="../13_SolidWorks真实验证截图/SW_full_iso.png"><div class="cap">图 4：V3.5 完整装配体（339.0×379.0×484.5 mm，193 实例 0 干涉）</div></div>
</div>

<table>
<thead><tr><th>打印盘</th><th>零件和数量</th><th>本轮处置</th></tr></thead>
<tr><td>01</td><td>光学夹具</td><td>全部沿用</td></tr>
<tr><td>旧 04</td><td>T14、T07、4 × A03、8 × A07</td><td>14 件原样沿用</td></tr>
<tr class="hl"><td>04B</td><td>1 × T06、1 × T03、4 × T15、2 × T19</td><td>补打 8 件，T19 一用一备</td></tr>
<tr><td>02</td><td>端压款 T04 台面</td><td>与新法兰配套</td></tr>
<tr><td>14</td><td>X02 孔槽、X03 多台阶试块</td><td>本轮提高网格精度</td></tr>
</table>
<div class="box">首次整套打印选择新版 04，已有 14 件时只需 04B 补齐传动件。两盘不要重复打印。型材端面中心孔攻 M6，底板和顶拉板通孔为 Ø6.5 mm。</div>
<div class="pb"></div>
<h2>三、SolidWorks 2024 真实校验与质量预算汇总</h2>
<div class="okbox">
  <b>SolidWorks 2024 SP5.0 实测验收结果：</b><br>
  • 零件级：<b>{val['solidworks_parts_verified']} / {val['solidworks_parts_verified']}</b> 单实体零错误（其中 3D 打印 PLA+ 零件 <b>{val['pla_unique_parts']}</b> 种，定制 CNC 件 <b>0</b> 种）；<br>
  • 装配干涉：<code>FX35_ROTOR_R</code> (17)、<code>FX35_internal</code> (161)、<code>FX35_full</code> (193)、<code>FX35_check_R</code> (194) 全部 <b>0 干涉</b>；<br>
  • 360° 运动验证：10 个测试姿态（含 0.25°/0.5°/1°）回读最大误差 <b>{val['solidworks_motion_max_angle_err_deg']:.4f}°</b>，其中六个干涉检查姿态 <b>0 干涉</b>；<br>
  • 网格与光路：<b>{val['stl_watertight_count']}/{val['stl_count']}</b> 封闭流形 STL，<b>{val['step_valid_count']}/{val['step_count']}</b> 有效 STEP，相机 600 + 双激光 350 共 950 条三维射线 <b>0 遮挡</b>。
</div>

<table>
  <thead><tr><th>质量分项</th><th>质量 (kg)</th><th>占比</th><th>说明</th></tr></thead>
  <tbody>
    <tr><td>3D 打印 PLA+ 全部结构与功能件（35 种，82 主体实例）</td><td>{mb['pla_mass_kg']:.3f}</td><td>{mb['pla_mass_kg']/mb['total_mass_kg']*100:.1f}%</td><td>35% 填充 + 4–5 层壁（0.80 g/cm³），含 4 块底板/4 块隔板/顶板/转盘/轴承座/桥板/护角/光学支架</td></tr>
    <tr><td>市售免 CNC 铝型材、同步轮与 0.5mm 激光安全剪板</td><td>{mb['al_mass_kg']:.3f}</td><td>{mb['al_mass_kg']/mb['total_mass_kg']*100:.1f}%</td><td>3×2020×466 型材 + 16T/72T 轮 + 0.5mm 消光铝罩（无 CNC）</td></tr>
    <tr><td>外购机电与光学件（相机/4mm 镜头/Emm_V5.0/轴承/光轴/STM32/激光）</td><td>{mb['cad_mass_kg']-mb['al_mass_kg']-mb['pla_mass_kg']:.3f}</td><td>{(mb['cad_mass_kg']-mb['al_mass_kg']-mb['pla_mass_kg'])/mb['total_mass_kg']*100:.1f}%</td><td>全标准外购件</td></tr>
    <tr><td>完整辅件预算（M4 钢拉杆/46 套拼块螺栓/门联锁急停/线束/密封条）</td><td>{mb['aux_mass_kg']:.3f}</td><td>{mb['aux_mass_kg']/mb['total_mass_kg']*100:.1f}%</td><td>严格足额预留，绝不省安全件</td></tr>
    <tr class="hl"><td>V3.5 整机总重量预算（不含外置电脑与电源）</td><td>{mb['total_mass_kg']:.3f} kg</td><td>100%</td><td>距 10 kg 红线余量 <b>{10.0 - mb['total_mass_kg']:.3f} kg</b>！</td></tr>
  </tbody>
</table>

<div class="box">
  <b>打印网格复验</b> 轴承孔 {audit['upper']['edges']} 边，内切直径 {audit['upper']['inscribed_d_mm']:.4f} mm。抱紧孔 {audit['hub']['inscribed_d_mm']:.4f} mm。X02 体积离散误差 {audit['X02_HoleSlotGauge']['abs_error_pct']:.4f}%。<br>
  <b>补打说明</b> 01 和旧 04 的 14 件沿用。补打 04B（轴承座、抱紧法兰、4 隔柱、2 隔套）。使用新版 02 台面、14 试块。先试配并验证 M4 侧锁、M8 端压和加载防滑。孔径与试块误差详见 print_audit.json。
</div>
<h2>四、法兰和转台装配复核</h2>
<ol>
<li>隔板安装到位后装法兰。法兰轴向范围为 −14 至 −5 mm，底面四个防转槽预置 M4 螺母，对边 7 mm、厚 3.2 mm。</li>
<li>检查轴端与法兰上平面齐平。M4×16 侧锁螺钉头径 ≤7 mm，螺母上下两面平行台面。按本模型，侧锁组件离隔板的最小名义间隙为 0.4 mm。</li>
<li>定位凸台与法兰沉台对正，四颗台面 M4×8 交叉拧紧。M8×10 超薄头螺钉经台面 Ø8.6 mm 孔旋入轴端，确认实际有效牙深大于旋入量 8.25 mm，头部不突出。</li>
<li>装配后检查磁标间隙、端面跳动、满载打滑和定位重复性。单独验证遮光、急停与开门断光。实物验证完成前，不能将 CAD 数值作为测量能力或安全验收记录。</li>
</ol>
</body>
</html>"""
    rep_html_path = ROOT / "study" / "V35_report_source.html"
    rep_html_path.write_text(report_html, encoding="utf-8")

    pdf_out = ROOT / "12_光学仿真与机械设计验证报告PDF" / "V35_光学仿真与机械设计验证报告.pdf"
    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    if not chrome.exists():
        chrome = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    import tempfile
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        subprocess.run(
            [str(chrome), "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--print-to-pdf={pdf_out}", "--no-pdf-header-footer", rep_html_path.as_uri()],
            check=True, timeout=90,
        )
    assert pdf_out.exists() and pdf_out.stat().st_size > 20000, "PDF generation failed"
    print(f"Generated PDF report: {pdf_out} ({pdf_out.stat().st_size/1024:.1f} KB)")

    zip_out = ROOT / "16_完整工程ZIP" / "V35_fixed_optics_complete.zip"
    sha_lines = []
    with zipfile.ZipFile(zip_out, "w", zipfile.ZIP_DEFLATED) as zf:
        for fp in sorted(ROOT.rglob("*")):
            if fp.is_dir() or fp.name.startswith("~$"):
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
