"""External-view drilling drawings, validated against exported SolidWorks sheet meshes."""

import csv
import json
from pathlib import Path
import numpy as np
from layout import R, items, side_holes, lock_holes, rear_holes, door_holes, key_holes, roof_holes
from verify_sightlines_and_mass import load_stl_triangles, transform_tris

OUT = R / "10_关键尺寸参数表" / "外罩开孔"
# Outside view. U points right; V up. The top is viewed with +Y at the top.
SHEETS = [
    ("G01_Side", "左侧", 378, 479.5, 1, 2, -1, 125, 115, side_holes, []),
    ("G01_Right", "右侧", 378, 479.5, 1, 2, 1, 253, 115, side_holes, lock_holes),
    ("G02_Rear", "后板", 339, 479.5, 0, 2, 1, 169.5, 115, rear_holes, []),
    ("G03_Door", "前门", 339, 479.5, 0, 2, -1, 169.5, 115, door_holes, key_holes),
    ("G04_Roof", "顶板", 339, 379, 0, 1, 1, 169.5, 253.5, roof_holes, []),
]


def drawing(name, width, height, pts):
    # R12 ASCII entities. Coordinates are millimeters; the R12 importer must use 1:1.
    out = [
        "0",
        "SECTION",
        "2",
        "HEADER",
        "9",
        "$ACADVER",
        "1",
        "AC1009",
        "9",
        "$EXTMIN",
        "10",
        "0",
        "20",
        "0",
        "9",
        "$EXTMAX",
        "10",
        str(width),
        "20",
        str(height),
        "0",
        "ENDSEC",
        "0",
        "SECTION",
        "2",
        "TABLES",
        "0",
        "TABLE",
        "2",
        "LAYER",
        "70",
        "3",
    ]
    for layer, color in [("0", 7), ("EDGE_MM", 3), ("D3_6", 5)]:
        out += ["0", "LAYER", "2", layer, "70", "0", "62", str(color), "6", "CONTINUOUS"]
    out += ["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    corner = [(0, 0), (width, 0), (width, height), (0, height), (0, 0)]
    for (x, y), (u, v) in zip(corner, corner[1:]):
        out += ["0", "LINE", "8", "EDGE_MM", "10", str(x), "20", str(y), "11", str(u), "21", str(v)]
    for u, v in pts:
        out += ["0", "CIRCLE", "8", "D3_6", "10", str(u), "20", str(v), "40", "1.8"]
    out += ["0", "ENDSEC", "0", "EOF"]
    (OUT / (name + ".dxf")).write_text("\n".join(out) + "\n", encoding="ascii")


def make():
    OUT.mkdir(exist_ok=True)
    checks = []
    with (OUT / "V35_外视开孔坐标.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "编号",
                "板件",
                "宽mm",
                "高mm",
                "从外面看左下原点U向右mm",
                "V向上mm",
                "孔径mm",
                "用途",
                "定位提示",
            ]
        )
        for name, label, width, height, i, j, sign, du, dv, main, optional in SHEETS:
            obj = next(a for a in items if a["k"] == name)
            tri = load_stl_triangles(R / "stl_all" / ("FX35_" + name + ".STL"))
            p = transform_tris(tri, obj["pos"], obj["rx"], obj["ry"], obj["rz"]).reshape(-1, 3)
            p = np.unique(np.c_[sign * p[:, i] + du, p[:, j] + dv], axis=0)
            assert np.allclose(p.min(0), 0, atol=0.002)
            assert np.allclose(p.max(0), (width, height), atol=0.002)
            pts = []
            for a, b in main + optional:
                u, v = round(sign * a + du, 4), round(b + dv, 4)
                assert 3 <= u <= width - 3 and 3 <= v <= height - 3
                # Every point on the 3.6 mm ring is within export rounding.
                rim = np.abs(np.linalg.norm(p - [u, v], axis=1) - 1.8) < 0.001
                assert rim.sum() >= 8, (name, u, v)
                assert np.all(np.ptp(p[rim], axis=0) > 3.35)
                status = (
                    "联锁待核，默认DXF未开"
                    if (a, b) in optional
                    else "前门手拧" if name == "G03_Door" else "连接块"
                )
                w.writerow(
                    [
                        name,
                        label,
                        width,
                        height,
                        u,
                        v,
                        3.6,
                        status,
                        "顶板上边朝前门" if j == 1 else "立板上边朝顶盖",
                    ]
                )
                if (a, b) not in optional:
                    pts.append((u, v))
            drawing(name + "_mm", width, height, pts)
            checks.append(
                dict(
                    part=name,
                    outer_view_mm=[width, height],
                    dxf_holes=len(pts),
                    hold_for_hardware=len(optional),
                )
            )
    (R / "evidence" / "sheet_holes.json").write_text(json.dumps(checks, indent=2) + "\n", "utf8")
    print(checks)


if __name__ == "__main__":
    make()
