"""Author the folder-format 嘉立创EDA project using native library records."""

from placement import *
from copy import deepcopy
import datetime, hashlib, os, sys, csv


def uid(s):
    return hashlib.sha256(("OP3D.BP.C." + s).encode()).hexdigest()[:16]


def j(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def dump(path, recs):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text("".join(j(a) + "||" + j(b) + "|\n" for a, b in recs), encoding="utf8", newline="\n")


docfolder = ROOT / "rebuild" / NAME
BOARD = uid("board")
SCH = uid("system")
PCB = uid("pcb")
sheets = ["01 Battery", "02 Safety", "03 Lasers", "04 Blue Pill", "05 X42S IO"]
frames = [
    (
        "DC5521   /   3S battery and motor",
        [
            ("01   3S protected pack   /   centre positive", "J1 F1 Q1 D1 R1"),
            ("02   Supply clamp and reservoir   /   V12", "D2 C1"),
            ("03   5 V accessory regulator   /   1 A total", "C3 U1 C4"),
            ("04   Motor contact   /   normally open", "F2 K2 D4 C2"),
            ("05   Switched motor supply monitor   /   PA4", "R20 R21 C11"),
        ],
        "Use a protected 3S pack, 12.6 V maximum. Stop above the driver minimum under load. ADC_VM = VM x 22 / 122. No charging through J1.",
    ),
    (
        "Hardwired shutdown and reset",
        [
            ("01   J3: 1-2 stop NC   /   3-4 guard closed   /   5-6 ARM momentary NO", "F3 J3 K1"),
            ("02   USB logic present   /   low-side coil return and clamp diodes", "Q3 R4 D6 D3"),
            ("03   Laser supply: fuse before K1, red light after K1", "F4 R9 D7"),
            ("04   Switched rail feedback   /   active low", "R6 U2 R8"),
        ],
        "K1 latches via 4-8. K1.13-9 cuts L_SAFE. K2 cuts motor VM. Both coils share K_ON and K_RET. Single channel, not a certified safety relay.",
    ),
    (
        "Laser selection   /   hardware interlock",
        [
            ("01   Shared current limit   /   PB12 and PB13", "R10 R11"),
            ("02   Antiparallel inputs: LA high and LB low selects A", "U3 R14"),
            ("03   Antiparallel inputs: LB high and LA low selects B", "U4 R15"),
            ("04   A   /   high-side switch, bleeder and 5 V output", "Q5 R16 J4"),
            ("05   B   /   high-side switch, bleeder and 5 V output", "Q6 R17 J5"),
        ],
        "00 / 11 = both off. Insert an all-off interval between A and B. Measure optical decay and switching time. Use 5 V modules with integrated drivers.",
    ),
    (
        "Blue Pill   /   native USB and X42S TTL",
        [
            ("01   1x20 sockets   /   USB on LEFT", "H1 H2"),
            ("02   3.3 V quad buffer   /   5 V tolerant inputs", "U5 C12"),
            ("03   8P XH direct harness   /   3-6 unused for TTL", "J2"),
            ("04   USART2 TX to X42S RX   /   pin 7", "R42"),
            ("05   X42S TX to USART2 RX   /   pin 8", "R43 R45 R44"),
        ],
        "Blue Pill powered only by its own USB. H2.18 is unconnected. VBAT is tied to V33. No external backup cell. PC and 3S supply share ground.",
    ),
    (
        "Home sensor and camera timing",
        [
            ("01   Protected 5 V to the two sensor ports", "F5 C21"),
            ("02   Hall sensor   /   PA0 via U5", "J8 R29 R30"),
            ("03   Camera I/O   /   5 V trigger and optional exposure return", "J9"),
            ("04   PA8   /   open-drain trigger", "R31 R32 Q7"),
            ("05   Exposure feedback   /   PA1 via U5", "R33 R34"),
        ],
        "Camera video goes directly to the PC. Verify 5 V compatibility and I/O harness pinout. No 12 V inputs on J8 or J9.",
    ),
]


def project():
    profile = dict(
        boards={BOARD: dict(uuid=BOARD, title="Opto3D", zIndex=1)},
        schematics={SCH: dict(uuid=SCH, name="Control", board=BOARD)},
        sheets={},
        pcbs={PCB: dict(uuid=PCB, title="Opto3D_C", board=BOARD, parent_uuid="")},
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
        content="Opto3D | Blue Pill F103C8 / CB | V3.5 | 12 V | X42S TTL | Rev C",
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
    # Align the off-grid 2-shell pin on the local J1 symbol to the 5-unit grid.
    # The original footprint, dimensions and terminal numbers stay unchanged.
    for h, b in lib["C2847175"][1]:
        if h["type"] == "PIN" and h["id"] == "e15":
            b["y"] = 15
        if h["type"] == "ATTR" and b.get("parentId") == "e15" and b.get("y") != None:
            b["y"] += 1
        if h["type"] == "POLY" and b["points"][0]["y"] == 14:
            for pt in b["points"]:
                pt["y"] += 1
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
        text(1630, 1042, f"REV C     /     {pg:02d}     OF     05", 13, "#008378", "RIGHT_MIDDLE", True)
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
            "J1": "BAT",
            "F1": "BAT",
            "R20": "ADC_VM",
            "R21": "ADC_VM",
            "R6": "ARM_LED",
            "U2": "ARM_LED",
            "R9": "IND",
            "D7": "IND",
            "R10": "L_AX",
            "R11": "L_AX",
            "R31": "TG",
            "R32": "TG",
            "R43": "RX_IN",
            "R45": "RX_IN",
        }
        banks = set()

        def component(r, unit, x, y):
            it = C[r]
            d, s, f = lib[it["id"]]
            pid, part = get(s, "PART")[unit]
            rotation = 180 if r in ("D7",) else 270 if r in banks else 0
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
            if r == "U2":
                y -= 10
                sch.q[-1][1]["y"] = y
            hi = max(part.get("BBOX", [0, 0, 0, 0])[-1], max(b["y"] for _, _, b in pins))
            up = any(b["rotation"] == 270 for _, _, b in pins)
            namex = x - 59 if up else x
            hy = y + hi + (29 if up else 23)
            if r == "D7":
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
                length = 20 if r not in ["U4", "U5"] else 15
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
            if pg == 4 and row == 0:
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
                        ("01    PC", "USB FS on PA11 / PA12, via the module connector"),
                        ("02    X42S", "USART2 on PA2 / PA3. TTL only."),
                        ("03    HOME", "PA0 = Hall input, PB1 = active-low arm sense"),
                        ("04    LASERS", "PB12 = A, PB13 = B. Disable both before switching."),
                        ("05    CAMERA", "PA8 = trigger, PA1 = exposure return"),
                        ("06    SWD", "Use the 4-pin header on the module. No power injection."),
                        ("07    SUPPLY", "H2.18 = NC. V33 from module. ADC_VM on PA4."),
                    ]
                ):
                    text(57, 465 - k * 50, fn, 10, "#116A56", bold=True)
                    text(180, 465 - k * 50, details, 10)
                continue
            left = 596 if pg == 4 else 20
            top = 1000 - (row - 1) * 238 if pg == 4 else 1000 - row * 190
            high = 230 if pg == 4 else 184
            if pg == 2:
                high = 230
                top = 1000 - row * 238

            frame(left, top, 1640 - left, high)
            text(left + 15, top - 18, caption, 11, "#106561", bold=True)
            hint = (
                [
                    "J1.4 = centre positive. Tabs 2 and spring 3 return to the sleeve. F1 is a PTC, fit a separate fuse at the battery.",
                    "D2 clamps V12. C1 is polarized. Verify 12.6 V maximum and polarity before connecting the load.",
                    "U1 supplies J8/J9 and the laser path only. It does not power the plug-in controller.",
                    "K2.4 and K2.3 close only when both safety contacts and the coil return allow it. Keep the 8P harness within its ratings.",
                    "Read VM at PA4 while armed. VM = ADC voltage x 122 / 22. Battery protection remains external.",
                ],
                [
                    "J3.1-2 = E-stop NC     J3.3-4 = door NC     J3.5-6 = momentary arm. Disconnecting either NC contact opens the chain.",
                    "No MCU supply: Q3 opens both coil returns. This detects rail loss only. A firmware watchdog is still required.",
                    "D7 indicates power on the switched laser rail. No LED can prove absence of laser emission.",
                    "U2 pulls RUN_N low when L_SAFE is present. The 3V3, 5V and battery returns share a common ground.",
                ],
                [
                    "R10 limits differential GPIO current. R11 shunts leakage. Use push-pull GPIOs. Start at LA = LB = 0.",
                    "U3 collector sinks the gate of Q5. The two input LEDs are in opposite directions across L_AX and LB.",
                    "U4 collector sinks the gate of Q6. U3 and U4 cannot conduct simultaneously at a steady input voltage.",
                    "Use a complete regulated 5 V laser module. J4.1 = switched positive, J4.2 = ground.",
                    "Measure off-time on both optical channels before enabling the next source.",
                ],
                [
                    "",
                    "1 and 2 are enabled by RUN_N low. 3 and 4 are sensor receivers. VCC comes from the Blue Pill.",
                    "J2.1 = VM, 2 = GND, 3-6 = open, 7 = motor RX, 8 = motor TX. Confirm the cable with a continuity tester.",
                    "To send: PA2 -> U5.2/3 -> R42 -> J2.7. Do not route a second TX/RX swap into the cable.",
                    "To receive: J2.8 -> R43 -> U5.5/6 -> PA3. The UART input is pulled high when communication is disabled.",
                ],
                [
                    "5 V accessories only. Check total current across all branches and the module supply before arming.",
                    "PA0 receives the buffered Hall event. Use a 5 V compatible open-collector sensor.",
                    "J9.1 = 5 V, 2 = open drain, 3 = GND, 4 = optional exposure return. Check the camera I/O manual.",
                    "PA8 high turns on Q7. For an optocoupler trigger, use a compatible 5 V loop across J9.1 and J9.2.",
                    "Use 0-5 V or a 5 V compatible open-collector output. Leave J9.4 open if no feedback is available.",
                ],
            )[pg - 1][row]
            text(left + 16, top - high + 14, hint, 9, "#45616B")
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
    pcb = Doc("PCB", PCB, dict(title="Opto3D_C", parent="", source="", board=BOARD, zIndex=None))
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
        (76, 1.0, "X42S    TTL    8P", 0.86, 0),
        (18, 7.93, "+", 1.45, 0),
        (29.6, 1.95, "3S   12.6V MAX", 0.94, 0),
        (4.45, 30.55, "SAFE", 0.94, 0),
        (18.4, 71, "A  5V", 0.8, 0),
        (27.7, 71, "B  5V", 0.8, 0),
        (95, 18.3, "HOME", 0.9, 0),
        (95, 45.9, "CAM", 0.95, 0),
        (57, 60.3, "OPTO3D   /   V3.5", 1.95, 0),
        (57, 64.3, "BLUE PILL    REV C", 1.22, 0),
        (57, 68.2, "DC5521    CENTER  +    /    3S Li-ion", 0.97, 0),
        (15.5, 40.3, "<   PC  USB", 1.3, 0),
        (91, 40.3, "SWD  >", 1.18, 0),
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
    for j in ["J2", "J3", "J4", "J5", "J8", "J9"]:
        p = byid[j + ".1"]
        x = p["x"]
        y = p["y"]
        if j == "J2":
            x = 65.6
            y = 9.2
        if j == "J3":
            x = 8.65
        if j in ["J4", "J5"]:
            y -= 3.08
        if j in ["J8", "J9"]:
            x = 99.25
        ink(x, y, "1", 0.8)
        reserved.append(box(x - 0.5, y - 0.65, x + 0.5, y + 0.65))
    for x, y, t, h in [
        (50, 38, "BLUE PILL   /   USE MODULE USB ONLY", 1.08),
        (50, 42, "3S LITHIUM  /   DC5521  INSIDE +", 1.04),
        (60, 54.9, "J2     1 VM    2 GND    3-6 NC    7 RX    8 TX", 1.0),
        (60, 58.6, "J3     1-2  STOP NC      3-4  DOOR NC      5-6  ARM NO", 0.98),
        (60, 62.3, "J4 / J5    1:+5V  2:GND         J8    1:5V  2:GND  3:HALL", 0.95),
        (60, 66, "J9     1:5V   2:TRIG-   3:GND   4:EXPO", 1.0),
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
    pcb.export(docfolder / "pcb" / "Opto3D_C.epcb2", C)


if __name__ == "__main__":
    if docfolder.exists():
        raise SystemExit("Use a clean rebuild subfolder")
    project()
    schematic()
    layout_board()
    (docfolder.parent / "design.json").write_text(json.dumps(C, ensure_ascii=False, indent=2), "utf8")
