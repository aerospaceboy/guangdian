"""Publish a print-ready shop guide, CAD ZIP and a separate nonduplicating print kit.
Requires Python-Markdown and local Chrome or Edge. No SolidWorks document is opened.
"""

from __future__ import annotations
import argparse
import csv
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import zipfile

import markdown

ROOT = Path(__file__).resolve().parents[1]
PRINT = ROOT / "08_打印排版3MF"
BOM = ROOT / "09_完整BOM采购清单"
DIM = ROOT / "10_关键尺寸参数表"
GUIDE = ROOT / "11_装配说明" / "V35_装配与调试说明.md"
REPORT = ROOT / "12_光学仿真与机械设计验证报告PDF" / "V35_光学仿真与机械设计验证报告.pdf"
SHOTS = ROOT / "13_SolidWorks真实验证截图"
PACK = ROOT / "16_完整工程ZIP"
CHECK = ROOT / "17_未确认参数与风险清单" / "V35_未确认参数与风险清单.md"
MD = markdown.Markdown(extensions=["tables", "sane_lists"])
CSS = """
@page{size:A4;margin:0}
*{box-sizing:border-box}body{background:#e6eef0;color:#19354a;font:10.3pt/1.59 "Microsoft YaHei","SimHei",sans-serif;margin:0}
section{background:white;position:relative;padding:13mm 15mm 16mm;margin:12px auto;width:210mm;height:296.5mm;break-after:page}
section:last-child{break-after:auto}
header,footer{display:flex;justify-content:space-between;font-size:9pt;color:#46697a;letter-spacing:.6px}
header{border-bottom:2px solid #0c776d;padding-bottom:7px}
footer{position:absolute;bottom:9mm;left:15mm;right:15mm;border-top:1px solid #bfcdd5;padding-top:5px}
h1{font-size:19pt;line-height:1.33;margin:13px 0 10px;color:#112e42}h2,h3{font-size:12.4pt;line-height:1.5;margin:12px 0 5px;color:#07675e}
p{margin:5px 0 7px}b,strong{font-weight:700}a{color:#006e67}
table{font-size:9pt;line-height:1.45;border-collapse:collapse;width:100%;margin:7px 0 11px}
td,th{padding:5px 7px;border-bottom:1px solid #d6e1e4;vertical-align:middle;text-align:left}
th{background:#204457;color:white;white-space:nowrap}tr:nth-child(even) td{background:#f0f6f6}td:first-child{font-weight:bold;white-space:nowrap}
ol,ul{padding-left:20px;margin:5px 0}li{margin:3px 0 6px}li::marker{color:#087668;font-weight:bold}
.tips,.hold{background:#eaf6f4;border-left:4px solid #137a6e;padding:8px 12px;margin:10px 0}
.hold{background:#fff3dd;border-color:#d5762b}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:start;margin:10px 0}
figure{margin:0;border:1px solid #d2dde1;padding:5px;text-align:center;break-inside:avoid}
figure img{width:100%;height:194px;object-fit:contain;display:block}
figcaption,.fine{font-size:8.6pt;color:#425f70;line-height:1.5;margin-top:4px}
.limits{display:flex;align-items:stretch;justify-content:space-between;gap:8px;margin:11px 0 12px}
.metric{padding:7px 11px;flex:1;border-top:2px solid #137a6e;background:#f0f6f6;font-size:9pt;white-space:nowrap}
.metric b{display:block;font-size:15pt;color:#0a5f5e;font-family:"Segoe UI","Microsoft YaHei"}
.svg{padding:6px;background:#eff5f6;margin:10px 0}svg{display:block;width:100%}
svg text{font-family:'Microsoft YaHei';font-size:12px;fill:#19354a}svg .label{font-weight:bold;font-size:13px}
.stacks td,.stacks th{font-size:8.7pt;padding:6px 5px}
.stacks td:first-child{white-space:normal;min-width:102px}
.stacks td:nth-child(n+2):nth-child(-n+5){font-family:Consolas;white-space:nowrap;text-align:center}
.stacks small{display:block;font-size:8pt;color:#526e7a;font-family:Consolas}
.notes p,.notes li{font-size:9.6pt;line-height:1.56}
.notes h3{font-size:11.5pt;margin:10px 0 4px}
.record table{font-size:8.7pt}.record td{padding:4px 6px}.record p{font-size:9.4pt;line-height:1.43}.record h2{margin-top:8px}
.record td:last-child{width:71px}
.record li{font-size:9.2pt;line-height:1.4;margin-bottom:4px}
@media print{body{background:white}section{margin:0}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
"""


def data(name):
    return json.loads((ROOT / "evidence" / (name + ".json")).read_text("utf8"))


def md(value):
    return MD.reset().convert(value)


def pair(*photos):
    figs = []
    for name, caption in photos:
        img = SHOTS / (name + ".png")
        if not img.exists():
            raise FileNotFoundError(img)
        figs.append(
            f'<figure><img src="../{SHOTS.name}/{img.name}"><figcaption>{caption}</figcaption></figure>'
        )
    return '<div class="pair">' + "".join(figs) + "</div>"


def callout(msg, flag=False):
    return f'<div class="{"hold" if flag else "tips"}">{msg}</div>'


def measure(title, value):
    return '<div class="metric">' + title + "<b>" + value + "</b></div>"


def table(headers, rows):
    return (
        "<table><thead><tr>"
        + "".join("<th>" + h + "</th>" for h in headers)
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join("<td>" + str(t) + "</td>" for t in row) + "</tr>" for row in rows)
        + "</tbody></table>"
    )


def section_drawing():
    # The two axial stacks are shown within one unscaled radial section.
    a = ['<svg viewBox="0 0 680 274">']

    def rect(x, y, w, h, color):
        a.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>')

    def text(x, y, value):
        a.append(f'<text x="{x}" y="{y}">{value}</text>')

    rect(22, 237, 230, 12, "#7894a0")
    rect(127, 12, 20, 215, "#244658")
    for x in (32, 147):
        rect(x, 22, 95, 25, "#568293")
    for x in (117, 147):
        rect(x, 47, 10, 7, "#df912b")
        rect(x, 168, 10, 36, "#df912b")
    for x in (109, 147):
        rect(x, 206, 18, 16, "#515c71")
    for x in (80, 177):
        rect(x, 54, 17, 158, "#348c89")
    for x in (97, 157):
        rect(x, 72, 20, 78, "#348c89")
    for x in (45, 194):
        rect(x, 211, 35, 26, "#348c89")
    for x in (97, 167):
        rect(x, 168, 10, 36, "#46aa9a")
    for x in (83, 166):
        rect(x, 204, 25, 7, "#1872a1")
    for y in (54, 150):
        for x in (97, 147):
            rect(x, y, 30, 18, "#9cabb7")
        for x in (97, 117, 147, 167):
            rect(x, y, 10, 18, "#536a80")
    rect(174, 212, 80, 5, "#ffb652")
    text(56, 265, "剖面示意 · 局部刻意放大")
    for x, y, ty, s in [
        (220, 32, 24, "T05   72T 轮，Z = −32 至 −17"),
        (156, 50, 48, "T19   上内圈隔套 2，仅装一件"),
        (177, 63, 72, "上轴承 · Z = −42 至 −34"),
        (186, 110, 104, "T06   两轴承中心相隔 46"),
        (177, 159, 137, "下轴承 · Z = −88 至 −80"),
        (176, 179, 160, "T07   旧压环，只接触外圈"),
        (155, 194, 183, "T20   下内圈限位套 8.8，名义留 0.10"),
        (190, 207, 206, "T21   静止压盖，中心 Ø23 避让"),
        (249, 214, 229, "Ø4.6 工具口 · 调整 Ø20 固定环"),
        (251, 242, 252, "底板上表面 Z = −109，轴端高出 4"),
    ]:
        a.append(f'<path d="M{x} {y} L260 {y} L281 {ty-4} H307" stroke="#6d8995" fill="none"/>')
        text(316, ty, s)
    return '<div class="svg">' + "".join(a) + "</svg></div>"


def deck_drawing():
    import layout as l

    svg = [
        '<svg viewBox="0 0 680 266"><g transform="translate(155,134) scale(1,-1)">',
        '<rect x="-137" y="-124" width="274" height="246" fill="#e0ecee"/>',
        '<path d="M-58 122V-84M72 -84V-124M-137 -84H137" stroke="#668591" stroke-dasharray="4 3"/>',
        '<circle r="102" fill="none" stroke="#2f9388" stroke-width="10"/>',
        '<circle r="95" fill="none" stroke="#365770" stroke-width="1.4"/>',
        '<circle r="82" fill="none" stroke="#7066ad" stroke-dasharray="5 2"/>',
        '<circle r="30" fill="#f8fbfc" stroke="#456577"/>',
    ]
    for x, y in l.lip_relief:
        svg.append(f'<circle cx="{x}" cy="{y}" r="5.3" stroke="#c3522c" stroke-width="2" fill="#fff"/>')
    for x, y in l.lip_bolts:
        svg.append(
            f'<circle cx="{x}" cy="{y}" r="7" fill="#2f9388"/><circle cx="{x}" cy="{y}" r="2.6" fill="#ffcd65"/>'
        )
    for x, y in l.hall_bolts:
        svg.append(f'<circle cx="{x}" cy="{y}" r="3" fill="#624b9e"/>')
    svg.append("</g>")
    for i, line in enumerate(
        [
            "俯视局部，+Y 在上，主轴为原点",
            "橙色描边　3 个拼缝头部避让孔 Ø10.6",
            "(−48,95)  /  (−48,−94)  /  (48,−94)",
            "绿色外耳　4 个 Ø3.6 孔，半径 106",
            "先穿 4 颗 M3×10，在隔板底部锁螺母",
            "紫色虚线　磁标中心路径，半径 82",
            "传感器到磁标仅 0.5，实测胶层及端跳",
            "中央 Ø60　留给法兰和侧锁工具",
            "保持盘面横向居中，贴标前先检查座高",
        ]
    ):
        weight = 'class="label"' if i in (0, 1, 3, 5, 7) else ""
        svg.append(f'<text x="310" y="{24+i*27}" {weight}>{line}</text>')
    return '<div class="svg">' + "".join(svg) + "</svg></div>"


def pages():
    total = data("final_validation_v3")
    mass = total["mass_budget"]["total_mass_kg"]
    box = " × ".join(f"{x:g}" for x in total["solidworks_full_bbox_mm"])
    audit = data("print_audit")
    sw = data("sweep_clearance")
    holes = data("sheet_holes")
    guide = GUIDE.read_text("utf8")
    steps = guide.split("## 装配顺序")[1].split("## 验收边界")[0]
    step = re.split(r"(?m)(?=^### \d{2})", steps.strip())
    sections = [s.strip() for s in step if s.strip()]
    assert len(sections) == 13
    p = []
    p.append(
        (
            "PRINT  /  备料",
            "V3.5 机械装配与打印手册",
            '<div class="limits">'
            + measure("已有 22 件时补打", "14 盘 · 81 件")
            + measure("封闭外廓 / mm", box)
            + measure("质量预算", f"{mass:.3f} kg")
            + "</div>"
            + callout(
                "<b>优先试配主轴。</b> 可先打 9.5 mm 高轴承孔试片，再打 04B。已有 01 和旧 04 的 14 件，跳过 01、完整 04、15。14A 和 14B 都要打。仅在需要两件校验块时，以 14 替换 14A。",
                True,
            )
            + pair(
                ("SW_internal_iso", "内部装配体 · 4 块底板和 4 块隔板"),
                ("SW_full_iso", "封闭整机 · 手拧门与紧固件计入外廓"),
            )
            + md(guide.split("## 打印和备料")[1].split("1. 选装")[0])
            + '<p class="fine">图号均以 FX35 为前缀。补打数包含一件备用 T19，实际装机使用 80 件新件。原尺寸光轴、轴承、双轮、同步带、固定环、三根型材与 22 件已打印件继续沿用。封闭高度余量 6 mm，实际外廓和总质量须复测。</p>',
            "",
        )
    )
    p.append(
        (
            "BEARINGS  /  定位",
            "先分清静止压盖与旋转隔套",
            section_drawing()
            + pair(
                ("SW_stage_retainer_before_base", "工具装配 · 橙色为轴向批杆和径向量杆"),
                ("FX35_T21_Cap", "T21 静止压盖 · 装在 T07 下方"),
            )
            + md(sections[1])
            + callout(
                "试片取自最终 04B 的上端。T06 两个轴承孔网格内切 Ø%.4f，T03 轴孔内切 Ø%.4f。3MF 网格值不含材料收缩和压配变形。"
                % (audit["upper"]["inscribed_d_mm"], audit["hub"]["inscribed_d_mm"])
            ),
            "notes",
        )
    )
    p.append(
        (
            "DRIVE  /  传动",
            "底板、桥板与 4.5 倍减速机构",
            pair(
                ("SW_ROTOR_R_iso", "转子与法兰 · 光轴使用独立隔套"),
                ("SW_stage_belt_installed_adjustment", "橙色为装带后的 Ø3.2 直杆工具"),
            )
            + md("\n\n".join([sections[0], sections[2], sections[3]]))
            + table(
                ["位置", "中心距", "理论节线路径", "用途"],
                [
                    ("内端", "119.084", "376.198", "装带或拆卸时向内退让"),
                    ("基准", "123.084", "384.000", "按制造商方法设置实际张力"),
                    ("外端", "127.084", "391.815", "只验证机械空间，禁止强拉至此"),
                ],
            ),
            "notes",
        )
    )
    p.append(
        (
            "DECK  /  测量平台",
            "先落隔板，再装法兰与台面",
            deck_drawing()
            + pair(
                ("FX35_A04_Lip", "A04 · 外移四耳与三处拼接避让"),
                ("SW_stage_hub_detail", "法兰锁紧工具 · 该步暂不装盘"),
            )
            + md("\n\n".join([sections[6], sections[7]]))
            + callout(
                "模型整周扫掠净距约为盘至防夹环 %.2f、抱紧组件包络至隔板 %.2f、磁标至霍尔 %.2f。手转验收时考虑端跳、胶厚和装配偏心。"
                % (sw["table_360"]["gap_mm"], sw["hub_360"]["gap_mm"], sw["magnet_360"]["gap_mm"])
            ),
            "notes",
        )
    )
    p.append(
        (
            "OPTICS  /  安装方向",
            "立柱、光学头与顶拉板",
            pair(
                ("SW_internal_front", "型材保持原长 466，端孔攻 M6"),
                ("SW_internal_side", "闭合顶拉板之前完成水平插入和接线"),
            )
            + md("\n\n".join([sections[5], sections[8], sections[9], sections[10]]))
            + callout(
                "各光学头从局部 +Y 叉口水平插入，按每 0.5 mm 共 151 个位置检查。相机最小局部余量约 0.16，激光夹约 0.30。若把相机架从上方竖直下落，距终点 8 mm 时会碰到 M5 紧固件。先清毛刺、保持俯角，禁止硬压。",
                True,
            ),
            "notes",
        )
    )
    p.append(
        (
            "ENCLOSURE  /  遮光",
            "走线、铝板开孔和门联锁",
            pair(
                ("SW_stage_gland_hoods", "两罩端面相对，侧口均朝后板"),
                ("SW_stage_shell_external", "面板安装方向及外部工具空间"),
            )
            + md("\n\n".join([sections[4], sections[11], sections[12]]))
            + table(
                ["面板", "下料宽 × 高", "DXF 确定孔", "暂缓开孔", "从板外看左下原点"],
                [
                    [
                        name,
                        " × ".join(f"{v:g}" for v in q["outer_view_mm"]),
                        q["dxf_holes"],
                        q["hold_for_hardware"],
                        desc,
                    ]
                    for q, name, desc in zip(
                        holes,
                        ["左侧", "右侧", "背板", "前门", "顶板"],
                        [
                            "U 向后，V 向上",
                            "U 向前，V 向上",
                            "U 向 +X，V 向上",
                            "U 向 −X，V 向上",
                            "U 向 +X，V 向前",
                        ],
                    )
                ],
            )
            + '<p class="fine">板厚 0.5。外罩开孔目录为 R12 ASCII DXF。全部按 1:1 毫米导入，先对照下料宽高并清除孔缘毛刺。门联锁器件的安装图与动作测试优先。</p>',
            "notes",
        )
    )
    with (BOM / "V35_紧固件逐处核算.csv").open(encoding="utf-8-sig") as stream:
        joints = list(csv.reader(stream))[1:]
    products = {r[0]: r for r in csv.reader((BOM / "V35_BOM.csv").read_text("utf-8-sig").splitlines())}
    dims = {r[0]: re.search(r"M[34568]×\d+", products[r[0]][1]).group() for r in joints}
    for ix, (sub, title) in enumerate(
        ((joints[:16], "光学夹具、转子与外罩"), (joints[16:], "电控、底板与隔板"))
    ):
        rows = []
        for code, name, n, L, t, depth, engagement, protrude, remain, msg in sub:
            label = f"{name}<small>{code}</small>"
            allowance = (
                "出 " + protrude if protrude else "量牙深" if remain == "实测" else "余 " + remain
            )
            rows.append((label, dims[code] + " × " + n, t, depth, allowance, msg))
        p.append(
            (
                "FASTENERS  /  %d" % (ix + 1),
                "紧固件核算 · " + title,
                '<p class="fine">规格按头下长度。夹厚量至首牙，进入量包含穿出部分。“出”表示穿出螺母长度，“余”表示模型中的孔底或槽底余量。不得把未建模的弹垫、沉头或大垫圈直接替换进去。</p>'
                + table(["安装位置", "规格 × 数量", "夹厚", "进入量", "出 / 余", "实装要点"], rows)
                + callout(
                    (
                        "配套 M4 螺母共 63 颗，含上法兰 5 颗。M5 槽母 9 颗。光学夹具 M3 嵌件 L8 共 8 颗，M4 嵌件 L7.8 共 12 颗。核对实际滚花与底孔，先用试件验证锁紧后不跟转。"
                        if not ix
                        else "M3 嵌件 L6 共 58 颗，压盖 4、托盘 4、上下挡光罩 4、外罩 46。M3 六角螺母 6 颗，M5 防松螺母 4 颗。配套垫片、底脚与密封件见 BOM。"
                    )
                ),
                "stacks",
            )
        )
    p.append(("VALIDATION  /  数字复核", "装配验证与上机边界", validation_table(sw, total), ""))
    p.append(
        (
            "BENCH  /  实测记录",
            "实物放行记录　________ 年 ____ 月 ____ 日",
            md(CHECK.read_text("utf8").split("\n", 1)[1].replace("______", "&nbsp;＿＿＿＿"))
            + "<p>复核人 ______________________　　设备编号 ______________________</p>",
            "record",
        )
    )
    return p


def validation_table(sw, total):
    stages = data("service_checks")["stages"]
    rows = []
    for key, info in [
        ("ROTOR_R", "转子子装配"),
        ("internal", "内部结构"),
        ("full", "封闭整机"),
        ("check_R", "最大旋转包络"),
    ]:
        rec = data(key)
        pre = data(key + "_reopen") if key != "ROTOR_R" else None
        n = rec["count"] if pre is None else pre["instances"] - 1
        rows.append(
            [
                key,
                info,
                rec["count"],
                n,
                len(rec["interference"]),
                len(rec["issues"]),
                len(pre["poses"]) if pre else "静态",
            ]
        )
    return (
        table(["图号", "对象", "顶层件数", "展开零件", "干涉", "特征错误", "姿态数"], rows)
        + pair(
            ("SW_stage_travel_-4", "无带内端 · 119.084 mm"),
            ("SW_stage_travel_+4", "无带外端 · 127.084 mm"),
        )
        + callout(
            f"SolidWorks 2024 SP5 · {len(stages)} 组分步检查，合计 {sum(len(s['probes']) for s in stages.values())} 个工具或运动包络实例，包含 9 个无带位置。转台角度回读最大差 {total['solidworks_motion_max_angle_err_deg']:.4f}°。模型回读无法替代实物分度精度。"
        )
        + table(
            ["检查部位", "最小几何距离 / mm", "操作条件"],
            [
                [title, f'{sw[key]["gap_mm"]:.3f}', method]
                for key, title, method in [
                    ("motor_body_driver_plug", "尾板 / 中央紧固件", "无带全行程，含尾部插头包络"),
                    ("pilot", "电机凸台 / T14", "检查已打印槽口和毛刺"),
                    ("motor_threads_in_slots", "电机螺杆 / T14", "保留实际打印的桥板接口"),
                    ("tool_3.2_vs_nominal_belt", "细杆 / 带", "按名义带轮中心距，未计皮带挠度"),
                    ("belt_vs_posts_and_fasteners", "同步带 / 紧固件", "头高受限，垫片厚度不可任意增加"),
                    ("lower_collar_vs_cap", "固定环 / 静止件", "另量 T20 下端的 0.10 名义间隙"),
                    ("upper_bolts_vs_roof", "顶螺钉 / 盖", "未计铝板下垂"),
                    ("downward_hardware_vs_ground", "底紧固件 / 台面", "未计脚垫受压变形"),
                ]
            ],
        )
        + "<p>已复查 105 个闭合 STL、109 个 STEP 文件结构及 950 条采样光路。几何复核未发现结构遮挡。门联锁、线缆拖拽、热漂移、紧固力和载荷寿命仍需实测。</p>"
        + '<p class="fine">孔径数据来自重新读取的 3MF。X02 与 X03 网格相对实体体积差分别为 0.01317% 与 0.01484%。测量试块实际体积需要独立定值。每个工位的量杆和组件列表见 evidence/service_checks.json，独立包络结果见 evidence/sweep_clearance.json。</p>'
    )


def render():
    contents = pages()
    sections = []
    for i, (tag, title, body, style) in enumerate(contents, 1):
        sections.append(
            f'<section class="{style}"><header><strong>Opto3D　 /　 V3.5　·　赛题二</strong><span>{tag}</span></header>'
            f"<h1>{title}</h1>{body}<footer><span>FX35　 /　 尺寸单位 mm　 ·　 试制用，需实物验收</span><span>{i:02d}　/　{len(contents):02d}</span></footer></section>"
        )
    source = ROOT / "study" / "V35_report_source.html"
    source.write_text(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>V3.5 装配与验证手册</title><style>'
        + CSS
        + "</style>"
        + "".join(sections)
        + "</html>",
        encoding="utf8",
    )
    chrome = next(
        p
        for p in (
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        )
        if p.exists()
    )
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        pdf = Path(tmp) / "manual.pdf"
        subprocess.run(
            [
                str(chrome),
                "--headless=new",
                "--disable-gpu",
                f"--user-data-dir={tmp}",
                f"--print-to-pdf={pdf}",
                "--no-pdf-header-footer",
                source.as_uri(),
            ],
            check=True,
            timeout=90,
        )
        assert pdf.stat().st_size > 100_000
        REPORT.write_bytes(pdf.read_bytes())
    print(REPORT, len(contents), "pages")


def archive(name, paths, manifest):
    entries = []
    with zipfile.ZipFile(PACK / name, "w", zipfile.ZIP_DEFLATED) as out:
        for path in sorted(set(paths)):
            rel = path.relative_to(ROOT).as_posix()
            payload = path.read_bytes()
            out.writestr(rel, payload)
            entries.append(hashlib.sha256(payload).hexdigest() + "  " + rel)
    (PACK / manifest).write_text("\n".join(entries) + "\n", "utf8")
    with zipfile.ZipFile(PACK / name) as package:
        assert package.testzip() is None
        assert len(set(package.namelist())) == len(entries)
        for line in entries:
            digest, rel = line.split("  ", 1)
            assert hashlib.sha256(package.read(rel)).hexdigest() == digest
    print(name, len(entries), "verified")


def publish():
    from release_audit import main as validate

    validate()
    assert data("native_audit")["errors"] == 0
    assert data("native_audit")["unresolved"] == 0
    render()
    final = []
    for f in ROOT.rglob("*"):
        if not f.is_file() or f.name.startswith("~$"):
            continue
        rel = f.relative_to(ROOT)
        if (
            rel.parts[0] in (PACK.name, "stl_all")
            or "__pycache__" in rel.parts
            or f.suffix.lower() in (".bmp", ".pyc", ".tmp", ".pending")
        ):
            continue
        final.append(f)
    names = data("release_audit")["printing"]["kit"]
    selected = [next(PRINT.glob(prefix + "_*.3mf")) for prefix in names]
    assert len(selected) == 14 and sum(names.values()) == 81
    selected.extend([next(PRINT.glob("*22*.csv")), GUIDE, CHECK, REPORT, ROOT / "补打包使用说明.md"])
    selected.extend(f for f in final if f.is_relative_to(DIM) or f.is_relative_to(BOM))
    selected.extend(
        f for f in final if f.parent.name.startswith(("03_", "14_")) and f.suffix.lower() == ".html"
    )
    archive("V35_已有22件_补打包.zip", selected, "V35_补打包_SHA256SUMS.txt")
    final.extend([PACK/"V35_已有22件_补打包.zip",PACK/"V35_补打包_SHA256SUMS.txt"])
    archive("V35_fixed_optics_complete.zip", final, "SHA256SUMS.txt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report-only", action="store_true")
    if parser.parse_args().report_only:
        render()
    else:
        publish()
