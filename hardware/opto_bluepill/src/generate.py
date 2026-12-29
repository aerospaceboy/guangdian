"""Author the folder-format 嘉立创EDA project using native library records."""

from placement import *
from copy import deepcopy
import datetime, hashlib, os, sys, csv


def uid(s):
    return hashlib.sha256(("OP3D.BP.B." + s).encode()).hexdigest()[:16]


def j(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def dump(path, recs):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text("".join(j(a) + "||" + j(b) + "|\n" for a, b in recs), encoding="utf8", newline="\n")


docfolder = ROOT / "rebuild" / NAME
BOARD = uid("board")
SCH = uid("system")
PCB = uid("pcb")
sheets = ["01 Power", "02 Interlock", "03 Controller", "04 Acquisition", "05 X42S TTL"]
frames = [
    (
        "Power distribution",
        [
            ("01   Input protection  /  12 V DC", "J1 F1 Q1 R1 D1 D2 C1"),
            ("02   Motor switch  /  hardware enable", "Q2 R2 D3 R46 R3 Q3 R4"),
            ("03   Motor branch  /  1.5 A hold", "F2 D4 C2"),
            ("04   5 V regulator  /  1 A", "U1 C3 C4 C5"),
            ("05   Blue Pill 5 V feed  /  3.3 V from module", "F6 D9 R18 C6 C7 C8 R5 D5"),
        ],
        "12 V regulated input. Motor power is gated by K1. The USB port does not supply the board.",
    ),
    (
        "Interlock and laser outputs",
        [
            ("01   NC emergency stop + NC guard + NO reset", "J3 F3 K1 D6"),
            ("02   Armed feedback  /  active low", "R6 Q4 R7 R8 R9 D7"),
            ("03   Active-low one-of-four decoder", "U3 C9 R10 R11 F4"),
            ("04   Laser A  /  5 V high side", "J4 Q5 R12 R14 R16"),
            ("05   Laser B  /  5 V high side", "J5 Q6 R13 R15 R17"),
        ],
        "LA / LB: 00 and 11 = both off. K1 drops the laser supply. Single-channel prototype. Validate guard, emergency stop and restart on bench.",
    ),
    (
        "Blue Pill F103C8 / CB",
        [
            ("01   Plug-in controller   /   2 x 20 contacts", "H1 H2"),
            ("02   Module supply  /  VBAT link, no external battery", "R19 C10 C11"),
            ("03   Interlock sense  /  5 V tolerant Schmitt input", "U11 C12 R22"),
            ("04   PC serial  /  CH340N, 5 V USB bus power", "U4 C15 C16"),
            ("05   TXU0202  /  A side: Blue Pill, B side: CH340N", "U2 C13 C14 R20 R21"),
        ],
        "USB on the module faces LEFT. Use J7 on the carrier. Keep module USB disconnected. Connect the debugger to the 4-pin SWD port on the module.",
    ),
    (
        "USB and acquisition timing",
        [
            ("01   USB-C  /  device only", "J7 U5 R24 R25 C20"),
            ("02   PB9 run indicator", "R23 D8"),
            ("03   Home sensor  /  Schmitt input", "J8 F5 C21 R29 R30 C22 U6 C23"),
            ("04   Camera trigger  /  open drain", "J9 Q7 R31 R32"),
            ("05   Exposure feedback  /  optional", "R33 R34 U7 C24"),
        ],
        "Camera video goes directly to the PC. Use the camera I/O harness only. Check Line0 polarity. 5 V maximum at return inputs.",
    ),
    (
        "X42S  /  8-way direct harness",
        [
            ("01   SH-XH2.54-8PZZ  /  PCB pitch 2.50 mm  /  straight-through", "J2 R35 SW1"),
            ("02   Pulse drivers  /  5 V active high", "U8"),
            ("03   Pulse series resistors and pull-downs", "C25 R36 R37 R38 R39 R40 R41"),
            ("04   Host TX to X42S RX  /  pin 7", "U9 C26 R42"),
            ("05   X42S TX to host RX  /  pin 8", "U10 C27 R43 R44"),
        ],
        "TTL version: both SW1 switches ON. COM tied to GND via R35. No RS-232, CAN or RS-485 adapter. Never attach phase wires to J2.",
    ),
]


def project():
    profile = dict(
        boards={BOARD: dict(uuid=BOARD, title="Opto3D", zIndex=1)},
        schematics={SCH: dict(uuid=SCH, name="Control", board=BOARD)},
        sheets={},
        pcbs={PCB: dict(uuid=PCB, title="Opto3D_B", board=BOARD, parent_uuid="")},
        panels={},
        blockSymbols={},
        simSchematics={},
        simulations={},
    )
    for i, name in enumerate(sheets):
        k = uid(name)
        profile["sheets"][k] = dict(uuid=k, title=name, schematic_uuid=SCH, zIndex=i + 1)
    cfg = dict(
        UNIVERSAL=dict(
            dataType="UNIVERSAL",
            data=dict(
                allowLibRename=True,
                defaultNetName=True,
                wireMultipleNet=True,
                netFlagCrossLayerConnection=True,
                netLabelCrossPageConnection=True,
                multipartCrossLayer=True,
                nonElectronicAddIntoBom=False,
                nonElectronicUpdatePcb=False,
            ),
        )
    )
    h = dict(
        name=NAME,
        content="Opto3D | Blue Pill F103C8 / CB | V3.5 | 12 V | X42S TTL | Rev B",
        archive=False,
        cbb_project=0,
        thumb="",
        ticket=1,
        g_ticket=1,
        boards=[],
        block_symbol_attrs_groups={},
        branch_uuid="",
        pcb_count=1,
        format="folder",
        config=dict(settings=cfg),
        profile=profile,
    )
    docfolder.mkdir(exist_ok=True, parents=True)
    (docfolder / (NAME + ".eprj3")).write_text(json.dumps(h, ensure_ascii=False, indent=2), "utf8")


class Doc:
    def __init__(self, typ, k, md):
        self.k = k
        self.q = []
        self.add(
            "DOCHEAD",
            dict(
                docType=typ,
                client=uid("client"),
                uuid=k,
                updateTime=1798262400000,
                version="1798262400000",
                editVersion="4.1.128",
                user={},
            ),
            None,
        )
        self.add("META", md, "META")

    def add(self, t, b, key=""):
        i = len(self.q) + 1
        h = dict(type=t, ticket=i)
        if key != None:
            h["id"] = key or uid(self.k + "-" + str(i))
        self.q.append((h, b))
        return h.get("id")

    def export(self, path, refs):
        need = {q[0][1]["uuid"] for r in refs for q in lib[C[r]["id"]]}
        dump(path, [rec for (typ, u), q in docs.items() if u in need for rec in q] + self.q)


def attrs(ref):
    q, s, f = lib[C[ref]["id"]]
    return {
        "Device": q[0][1]["uuid"],
        "Symbol": s[0][1]["uuid"],
        "Footprint": f[0][1]["uuid"],
        "Unique ID": uid("ref" + ref),
        "Designator": ref,
        "Name": C[ref]["label"],
        "Add into BOM": "yes",
        "Convert to PCB": "yes",
    }


def schematic():
    base = docfolder / "sch" / "Control"
    dump(
        base / "Control.ecfg",
        Doc("SCH", SCH, dict(title="Control", source="", board=BOARD, zIndex=None)).q,
    )
    for pg, (title, groups, note) in enumerate(frames, 1):
        name = sheets[pg - 1]
        sch = Doc("SCH_PAGE", uid(name), dict(title=name, source="", schematic=SCH, zIndex=pg))

        def put(k, **kwargs):
            return sch.add(
                k, dict(groupId="", locked=False, zIndex=len(sch.q), yAxisDirection="up", **kwargs)
            )

        def attr(
            pid, key, value, x=None, y=None, align="LEFT_BOTTOM", show=False, rot=0, size=8, color=None
        ):
            return put(
                "ATTR",
                parentId=pid,
                key=key,
                value=value,
                keyVisible=False,
                valueVisible=show,
                x=x,
                y=y,
                rotation=rot,
                color=color,
                fillColor=None,
                fontFamily=None,
                fontSize=size,
                strikeout=False,
                underline=False,
                italic=False,
                fontWeight=False,
                align=align,
                version="2.0",
            )

        def text(x, y, value, size=10, col="#174D64", align="LEFT_MIDDLE", bold=False):
            return put(
                "TEXT",
                x=x,
                y=y,
                rotation=0,
                color=col,
                fontFamily=None,
                fontSize=size,
                fontWeight=bold,
                italic=False,
                underline=False,
                strikeout=False,
                align=align,
                value=value,
                fillColor=None,
            )

        def frame(x, y, w, h, col="#ABBDC4"):
            put(
                "RECT",
                dotX1=x,
                dotY1=y,
                dotX2=x + w,
                dotY2=y - h,
                radiusX=0,
                radiusY=0,
                rotation=0,
                strokeColor=col,
                strokeStyle=None,
                fillColor=None,
                strokeWidth=1,
                fillStyle=None,
            )

        sch.add("CANVAS", dict(originX=0, originY=0, yAxisDirection="up"), "CANVAS")
        frame(0, 1080, 1660, 1080, "#174D64")
        text(30, 1042, "OPTO3D    /    " + title, 21, "#143B50", bold=True)
        text(1630, 1042, f"REV B     /     {pg:02d}     OF     05", 13, "#008378", "RIGHT_MIDDLE", True)
        text(30, 24, note, 10, "#704421")
        included = []
        rails = {}

        def wirepath(route, net, at, align="CENTER_BOTTOM"):
            wire = put("WIRE")
            for (px, py), (ex, ey) in zip(route, route[1:]):
                sch.add(
                    "LINE",
                    dict(
                        lineGroup=wire,
                        startX=px,
                        startY=py,
                        endX=ex,
                        endY=ey,
                        strokeColor=None,
                        strokeStyle=None,
                        fillColor=None,
                        strokeWidth=None,
                        fillStyle=None,
                        yAxisDirection="up",
                    ),
                )
            attr(wire, "NET", net, *at, align, True, 0, 7, "#116A56")

        connected = {
            "R3": "MOTOR_BASE",
            "Q3": "MOTOR_BASE",
            "R6": "ARM_BASE",
            "Q4": "ARM_BASE",
            "R30": "HF",
            "C22": "HF",
            "R31": "TG",
            "R32": "TG",
            "R5": "LED_PWR",
            "D5": "LED_PWR",
            "R9": "LED_ARM",
            "D7": "LED_ARM",
            "R23": "LED_RUN",
            "D8": "LED_RUN",
            "D9": "BP_SRC",
            "R18": "BP_SRC",
        }
        banks = {k for k in "C10 C11 C4 C5".split()}

        def component(r, unit, x, y):
            it = C[r]
            d, s, f = lib[it["id"]]
            pid, part = get(s, "PART")[unit]
            rotation = 180 if r in ("D5", "D7", "D8", "D9") else 270 if r in banks else 0
            code = put("COMPONENT", partId=pid, x=x, y=y, rotation=rotation, isMirror=False, attrs={})
            pins = []
            for key, b in get(s, "PIN"):
                if b["partId"] != pid:
                    continue
                number = next(
                    z["value"]
                    for _, z in get(s, "ATTR")
                    if z["key"] == "Pin Number" and z["parentId"] == key
                )
                b = b.copy()
                ox, oy = rotate(b["x"], -b["y"], rotation)
                b.update(x=ox, y=-oy, rotation=(b["rotation"] + rotation) % 360)
                pins.append((key, number, b))
            hi = max(part.get("BBOX", [0, 0, 0, 0])[-1], max(b["y"] for _, _, b in pins))
            up = any(b["rotation"] == 270 for _, _, b in pins)
            namex = x - 59 if up else x
            hy = y + hi + (29 if up else 23)
            if r in ["D5", "D7", "D8"]:
                hy = y + 39
            if r == "K1":
                namex = x - 105
            if r in banks:
                namex = x + 32
                hy = y + 9
            for key, val in attrs(r).items():
                if key == "Designator":
                    attr(code, key, val, namex, hy, "CENTER_BOTTOM", True, size=11, color="#004E72")
                elif key == "Name":
                    attr(code, key, None)
                    text(namex, hy - 8, val, 8, "#845201", "CENTER_MIDDLE")
                else:
                    attr(code, key, val)
            for key, number, b in pins:
                px = x + b["x"]
                py = y + b["y"]
                ang = b["rotation"] % 360
                net = it["pins"].get(number)
                if not net:
                    attr(code + "-" + key, "NO_CONNECT", "yes", px, py)
                    continue
                if r in banks or connected.get(r) == net:
                    rails.setdefault((row, net, r in banks), []).append((px, py, x, y))
                    continue
                dx, dy = {0: (-1, 0), 180: (1, 0), 90: (0, -1), 270: (0, 1)}[ang]
                length = 20 if r not in ["U4", "J7", "U5"] else 15
                ex = px + dx * length
                ey = py + dy * length
                wire = put("WIRE")
                sch.add(
                    "LINE",
                    dict(
                        lineGroup=wire,
                        startX=px,
                        startY=py,
                        endX=ex,
                        endY=ey,
                        strokeColor=None,
                        strokeStyle=None,
                        fillColor=None,
                        strokeWidth=None,
                        fillStyle=None,
                        yAxisDirection="up",
                    ),
                )
                anchor = "RIGHT_MIDDLE" if dx < 0 or dy < 0 else "LEFT_MIDDLE"
                attr(
                    wire,
                    "NET",
                    net,
                    ex + dx * 2,
                    ey + dy * 2,
                    anchor,
                    True,
                    90 if dy else 0,
                    7,
                    "#116A56",
                )

        for row, (caption, rs) in enumerate(groups):
            refs = rs.split()
            included += refs
            parts = [(r, i) for r in refs for i in range(len(get(lib[C[r]["id"]][1], "PART")))]
            if pg == 3 and row == 0:
                frame(20, 1000, 555, 944)
                text(36, 975, caption, 12, bold=True)
                for x, y, ref, names in [(165, 790, "H1", TOP_ROW), (425, 790, "H2", BOT_ROW)]:
                    component(ref, 0, x, y)
                    for i, lab in enumerate(names):
                        text(x + 32, y + 95 - i * 10, lab, 7, "#005C8B")
                text(
                    297,
                    623,
                    "TOP VIEW   /   USB END LEFT    +    SWD END RIGHT",
                    12,
                    align="CENTER_MIDDLE",
                    bold=True,
                )
                for k, phase in enumerate(
                    [
                        "H1   G   G   3V3   R   B11  B10  B1  B0  A7  A6  A5  A4  A3  A2  A1  A0  C15  C14  C13  VB",
                        "H2   B12  B13  B14  B15  A8  A9  A10  A11  A12  A15  B3  B4  B5  B6  B7  B8  B9  5V  G  3V3",
                    ]
                ):
                    text(298, 580 - k * 45, phase, 9, "#173548", "CENTER_MIDDLE")
                for k, (fn, details) in enumerate(
                    [
                        ("01    PC", "USART1 on PA9 / PA10 via J7"),
                        ("02    X42S", "USART2 on PA2 / PA3 + TIM4_CH1 on PB6"),
                        ("03    HOME", "PA0 = Hall input, PB1 = active-low arm sense"),
                        ("04    LASERS", "PB12 = A, PB13 = B. Disable both before switching."),
                        ("05    CAMERA", "PA8 = trigger, PA1 = exposure return"),
                        ("06    SWD", "Use the 4-pin header on the module. No power injection."),
                        ("07    SUPPLY", "H2.18 = 5 V input. Both 3V3 pins supply logic."),
                    ]
                ):
                    text(57, 465 - k * 50, fn, 10, "#116A56", bold=True)
                    text(180, 465 - k * 50, details, 10)
                continue
            left = 596 if pg == 3 else 20
            top = 1000 - (row - 1) * 238 if pg == 3 else 1000 - row * 190
            high = 230 if pg == 3 else 184
            if pg == 4 and row == 0:
                high = 208
            if pg == 4 and row == 1:
                top -= 24
                high -= 24
            frame(left, top, 1640 - left, high)
            text(left + 15, top - 18, caption, 11, "#106561", bold=True)
            for k, (r, idx) in enumerate(parts):
                cx = round((left + (1640 - left) * (k + 0.5) / len(parts)) / 5) * 5
                cy = round((top - high / 2 - 15) / 5) * 5
                component(r, idx, cx, cy)
        for (ri, net, isbank), points in rails.items():
            points.sort()
            if isbank:
                sy = points[0][3] + (45 if net != "GND" else -45)
                start = points[0][0] - 35
                for x, y, *_ in points:
                    wirepath([(x, y), (x, sy), (start, sy)], net, (start, sy + 2), "LEFT_BOTTOM")
                    start = x
            else:
                assert len(points) == 2, (net, points)
                (x, y, _, _), (v, w, _, _) = points
                assert y == w, (net, y, w)
                wirepath([(x, y), (v, w)], net, ((x + v) / 2, y + 2))
        assert sorted(included) == sorted(r for r, t in C.items() if t["page"] == pg)
        sch.export(base / (name + ".esch2"), included)


jsonkey = j


def mm(v):
    return round(v / 0.0254, 4)


def layout_board():
    pcb = Doc("PCB", PCB, dict(title="Opto3D_B", parent="", source="", board=BOARD, zIndex=None))
    for h, b in json.loads((ROOT / "src/stack.json").read_text("utf8")):
        if h["type"] == "PREFERENCE":
            b.setdefault("preferenceConfig", None)
        if h["type"] == "PRIMITIVE":
            b.setdefault("display", True)
        pcb.add(h["type"], b, h.get("id"))

    def prim(t, **a):
        return pcb.add(t, dict(partitionId="", groupId=0, locked=False, zIndex=len(pcb.q), **a))

    def textprops(x, y, deg, height, align="CENTER_MIDDLE", layer=3):
        return dict(
            layerId=layer,
            x=mm(x) if x != None else None,
            y=mm(-y) if y != None else None,
            fontFamily="default",
            fontSize=mm(height),
            strokeWidth=mm(0.15 if height < 1.1 else 0.18),
            bold=False,
            italic=False,
            origin=align,
            angle=deg,
            reverse=False,
            expansion=0,
            mirror=False,
        )

    def ink(x, y, value, h=1, deg=0, layer=3):
        prim("STRING", text=value, **textprops(x, y, deg, h, layer=layer))

    for n in sorted({p["net"] for p in pads if p["net"]}):
        pcb.add(
            "NET",
            dict(
                netType=None,
                specialColor=None,
                retLine=True,
                differentialName=None,
                isPositiveNet=False,
                equalLengthGroupName=None,
            ),
            jsonkey(["NET", n]),
        )
    prim(
        "POLY",
        netName="",
        layerId=11,
        width=mm(0.1),
        path=["R", 0, 0, mm(100), mm(72), 0, mm(1.5)],
        polyType="BOARD_OUTLINE",
    )
    for x, y in HOLES:
        prim(
            "FILL",
            netName="",
            layerId=12,
            width=0.1,
            fillStyle="SOLID",
            path=[["CIRCLE", mm(x), mm(-y), mm(1.75)]],
            isBridgingCopper=False,
            networkList=[],
            refs=[],
        )
        prim(
            "REGION",
            layerId=12,
            width=0.1,
            regionType="PROHIBIT",
            prohibitType=["COPPER"],
            path=[["CIRCLE", mm(x), mm(-y), mm(4)]],
        )
        prim(
            "POLY",
            layerId=3,
            width=mm(0.16),
            path=["CIRCLE", mm(x), mm(-y), mm(3.7)],
            polyType="NORMAL",
            netName="",
        )
    # Both layers are poured by the native editor. No fictitious airwire stubs.
    for i in [1, 2]:
        prim(
            "POUR",
            netName="GND",
            layerId=i,
            width=0.2,
            name="GND_" + str(i),
            order=i,
            path=[["R", mm(0.4), mm(-0.4), mm(99.2), mm(71.2), 0, mm(1.2)]],
            pourType={"pourType": "SOLID", "fineness": 8},
            keepIsland=False,
        )
    label = []
    reserved = list(rect.values()) + [Point(x, y).buffer(4.2) for x, y in HOLES]
    fixed = [
        (76, 1.0, "X42S    TTL    8P", 0.80, 0),
        (16.1, 12, "-     +12", 0.92, 0),
        (3.5, 22, "SAFETY", 0.88, 0),
        (4.4, 42, "A +5V", 0.85, 0),
        (4.4, 52.3, "B +5V", 0.85, 0),
        (95, 18.3, "HOME", 0.92, 0),
        (95, 45.9, "CAM", 0.9, 0),
        (80, 28.9, "TTL ON", 0.87, 0),
        (25, 66, "OPTO3D   /   V3.5", 1.55, 0),
        (25, 69.2, "BLUE PILL    REV B", 0.95, 0),
        (45, 65, "PC:  USB-C   >", 1.05, 0),
        (45, 68.1, "CH340N", 0.87, 0),
        (57.6, 39.8, "STM32F103    BLUE PILL", 1.35, 0),
        (57.6, 42.15, "C8T6  /  CBT6     15.24 mm", 0.90, 0),
        (36.2, 40.3, "< USB", 1.1, 0),
        (79.3, 40.3, "SWD >", 1.15, 0),
    ]
    for k, names in enumerate([TOP_ROW, BOT_ROW]):
        for i, n in enumerate(names):
            short = n.replace("GND", "G").replace("NRST", "R").replace("VBAT", "VB")
            if short.startswith("P"):
                short = short[1:]
            x = BX + (i - 9.5) * 2.54
            fixed.append((x, 35.4 if k == 0 else 45.2, short, 0.73, 0))
    for x, y, t, h, a in fixed:
        if not t:
            continue
        ink(x, y, t, h, a)
        reserved.append(box(x - len(t) * h * 0.47, y - h * 0.8, x + len(t) * h * 0.47, y + h * 0.8))
    for j in ["J1", "J2", "J3", "J4", "J5", "J8", "J9"]:
        p = byid[j + ".1"]
        x = p["x"]
        y = p["y"]
        if j == "J2":
            x = 65.6
            y = 9.2
        if j == "J1":
            x = 20.4
            y = 11.6
        if j == "J3":
            x = 8.65
        if j in ["J4", "J5"]:
            x = 0.78
        if j in ["J8", "J9"]:
            x = 99.25
        ink(x, y, "1", 0.8)
        reserved.append(box(x - 0.5, y - 0.65, x + 0.5, y + 0.65))
    for x, y, t, h in [
        (50, 12.5, "OPTO3D    /    12 V DC    /    REV B", 1.5),
        (50, 17, "J2    1:VM    2:GND    3:COM    4:EN    5:STEP    6:DIR    7:RX    8:TX", 0.94),
        (50, 21, "J3     1-2  STOP NC      3-4  DOOR NC      5-6  ARM NO", 1.0),
        (50, 25, "J4 / J5    1:+5V  2:GND         J8    1:5V  2:GND  3:HALL", 0.96),
        (50, 29, "J9     1:5V   2:TRIG-   3:GND   4:EXPO       SW1    TTL ONLY", 0.96),
        (50, 38, "BLUE PILL   /   USB ON LEFT WHEN VIEWED FROM TOP", 1.05),
        (50, 42, "USE J7 FOR PC        NO SECOND USB POWER", 1.0),
    ]:
        ink(x, y, t, h, 0, 4)

    def mark(r):
        x0, y0, x1, y1 = rect[r].bounds
        cx = (x0 + x1) / 2
        cy = (y0 + y1) / 2
        for h in [0.85, 0.76]:
            w = len(r) * h * 0.9 + 0.28
            hh = h * 1.55
            test = []
            for off in [0, 0.65, 1.3, 2.0, 2.7, 3.4, 4.1]:
                for shift in [0, 0.85, -0.85, 1.7, -1.7, 2.55, -2.55]:
                    for a in [0, 90]:
                        tw, th = (w, hh) if a == 0 else (hh, w)
                        for x, y in [
                            (cx + shift, y0 - th / 2 - 0.24 - off),
                            (cx + shift, y1 + th / 2 + 0.24 + off),
                            (x0 - tw / 2 - 0.24 - off, cy + shift),
                            (x1 + tw / 2 + 0.24 + off, cy + shift),
                        ]:
                            test.append((off + abs(shift) * 0.64 + a / 200, x, y, a, tw, th))
            for _, x, y, a, tw, th in sorted(test):
                if x - tw / 2 < 0.38 or x + tw / 2 > 99.62 or y - th / 2 < 0.38 or y + th / 2 > 71.62:
                    continue
                b = box(x - tw / 2, y - th / 2, x + tw / 2, y + th / 2)
                if any(b.intersects(g) for g in reserved):
                    continue
                reserved.append(b)
                return x, y, a, h
        return None, None, 0, 0.82

    absent = []
    for r in sorted(C, key=lambda r: ("JSKQUDFCYR".find(r[0]), r)):
        it = C[r]
        at = attrs(r)
        dev, s, f = lib[it["id"]]
        cid = uid("pcb." + r)
        pcb.add(
            "COMPONENT",
            dict(
                partitionId="",
                groupId=0,
                layerId=1,
                x=mm(it["x"]),
                y=mm(-it["y"]),
                angle=it["angle"],
                footprintPrimitives=True,
                attrs={
                    "Unique ID": at["Unique ID"],
                    "Reuse Block": "",
                    "Group ID": "",
                    "Channel ID": "",
                },
                locked=False,
                zIndex=len(pcb.q),
            ),
            cid,
        )
        for eid, pad in get(f, "PAD"):
            number = pad["num"]
            pcb.add(
                "PAD_NET",
                dict(
                    partitionId="",
                    padNet=it["pins"].get(number, ""),
                    padLen=None,
                    propagationDelay=None,
                    attrsMap={},
                ),
                jsonkey(["PAD_NET", cid, number, eid]),
            )
        x, y, a, h = mark(r)
        if x == None:
            absent.append(r)
        for k in ["Device", "Footprint", "Designator"]:
            visible = k == "Designator" and x != None
            pcb.add(
                "ATTR",
                dict(
                    partitionId="",
                    groupId=0,
                    parentId=cid,
                    key=k,
                    value=at[k],
                    keyVisible=False,
                    valueVisible=visible,
                    locked=False,
                    zIndex=None,
                    **textprops(x if visible else None, y if visible else None, a if visible else 0, h),
                ),
                cid + "-" + k,
            )
    print("no top designator", absent)
    for n, l, x, y, u, v, w in json.loads(
        next(
            q for q in [ROOT / "rebuild/tracks.json", ROOT / "src/tracks.json"] if q.exists()
        ).read_text()
    ):
        if l == -1:
            prim(
                "VIA",
                netName=n,
                ruleName="",
                centerX=mm(x),
                centerY=mm(-y),
                holeDiameter=mm(0.30),
                viaDiameter=mm(w),
                viaType="NORMAL",
                topSolderExpansion=None,
                bottomSolderExpansion=None,
                unusedInnerLayers=[],
            )
        else:
            prim(
                "LINE",
                netName=n,
                layerId=l + 1,
                startX=mm(x),
                startY=mm(-y),
                endX=mm(u),
                endY=mm(-v),
                width=mm(w),
            )
    pcb.export(docfolder / "pcb" / "Opto3D_B.epcb2", C)


if __name__ == "__main__":
    if docfolder.exists():
        raise SystemExit("Use a clean rebuild subfolder")
    project()
    schematic()
    layout_board()
    (docfolder.parent / "design.json").write_text(json.dumps(C, ensure_ascii=False, indent=2), "utf8")
