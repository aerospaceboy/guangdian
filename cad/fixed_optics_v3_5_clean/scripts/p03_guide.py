"""Produce a dimensioned three-page field guide from verified 3MF cross-sections."""

from pathlib import Path
import sys, os, math, json
from p03_fixed import OUT, R, PICS, AUDIT, FORK, layout, hole
from p03_check import unpack, solid
from p03_plates import TEST, REST, CAPS, DIRECT

sys.path.append(str(R.parents[1] / "build/opto2-libs"))
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

INK = "#193345"
GRAY = "#496475"
TEAL = "#007570"
LINE = "#CEDCE1"
LIGHT = "#F0F5F5"
ORANGE = "#AE540F"
CREAM = "#FFF1DC"
WHITE = "#FFFFFF"
MINT = "#E3F4F1"
W, H = 842.0, 595.0


def jsonfile(name):
    return json.loads((AUDIT / (name + ".json")).read_text("utf8"))


def main(dst):
    if dst.exists():
        raise FileExistsError(dst)
    for name, file in [("P03", "msyh.ttc"), ("P03b", "msyhbd.ttc")]:
        pdfmetrics.registerFont(
            TTFont(name, str(Path(os.environ["WINDIR"]) / "Fonts" / file), subfontIndex=0)
        )
    canvas = Canvas(str(dst), pagesize=(W, H), pageCompression=1)
    canvas.setTitle("V3.5 光学叉座 · 固定孔与旧件复用")
    canvas.setAuthor("Opto3D")

    def rect(x, y, w, h, color=LIGHT, r=0):
        canvas.setFillColor(color)
        canvas.roundRect(x, H - y - h, w, h, r, fill=1, stroke=0)

    def text(x, y, s, sz=11, col=INK, b=False, align="left", width=None):
        face = "P03b" if b else "P03"
        s = str(s)
        if width:
            while canvas.stringWidth(s, face, sz) > width and sz > 8.5:
                sz -= 0.25
            assert canvas.stringWidth(s, face, sz) <= width, (s, width)
        canvas.setFont(face, sz)
        canvas.setFillColor(col)
        {
            "left": canvas.drawString,
            "right": canvas.drawRightString,
            "center": canvas.drawCentredString,
        }[align](x, H - y, s)

    def line(a, b, c, d, color=LINE, width=0.7):
        canvas.setStrokeColor(color)
        canvas.setLineWidth(width)
        canvas.line(a, H - b, c, H - d)

    def pic(x, y, w, h, key):
        canvas.drawImage(
            ImageReader(str(PICS / ("CAD_" + key + ".png"))),
            x,
            H - y - h,
            w,
            h,
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )

    def head(title, subtitle, n):
        rect(0, 0, W, 5, TEAL)
        text(32, 28, "V3.5     /     P03     光学夹具", 10, TEAL, True)
        text(810, 28, f"定角选件     ·     毫米     /     {n:02d}    03", 9.5, GRAY, False, "right")
        text(32, 62, title, 23, INK, True)
        text(32, 84, subtitle, 11, GRAY, width=777)
        line(32, 99, 810, 99)

    def foot(s, n):
        line(32, 557, 810, 557)
        text(32, 577, s, 9, GRAY, width=706)
        text(810, 577, f"{n:02d}   /   03", 9, TEAL, True, "right")
        canvas.showPage()

    def table(y, widths, titles, rows, h=28):
        for j, row in enumerate([titles, *rows]):
            x = 32
            rect(x, y, sum(widths), h, INK if not j else (LIGHT if j % 2 else WHITE))
            for item, w in zip(row, widths):
                text(
                    x + w / 2,
                    y + h * 0.645,
                    item,
                    10 if j else 10.25,
                    INK if j else WHITE,
                    not j,
                    "center",
                    w - 13,
                )
                x += w
            y += h
        line(32, y, 810, y)

    head(
        "保留枢轴，用一个圆孔定角",
        "下图用右激光叉演示。每片耳板保留下方 Ø4.5 枢轴孔，原弧槽处改为一个 Ø4.4 定角孔。两孔中心距 22。",
        1,
    )
    for j, (label, tag, caption, kind, colour, box) in enumerate(
        [
            ("原叉座", "可调", "保留原件，可用于初装找正。", "old", GRAY, LIGHT),
            ("一体定角叉", "01F", "取消弧槽，直接与夹具上的嵌件对孔。", "direct", ORANGE, CREAM),
            ("旧叉加定角盖", "01K", "原叉不改孔，每片耳板外侧加一片盖。", "reuse", TEAL, MINT),
        ]
    ):
        x = 32 + 263 * j
        rect(x, 114, 252, 249, box, 7)
        text(x + 14, 139, label, 14, colour, True)
        text(x + 238, 138, tag, 11, colour, True, "right")
        pic(x + 8, 141, 236, 197, kind)
        text(x + 126, 347, caption, 10, INK, False, "center", 233)
    text(32, 394, "三处孔位   /   局部 +Y 向叉口，+Z 向上", 12, TEAL, True)
    rows = []
    for name, where, keynum in [
        ("camera", "相机 · 右挂", "一道"),
        ("A", "激光 A · 左挂", "两道"),
        ("B", "激光 B · 右挂", "两道"),
    ]:
        y, z = hole(name)
        rows.append(
            [where, f"{layout[name][2]:.3f}°", f"+{y:.3f}", f"+{z:.3f}", keynum, FORK[name]]
        )
    table(
        405,
        [148, 98, 105, 105, 107, 215],
        ["安装位置", "俯角", "ΔY", "ΔZ", "识别缺口", "一体叉图号"],
        rows,
        27,
    )
    text(
        32,
        539,
        "已打完 01 盘时，先试定角盖。若要求叉座本体完全没有弧槽，选 01F。两种方案只装一种。",
        11,
        TEAL,
        True,
    )
    foot("保留 2020 型材安装用的两条直槽。图中颜色区分结构，打印材料颜色自选。", 1)
    head(
        "旧叉复用与安装顺序",
        "定角盖厚 1.6。长折边靠上沿，短折边卡在叉口前沿，Ø3.6 防反凸柱伸入旧弧槽。两片盖互为镜像。",
        2,
    )
    rect(32, 112, 307, 246, LIGHT, 6)
    pic(43, 116, 282, 215, "assembled")
    text(185, 345, "从外向内穿入 M4×16、平垫、定角盖和叉耳", 9.8, GRAY, False, "center", 291)
    steps = [
        ("先固定空叉", "原 M5×20 和调整垫照用。将相机架、激光夹各自预装好，先不接线。"),
        ("水平装入夹具", "先相机，后 A、B。由叉口水平推入，左右枢轴螺钉先轻带几牙。"),
        ("装盖并对孔", "一道缺口装相机，两道装激光。横竖折边同时靠实，凸柱自然入槽。"),
        ("检查后锁紧", "两侧上孔都能徒手起牙后，交替锁四颗螺钉。不可用螺钉强拉对位。"),
        ("复查光学姿态", "检查垫片平贴和角度回差，再布线、装顶拉板。装机后复测并标定。"),
    ]
    for i, (title, desc) in enumerate(steps):
        y = 113 + i * 50
        rect(361, y + 2, 25, 24, MINT, 5)
        text(373.5, y + 19, f"{i+1:02d}", 10, TEAL, True, "center")
        text(396, y + 14, title, 11.5, INK, True)
        text(396, y + 32, desc, 10.2, GRAY, width=410)
    text(32, 388, "选择打印盘   /   01K 全套或 01T 加 01R，二选一", 12, TEAL, True)
    rows = []
    for k, seq, comment in [
        (TEST, "先试配", "相机和激光各一片，试好后保留"),
        (REST, "试配后补齐", "与 01T 合计六片"),
        (CAPS, "一次打全", "已打印原叉时可直接选用"),
        (DIRECT, "换整叉", "只换三只 P03，不再装定角盖"),
    ]:
        a = jsonfile(k)["slice"]
        mins = round(a["seconds"] / 60)
        rows.append(
            [
                k[:3],
                seq,
                a["count"],
                f"{a['grams']:.2f} g",
                f"{mins//60} 小时 {mins%60} 分" if mins >= 60 else f"{mins} 分钟",
                "开" if a["support"] else "关",
                comment,
            ]
        )
    table(
        398,
        [75, 103, 68, 88, 113, 72, 259],
        ["盘号", "使用方式", "件数", "耗材", "预估用时", "支撑", "备注"],
        rows,
        26,
    )
    text(
        32,
        546,
        "A1 · 0.4 喷嘴 · PLA Basic · 层高 0.10 · 首层 0.20 · 4 道墙 · 35% 填充。按原比例和摆放方向导入。",
        10,
        GRAY,
    )
    foot("切片为离线估算。普通几何 3MF 不锁定切片参数，打印前自行核对支撑、层高与轮廓。", 2)
    head(
        "孔位与紧固复核",
        "两幅剖面都将叉口画在右侧。以枢轴中心为原点，向叉口和向上为正。激光 A 的型材安装座在另一侧，俯角与 B 相同。",
        3,
    )
    meshes = unpack()
    for n, x, tag in [("camera", 32, "相机　/　51.892°"), ("B", 428, "激光 A、B　/　66.438°")]:
        rect(x, 115, 382, 226, LIGHT, 6)
        text(x + 16, 139, tag, 13, TEAL, True)
        y, z = hole(n)
        # Plot the actual solid cross-section from the read-back 3MF.
        contours = solid(meshes[FORK[n]][:, :, [1, 2, 0]]).slice(29.3).to_polygons()
        cx = x + 110
        cy = 214
        scale = 2.35
        p = canvas.beginPath()
        for contour in contours:
            for j, (a, b) in enumerate(contour):
                (p.moveTo if j == 0 else p.lineTo)(cx + a * scale, H - cy + b * scale)
            p.close()
        canvas.setFillColor("#FFE2B1")
        canvas.setStrokeColor("#9F6228")
        canvas.setLineWidth(0.85)
        canvas.drawPath(p, fill=1, stroke=1, fillMode=0)
        u = cx + y * scale
        t = cy - z * scale
        line(cx, cy, u, t, TEAL, 1)
        for a, b in ((cx, cy), (u, t)):
            line(a - 8, b, a + 8, b, INK, 0.65)
            line(a, b - 8, a, b + 8, INK, 0.65)
        line(u + 8, t, x + 222, t, TEAL, 1)
        text(x + 226, t + 3, "定角孔   Ø4.4", 11, TEAL, True)
        line(cx + 8, cy, x + 222, cy, GRAY, 0.8)
        text(x + 226, cy + 3, "枢轴孔   Ø4.5", 11, INK, True)
        text(x + 226, 252, f"向叉口  +{y:.3f}", 11, INK)
        text(x + 226, 274, f"向上      +{z:.3f}", 11, INK)
        text(x + 226, 296, "中心距   22.000", 11, INK)
        text(x + 16, 329, "图示以剖面为准，不可按纸面比例钻孔。", 9.2, GRAY)
    text(32, 371, "同一套 M4×16 螺钉、Ø9×1 平垫和 M4 铜嵌件，三处合计各 12 件", 12, TEAL, True)
    table(
        384,
        [178, 79, 100, 88, 88, 130, 115],
        ["连接位置", "螺钉", "平垫与盖", "耳厚", "单侧间隙", "名义旋入量", "至盲底余量"],
        [
            ["原枢轴及一体叉上下孔", "M4×16", "1.0", "8.0", "0.3", "6.7", "1.5"],
            ["旧叉加盖，仅上方定角孔", "M4×16", "1.0 + 1.6", "8.0", "0.3", "5.1", "3.1"],
        ],
        26,
    )
    rect(32, 478, 778, 64, CREAM, 6)
    text(46, 498, "装配前检查", 11, ORANGE, True)
    text(
        46,
        517,
        "名义角由两孔中心线确定。孔隙、打印收缩、嵌件安装和型材垂直度都会影响实际角度。夹紧后应复测，实机光平面仍需标定。",
        10,
        INK,
        width=746,
    )
    text(
        46,
        533,
        "若盖片翘起或两侧螺钉不能自然起牙，先拆盖检查。保留原槽找正，禁止扩孔硬装或叠加垫片。",
        10,
        INK,
        width=746,
    )
    foot(
        "数字检查适用于名义几何。实际配合、抗滑移、热变形及锁紧寿命均需实物验证。装配时断电，保持激光断开。",
        3,
    )
    canvas.save()


if __name__ == "__main__":
    main(OUT / "P03_装配与选件.pdf")
