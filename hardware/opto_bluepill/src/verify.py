"""Validate native schematic/PCB exports and the physical drill set."""

import csv, hashlib, io, zipfile, re, sys
from placement import *
from collections import Counter

OUT = ROOT / "out"
REPORT = ROOT / "reports"


def data(p):
    return json.loads(p.read_text("utf-8-sig"))


def csvfile(name, fields, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(fields)
        w.writerows(rows)


def decode_drl(z, fn):
    rows = []
    diam = {}
    tool = None
    for s in z.read(fn).decode().splitlines():
        if re.match(r"^T\d+C", s):
            n, t = s.split("C")
            diam[n] = float(t)
        elif re.match(r"^T\d+$", s):
            tool = s
        elif s.startswith("X"):
            pts = [(float(x), -float(y)) for x, y in re.findall(r"X(-?[0-9.]+)Y(-?[0-9.]+)", s)]
            rows.append(
                (sum(x for x, y in pts) / len(pts), sum(y for x, y in pts) / len(pts), diam[tool])
            )
    return rows


def boards():
    project = ROOT / NAME
    native = next(project.glob("pcb/*.epcb2"))
    q = next(q for (k, _), q in decode(native).items() if k == "PCB")
    assert len(get(q, "POURED")) == 2
    assert len(get(q, "COMPONENT")) == len(C)
    assert len(get(q, "PAD_NET")) == len(pads)
    attrs = defaultdict(dict)
    for _, b in get(q, "ATTR"):
        attrs[b["parentId"]][b["key"]] = b.get("value")
    verified = []
    for i, b in get(q, "COMPONENT"):
        ref = attrs[i]["Designator"]
        item = C[ref]
        assert (
            abs(b["x"] * 0.0254 - item["x"]) < 0.002
            and abs(b["y"] * 0.0254 + item["y"]) < 0.002
            and (b["angle"] - item["angle"]) % 360 == 0
        ), ref
        assert b["layerId"] == 1
        verified.append(ref)
    assert set(verified) == set(C)
    for k, b in get(q, "PAD_NET"):
        _, comp, n, _ = json.loads(k)
        r = attrs[comp]["Designator"]
        assert (b["padNet"] or "") == C[r]["pins"].get(n, ""), (r, n)
    sch, pcb = [data(REPORT / name)["components"] for name in ["schematic.enet", "pcb.enet"]]
    assert set(sch) == set(pcb) and len(sch) == len(C)
    for uid in sch:
        for netlist in (sch, pcb):
            v = netlist[uid]
            r = v["props"]["Designator"]
            assert v["props"]["Supplier Part"] == C[r]["id"] and r == sch[uid]["props"]["Designator"]
            assert set(v["pinInfoMap"]) == set(C[r]["all"])
            assert {i: n["net"] for i, n in v["pinInfoMap"].items() if n.get("net")} == C[r]["pins"], r
    board = data(REPORT / "native_check.json")
    assert board["pp"] and board["sp"] and not board["drc"] and not board["erc"]
    with zipfile.ZipFile(OUT / (NAME + ".epro2")) as z:
        assert z.testzip() is None
        line = z.read(next(n for n in z.namelist() if n.endswith(".epru")))
        heads = [
            json.loads(v.split(b"||", 1)[1].rstrip(b"|"))["docType"]
            for v in line.split(b"\n")
            if v.startswith(b'{"type":"DOCHEAD"')
        ]
        assert heads.count("PCB") == 1 and heads.count("SCH_PAGE") == 5
    with zipfile.ZipFile(OUT / "Gerber_RevB_CHECK_FIRST.zip") as z:
        assert z.testzip() is None
        assert all(
            any(k.endswith("." + e) for k in z.namelist())
            for e in ["GTL", "GBL", "GTO", "GBO", "GTP", "GTS", "GBS", "GKO"]
        )
        np = decode_drl(z, "Drill_NPTH_Through.DRL")
        holes = [(x, y) for x, y, d in np if abs(d - 3.5) < 0.001]
        assert set(holes) == set(HOLES)
        pth = decode_drl(z, "Drill_PTH_Through.DRL")
        vias = decode_drl(z, "Drill_PTH_Through_Via.DRL")
        assert len(vias) == len(get(q, "VIA"))
        probe = json.loads(z.read("FlyingProbeTesting.json"))
        assert probe["lengthUnit"] == "mil"
        assert {x[1] for x in probe["components"]["rows"]} == set(C)
        seen = set()
        for row in probe["pins"]["rows"]:
            ref, number = row[1].split("_", 1)
            pin = byid[ref + "." + number]
            if pin["net"]:
                assert row[6] == pin["net"], (row[1], pin, row[6])
            assert (
                abs(row[2] * 0.0254 - pin["x"]) < 0.01 and abs(-row[3] * 0.0254 - pin["y"]) < 0.01
            ), row
            seen.add((ref, number))
        assert len(seen) == len(pads)
        for x, y, d in vias:
            assert any(
                abs(b["centerX"] * 0.0254 - x) < 0.003
                and abs(-b["centerY"] * 0.0254 - y) < 0.003
                and abs(b["holeDiameter"] * 0.0254 - d) < 0.003
                for _, b in get(q, "VIA")
            )
        for pin in pads:
            if not pin["th"]:
                continue
            assert any(abs(x - pin["x"]) < 0.01 and abs(y - pin["y"]) < 0.01 for x, y, d in pth), pin
        motor = sorted(x for x, y, d in pth if abs(y - 5.1) < 0.01 and 67 < x < 86)
        assert len(motor) == 8 and all(abs(b - a - 2.5) < 0.001 for a, b in zip(motor, motor[1:]))
        assert all(any(abs(x - u) < 0.01 and abs(y - v) < 0.01 for x, y, d in np) for u, v, r in npth)
        rows_by_y = {}
        for h, y in [("H1", 32.68), ("H2", 47.92)]:
            xs = sorted(
                x for x, v, d in pth if abs(v - y) < 0.005 and 33 < x < 82 and abs(d - 1.20) < 0.002
            )
            assert len(xs) == 20 and abs(xs[0] - 33.47) < 0.002 and abs(xs[-1] - 81.73) < 0.002
            assert max(abs(v - u - 2.54) for u, v in zip(xs, xs[1:])) < 0.001
            assert all(abs(byid[h + "." + str(i)]["x"] - x) < 0.002 for i, x in enumerate(xs, 1))
            rows_by_y[h] = dict(y_mm=y, x_mm=xs)
        assert abs(rows_by_y["H2"]["y_mm"] - rows_by_y["H1"]["y_mm"] - 15.24) < 0.001
        outline = z.read("Gerber_BoardOutlineLayer.GKO").decode()
        assert "X10000000Y" in outline and "Y-7200000" in outline
    rows = list(csv.DictReader((OUT / "PickAndPlace.csv").read_text("utf-8-sig").splitlines()))
    assert {r["Designator"] for r in rows} == set(C)
    for r in rows:
        c = C[r["Designator"]]
        assert (
            abs(float(r["Ref X"].replace("mm", "")) - c["x"]) < 0.01
            and abs(float(r["Ref Y"].replace("mm", "")) + c["y"]) < 0.01
        )
    assert C["J2"]["pins"] == dict(zip("12345678", "VM GND COM X_EN X_STEP X_DIR X_RX X_TX".split()))
    assert C["K1"]["pins"] == dict(
        zip(["1", "16", "4", "8", "13", "9"], "K_ON GND LOOP_OK K_ON L_FUSE L_SAFE".split())
    )
    assert C["SW1"]["pins"] == dict(zip("1234", "TTL_OUT TTL_IN X_TX X_RX".split()))
    # independent of the generator's pin-name lookup
    assert C["H1"]["pins"] == dict(
        zip(
            "1 2 3 7 13 14 15 16 20".split(),
            "GND GND V33 ARM_SENSE UART_RX UART_TX EXPOSE HALL VBAT".split(),
        )
    )
    assert C["H2"]["pins"] == dict(
        zip(
            "1 2 5 6 7 14 15 16 17 18 19 20".split(),
            "LA LB CAM_TRIG PC_TX PC_RX PUL DIR ENA STATUS BP_5V GND V33".split(),
        )
    )
    assert C["U4"]["pins"] == dict(zip("1235678", "USB_P USB_N GND VBUS HOST_TX HOST_RX CH_V3".split()))
    assert C["U2"]["pins"] == dict(
        zip("12345678", "HOST_TX GND V33 PC_RX PC_TX V33 VBUS HOST_RX".split())
    )
    assert C["D9"]["pins"] == {"1": "BP_SRC", "2": "BP_FUSED"}
    assert C["R18"]["pins"] == {"1": "BP_SRC", "2": "BP_5V"}
    assert {r for r, v in C.items() if "VBUS" in v["pins"].values()} == {
        "J7",
        "U4",
        "U5",
        "U2",
        "C20",
        "C16",
        "C14",
        "R21",
    }
    assert C["H1"]["id"] == C["H2"]["id"] == "C50984"
    assert not any(x["id"] == "C13643" for x in C.values())
    assert {r for r, g in rect.items() if g.intersects(box(30.6, 28.8, 84.6, 51.8))} == {"H1", "H2"}
    truth = []
    for armed in (0, 1):
        for la in (0, 1):
            for lb in (0, 1):
                y = la + 2 * lb
                outputs = [bool(armed and y == i) for i in (1, 2)]
                assert not all(outputs)
                truth.append(dict(armed=armed, LA=la, LB=lb, outputs=outputs))
    report = dict(
        version="Opto3D Rev B / V3.5",
        scope="Digital checks only. No production order, firmware, or physical tests.",
        package="嘉立创EDA专业版 4.1.128",
        sheet_count=5,
        parts=len(C),
        types=len(set(it["id"] for it in C.values())),
        nets=len(set(p["net"] for p in pads if p["net"])),
        pads=len(pads),
        flying_probe_distinct_pads=len(seen),
        nc=sum(1 for p in pads if not p["net"]),
        pcb_lines=len(get(q, "LINE")),
        vias=len(vias),
        NPTH=np,
        headers=rows_by_y,
        board_mm=[100, 72],
        motor_x_mm=motor,
        motor_pitch_mm=2.5,
        pcb_erc=board,
        model_logic=truth,
    )
    (REPORT / "acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf8"
    )
    print(
        {k: v for k, v in report.items() if k not in ("NPTH", "model_logic", "motor_x_mm", "headers")}
    )


def bom():
    groups = {}
    for r, t in C.items():
        groups.setdefault(t["id"], []).append(r)
    rows = []
    for cid, refs in groups.items():
        q, s, f = lib[cid]
        v = meta(q)["attributes"]
        rows.append(
            [
                ",".join(refs),
                len(refs),
                cid,
                v.get("Manufacturer Part") or meta(q)["title"],
                " / ".join(dict.fromkeys(C[ref]["label"] for ref in refs)),
                v.get("Manufacturer"),
                meta(f)["title"],
                v.get("Datasheet", ""),
            ]
        )
    assert sum(i[1] for i in rows) == len(C)
    csvfile(
        "BOM_RevB.csv",
        ["位号", "数量", "立创编号", "生产型号", "用途或标称值", "厂商", "封装", "资料"],
        rows,
    )
    csvfile(
        "BluePill_40pins.csv",
        ["排母", "从USB端数", "模块引脚", "底板网络", "X mm", "Y 向下 mm"],
        [
            [
                row,
                i,
                k,
                C[row]["pins"].get(str(i), "NC"),
                round(byid[row + "." + str(i)]["x"], 3),
                round(byid[row + "." + str(i)]["y"], 3),
            ]
            for row, names in [("H1", TOP_ROW), ("H2", BOT_ROW)]
            for i, k in enumerate(names, 1)
        ],
    )
    csvfile(
        "Pinout.csv",
        ["位号", "引脚", "网络", "器件型号", "PCB X 从左起 mm", "PCB Y 从上起 mm"],
        [
            [
                p["ref"],
                p["num"],
                p["net"] or "NC",
                C[p["ref"]]["label"],
                round(p["x"], 4),
                round(p["y"], 4),
            ]
            for p in sorted(pads, key=lambda z: (z["ref"], str(z["num"]).zfill(3)))
        ],
    )


if __name__ == "__main__":
    boards()
    bom()
