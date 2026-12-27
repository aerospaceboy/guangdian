"""Offline vector reports. User data is laid out as text, never executed as markup."""

from __future__ import annotations

import csv
from datetime import datetime
from io import BytesIO
import logging
from pathlib import Path
import os
from tempfile import NamedTemporaryFile
from threading import Lock

from opto3d.utils.atomic import write_text
from opto3d import ALGORITHM_VERSION, compute_label

INK = "#173847"
TEAL = "#006D68"
PALE = "#E7F5F2"
EDGE = "#CEDDE1"
GRAY = "#526876"
WARN = "#924008"
BG = "#F2F6F7"
BLUE = "#21547A"
LOCK = Lock()
STATES = {
    "running": "计时中",
    "complete": "三件已完成",
    "review": "需复核",
    "aborted": "已中止",
    "timeout": "已超时",
    "clock_error": "系统时钟异常",
}


def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if "OptoCN" in pdfmetrics.getRegisteredFontNames():
        return
    folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = [
        folder / "msyh.ttc",
        folder / "simhei.ttf",
        folder / "simsun.ttc",
        Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
    ]
    regular = next((p for p in candidates if p.is_file()), None)
    if regular is None:
        raise FileNotFoundError("未找到支持中文的系统字体，已保留数值结果")
    bold = folder / "msyhbd.ttc"
    for name, p in [("OptoCN", regular), ("OptoBold", bold if bold.exists() else regular)]:
        pdfmetrics.registerFont(TTFont(name, str(p), subfontIndex=0))


class Page:
    def __init__(self, title):
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.lib.pagesizes import A4

        self.buffer = BytesIO()
        self.w, self.h = A4
        self.c = Canvas(self.buffer, pagesize=A4, pageCompression=1)
        self.c.setTitle(title)
        self.c.setAuthor(f"Opto3D {ALGORITHM_VERSION}")

    def rect(self, x, y, w, h, c=BG, r=0):
        self.c.setFillColor(c)
        self.c.roundRect(x, self.h - y - h, w, h, r, stroke=0, fill=1)

    def stroke(self, x, y, u, v, c=EDGE, width=0.7):
        self.c.setLineWidth(width)
        self.c.setStrokeColor(c)
        self.c.line(x, self.h - y, u, self.h - v)

    def text(self, x, y, value, size=10, c=INK, bold=False, align="left", width=None):
        s = str(value).replace("\n", " ").replace("\r", " ")
        font = "OptoBold" if bold else "OptoCN"
        if width:
            while self.c.stringWidth(s, font, size) > width and size > 8:
                size -= 0.5
            if self.c.stringWidth(s, font, size) > width:
                while self.c.stringWidth(s + "…", font, size) > width:
                    s = s[:-1]
                s += "…"
        self.c.setFillColor(c)
        self.c.setFont(font, size)
        {
            "left": self.c.drawString,
            "right": self.c.drawRightString,
            "center": self.c.drawCentredString,
        }[align](x, self.h - y, s)

    def image(self, x, y, w, h, path):
        if not Path(path).is_file():
            self.rect(x, y, w, h)
            self.text(x + w / 2, y + h / 2, "无图像", 10, GRAY, align="center")
            return
        from reportlab.lib.utils import ImageReader

        self.c.drawImage(
            ImageReader(str(path)),
            x,
            self.h - y - h,
            w,
            h,
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )

    def top(self, title, tag, subtitle):
        self.rect(0, 0, self.w, 7, TEAL)
        self.text(34, 37, f"光电三维测量    /    V3.5    ·    {ALGORITHM_VERSION}", 10, TEAL, True)
        self.text(561, 37, datetime.now().strftime("%Y-%m-%d    %H:%M:%S"), 9, GRAY, align="right")
        self.text(34, 81, title, 23, INK, True)
        self.rect(396, 56, 165, 30, PALE if "模拟" not in tag else "#FFF1DC", 5)
        self.text(478.5, 76, tag, 10, WARN if "模拟" in tag else TEAL, True, "center", 155)
        self.text(34, 107, subtitle, 10, GRAY, width=525)
        self.stroke(34, 122, 561, 122)

    def section(self, y, text):
        self.rect(34, y - 12, 3, 13, TEAL)
        self.text(45, y, text, 12, TEAL, True)

    def table(self, y, widths, headers, rows, *, line=29):
        for i, row in enumerate([headers, *rows]):
            xx = 34
            self.rect(xx, y, sum(widths), line, INK if i == 0 else (BG if i % 2 else "#FFFFFF"))
            for w, val in zip(widths, row):
                self.text(
                    xx + w / 2,
                    y + line * 0.64,
                    val,
                    9.5,
                    "#FFFFFF" if not i else INK,
                    i == 0,
                    "center",
                    w - 10,
                )
                xx += w
            y += line
        self.stroke(34, y, 34 + sum(widths), y)
        return y

    def metric(self, x, y, w, key, val, main=False):
        self.rect(x, y, w, 62, PALE if main else BG, 6)
        self.text(x + 12, y + 20, key, 9, GRAY, width=w - 22)
        self.text(x + 12, y + 47, val, 17, TEAL if main else INK, True, width=w - 22)

    def save(self, path, note):
        self.stroke(34, 789, 561, 789)
        self.text(34, 811, note, 8.5, GRAY, width=455)
        self.text(560, 811, "01   /   01", 9, TEAL, True, "right")
        self.c.showPage()
        self.c.save()
        path = Path(path)
        path.parent.mkdir(exist_ok=True, parents=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(self.buffer.getvalue())
        try:
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        return path


def _render(callback, *args):
    with LOCK:
        _fonts()
        return callback(*args)


def _guard(output, callback, *args):
    # A PDF error (including a report left open by the operator) must not
    # discard a measurement, turn on equipment or invalidate the CSV.
    try:
        return _render(callback, *args)
    except Exception as exc:
        logging.warning("PDF export failed: %s", exc)
        try:
            write_text(Path(output) / "报告导出提示.txt", str(exc))
        except OSError:
            pass
        return None


def plate(path):
    """A4 at native scale. Tag cell edges coincide exactly to avoid white seams."""

    def draw():
        from .rotation import TAGS, CARD, SIDE, tag_bitmap
        from reportlab.lib.units import mm

        p = Page("V3.5 回转检查标靶")
        p.top(
            "回转角度检查标靶",
            "原尺寸打印    /    A4",
            "只用于相机测角。请用白色哑光纸按 100% 比例打印，关闭适应页面。",
        )
        left = (p.w - CARD * mm) / 2
        top = 160
        p.c.setDash(3, 3)
        for x, y, u, v in [
            (0, 0, CARD, 0),
            (0, 0, 0, CARD),
            (CARD, 0, CARD, CARD),
            (0, CARD, CARD, CARD),
        ]:
            p.stroke(left + x * mm, top + y * mm, left + u * mm, top + v * mm, "#95A6A9", 0.5)
        p.c.setDash()
        for k, (x, y) in TAGS.items():
            codes = tag_bitmap(k, 6)
            p.c.setFillColor("#000000")
            shape = p.c.beginPath()
            step = SIDE * mm / 6
            for row in range(6):
                for col in range(6):
                    if codes[row, col] != 0:
                        continue
                    x0 = p.w / 2 + (x - SIDE / 2) * mm + col * step
                    y0 = top + (CARD / 2 + y - SIDE / 2) * mm + row * step
                    shape.rect(x0, p.h - y0 - step, step, step)
            p.c.drawPath(shape, fillMode=1, stroke=0, fill=1)
        y = 531
        p.stroke(p.w / 2 - 50 * mm, y, p.w / 2 + 50 * mm, y, INK, 1)
        for s in (-1, 1):
            p.stroke(p.w / 2 + s * 50 * mm, y - 7, p.w / 2 + s * 50 * mm, y + 7, INK, 1)
        p.text(p.w / 2, y + 22, "核对两端刻度中心距 100.00 mm", 10, INK, True, "center")
        p.section(597, "使用前检查")
        notes = [
            "沿虚线裁成 116 × 116 mm，检查方形标记的边长为 30 mm，保持纸面平整。",
            "断电后将标靶居中固定到空转台。确认四角均在盘内，转动时没有碰撞或松脱。",
            "检查过程中断开激光负载。使用稳定照明，保证各标记清晰，先点“检查标靶”。",
            "确认防护、急停及空间后再启动回转测试。运行中不触碰标靶或转台。",
            "结束后断能并取下标靶，再进行光平面标定或工件测量。",
        ]
        for i, note in enumerate(notes):
            p.text(35, 628 + i * 30, str(i + 1), 11, TEAL, True)
            p.text(57, 628 + i * 30, note, 10, width=492)
        return p.save(
            path, "五个标记编号为 31–35。此标靶仅用于角度复核，不能替代相机和双光平面标定板。"
        )

    return _render(draw)


def _single(data, folder, destination):
    p = Page("体积测量报告")
    synthetic = data["synthetic"]
    p.top(
        "体积测量报告",
        (
            "模拟数据    /    不可作实测"
            if synthetic
            else ("外部复算" if data.get("replayed") else "现场采集")
        ),
        f"记录   {data['source']}      ·      {data['positions']} 个工位      ·      {data['points']:,} 个有效点",
    )
    corrected = data.get("correction", {}).get("applied", False)
    p.metric(
        34,
        139,
        170,
        "补偿后体积  /  cm³" if corrected else "高度场主值  /  cm³",
        f"{data['display_cm3']:.3f}",
        True,
    )
    p.metric(214, 139, 166, "三法极差  /  %", f"{data['spread_pct']:.3f}")
    p.metric(390, 139, 171, "缺测格点  /  %", f"{data['missing_fraction']*100:.3f}")
    p.section(232, "表面与点云")
    has_regions = bool(data.get("review_map"))
    p.image(34, 244, 213, 178, folder / ("复核定位.png" if has_regions else "height.png"))
    p.image(252, 244, 309, 178, folder / "cloud.png")
    p.text(139, 440, "高度图  ·  方框内需复核" if has_regions else "高度图  ·  粉色为缺测",
           9, GRAY, False, "center")
    p.text(406, 440, "转台坐标系点云  ·  显示抽样", 9, GRAY, False, "center")
    p.section(475, "三法原始值与复核")
    rows = []
    for name, key in [
        ("高度场积分", "height_mm3"),
        ("分层积分", "slices_mm3"),
        ("有向网格积分", "mesh_mm3"),
    ]:
        rows.append(
            [name, f"{data[key]/1000:.4f}", f"{100*(data[key]/data['height_mm3']-1):+.4f}%"]
        )
    p.table(489, [193, 165, 169], ["方法", "原始体积  /  cm³", "相对主值"], rows, line=25)
    p.text(
        34,
        613,
        f"步距 {data['step_deg']:g}°     测量半径 {data['radius_mm']:g} mm     网格 {data['pitch_mm']:g} mm     缺测上界 {data['missing_bound_cm3']:.3f} cm³",
        9.5,
        GRAY,
        width=525,
    )
    cc = data["correction"]
    msg = (
        f"已应用经独立样本验证的系数 {cc['factor']:.7f}，三法原始值保持不变。"
        if corrected
        else "补偿状态  ·  " + cc.get("reason", "未启用")
    )
    agreement = data.get("channel_agreement", {})
    if agreement.get("common_body_cells", 0) >= 48:
        msg += f"    双光中位高差 {agreement['bias_mm']:+.3f} mm    绝对高差 P95 {agreement['p95_abs_mm']:.3f} mm"
    p.text(34, 636, msg, 10, TEAL, width=525)
    p.text(
        34,
        659,
        f"点云计算 {compute_label(data)}     计算和导出 {data['elapsed_s']:.2f} s     "
        + (
            f"原采集 {data['acquisition']['elapsed_s']:.2f} s"
            if "elapsed_s" in data.get("acquisition", {})
            else "未计实物采集时间"
        ),
        9.5,
        GRAY,
    )
    notes = data["warnings"]
    p.rect(34, 677, 527, 99, "#FFF3DF" if notes else BG, 4)
    if notes:
        p.text(
            47,
            695,
            "需要复核"
            + (f"    ·    共 {len(notes)} 项，完整清单见测量摘要" if len(notes) > 5 else ""),
            10,
            WARN,
            True,
        )
        for i, note in enumerate(notes[:5]):
            p.text(47, 711 + i * 14, note, 9, WARN, width=490)
    elif "truth_mm3" in data:
        p.text(
            48,
            707,
            f"合成真值 {data['truth_mm3']/1000:.3f} cm³     主值误差 {data['errors_pct'][0]:.4f}%",
            11,
            INK,
            True,
        )
        p.text(48, 737, "本页来自仿真，用于检查计算流程。实物误差须通过独立标准件评定。", 10, GRAY)
    else:
        p.text(48, 707, "当前自动复核项未触发告警", 11, INK, True)
        p.text(48, 737, "请结合独立标准件和重复测量判断实际精度。", 10, GRAY)
    return p.save(
        destination / "测量报告.pdf",
        "缺测上界只考虑未观测格点。三法一致不能排除标定、成像和角度误差。",
    )


def measurement_report(data, folder, *, destination=None):
    target = Path(destination or folder)
    return _guard(target, _single, data, Path(folder), target)


def _round(data, folder):
    p = Page("三件测量汇总")
    status = STATES[data["status"]]
    items = data["items"]
    elapsed = data["last_s"]
    p.top(
        "三件测量汇总",
        ("模拟演练  /  " if data["synthetic"] else "现场  /  ") + status,
        f"开始  {data['started_local'].replace('T',' ')}     ·    轮次  {data['id'][:10]}     ·    限时 {data['limit_s']} 秒",
    )
    p.metric(34, 141, 163, "有效记录进度", f"{len(items)} / 3", True)
    p.metric(207, 141, 172, "累计耗时  /  s", f"{elapsed:.2f}")
    p.metric(389, 141, 172, "剩余时间  /  s", f"{max(0,data['limit_s']-elapsed):.2f}")
    p.section(239, "工件高度图")
    for i in range(3):
        x = 34 + 180 * i
        if i < len(items):
            row = items[i]
            p.image(x, 254, 167, 139, Path(row["folder"]) / "height.png")
            tip = "需复核" if row["warnings"] else ("已补偿" if row["corrected"] else "主值")
            p.text(
                x + 83,
                411,
                f"{i+1} 号   ·   {tip}",
                10,
                WARN if row["warnings"] else TEAL,
                True,
                "center",
            )
        else:
            p.rect(x, 254, 167, 139, BG, 5)
            p.text(x + 83, 327, f"{i+1} 号待测", 10, GRAY, False, "center")
    p.section(449, "体积与计时")
    rows = []
    for i in range(3):
        if i >= len(items):
            rows.append([f"{i+1} 号", *["—"] * 5])
            continue
        item = items[i]
        rows.append(
            [
                f"{i+1} 号",
                f"{item['raw_cm3']:.3f}",
                f"{item['value_cm3']:.3f}",
                f"{item['spread_pct']:.3f}%",
                f"{item['duration_s']:.2f}",
                f"{item['finish_s']:.2f}",
            ]
        )
    p.table(
        465,
        [57, 105, 108, 87, 85, 85],
        ["工件", "原始 cm³", "采用 cm³", "三法极差", "本件 s", "累计 s"],
        rows,
    )
    p.section(621, "记录说明")
    p.text(
        34,
        646,
        f"本轮尝试 {len(data['attempts'])} 次。计时包含测量、换件及重测的实际等待。",
        10,
        GRAY,
    )
    p.text(
        34, 671, "三件独立计量。中止、超时、待复核及演练记录不能自动视为有效比赛成绩。", 10, GRAY
    )
    msgs = [f"{x['number']} 号  ·  " + "；".join(x["warnings"]) for x in items if x["warnings"]]
    if not msgs:
        msgs = ["本轮未触发工件质量告警。" if len(items) == 3 else "尚未收齐三件。"]
    for i, msg in enumerate(msgs):
        p.text(34, 702 + 22 * i, msg, 9, WARN if "号" in msg else TEAL, width=526)
    return p.save(
        folder / "三件汇总.pdf",
        "计时按参考规则取 600 秒。未提供赛事真值和评分细则，不计算官方得分。",
    )


def contest_report(data, folder):
    return _guard(folder, _round, data, Path(folder))


def _rotation(data, folder):
    p = Page("转台回转检查")
    fine = data["test"] == "short_return"
    p.top(
        "转台回转检查",
        "模拟演练" if data["synthetic"] else "相机观测",
        f"指令步距 {data['step_deg']:g}°     ·    每向 {data['cycles_per_direction']} 次    ·    {data['stations']} 个工位    ·    不开光",
    )
    p.metric(
        34,
        140,
        167,
        "往返残差  /  °" if fine else "单圈闭合最大值  /  °",
        f"{data['peak_closure_deg']:.4f}",
        True,
    )
    p.metric(211, 140, 169, "重复性极差  /  °", f"{data['repeatability_range_deg']:.4f}")
    p.metric(390, 140, 171, "正反向差异  /  °", f"{data['directional_difference_deg']:.4f}")
    p.section(238, "各工位实测角度与指令角度之差")
    with (folder / "rotation.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    limit = max(0.05, max(abs(float(r["error_deg"])) for r in rows) * 1.1)
    p.rect(34, 252, 527, 165, BG, 4)
    for q in (-1, 0, 1):
        y = 333 - q * 62
        p.stroke(105, y, 546, y, "#94A7B0" if q == 0 else EDGE, 0.75)
        p.text(93, y + 3, f"{q*limit:+.3f}°", 8, GRAY, False, "right")
    last = (105, 333)
    for j, row in enumerate(rows):
        pt = (105 + 441 * (j + 1) / len(rows), 333 - 62 * float(row["error_deg"]) / limit)
        p.stroke(*last, *pt, TEAL if int(row["direction"]) > 0 else "#DC7825", 1.3)
        last = pt
    p.text(36, 438, "绿色为正向，橙色为反向。横轴按采集顺序排列。", 9, GRAY)
    p.section(477, "测角统计")
    p.table(
        492,
        [208, 159, 160],
        ["指标", "观测值", "单位"],
        [
            ["单步最大绝对偏差", f"{data['peak_step_error_deg']:.4f}", "度"],
            ["位置偏差均方根", f"{data['position_rms_deg']:.4f}", "度"],
            ["最大重投影误差", f"{data['peak_fit_px']:.3f}", "像素"],
            ["本次用时", f"{data['elapsed_s']:.2f}", "秒"],
        ],
        line=25,
    )
    p.text(34, 651, "试用复核结果", 11, TEAL, True)
    for i, msg in enumerate(
        data["warnings"] or ["未触发当前软件阈值。标靶固定、相机稳定性和打印精度会影响测角结果。"]
    ):
        p.text(34, 678 + 20 * i, msg, 10, WARN if data["warnings"] else GRAY, width=525)
    return p.save(
        folder / "回转检查.pdf",
        "正反向差异包含装夹和测角误差，不能单独判定为机械回差。逐工位数据见 rotation.csv。",
    )


def rotation_report(data, folder):
    return _guard(folder, _rotation, data, Path(folder))
