"""Two opt-in pitch indexing methods. Never rebuild the eight frozen optical parts."""

from __future__ import annotations
from pathlib import Path
from contextlib import contextmanager
from dataclasses import asdict
import json, math, os
import numpy as np

from layout import R, items, spec, layout, rotmat, facehole, box, cy, drill, cfg

OUT = Path(os.environ.get("P03_OUTPUT", str(R / "18_P03定角"))).resolve()
NATIVE = OUT / "SolidWorks"
STEP = OUT / "STEP"
STL = OUT / "STL"
AUDIT = OUT / "验证"
PICS = OUT / "预览"
PLATES = OUT / "3MF"
ARM = 22.0
EAR = 33.3
LID = 1.6
RIB = 4.0
KEY_D = 3.6
KEY_YZ = (ARM * math.cos(math.radians(62)), ARM * math.sin(math.radians(62)))
HOLE = 4.4
FORK = {"camera": "P03F_Cam_R", "A": "P03F_LaserA_L", "B": "P03F_LaserB_R"}
CAP = {
    (station, side): "P03K_"
    + ("Cam" if station == "camera" else "Laser")
    + ("_N" if side < 0 else "_P")
    for station in layout
    for side in [-1, 1]
}


def hole(station):
    t = math.radians(layout[station][2])
    return ARM * math.sin(t), ARM * math.cos(t)


def fork(station):
    side = layout[station][-1]
    ops = spec["P03_Fork2020_" + ("L" if side < 0 else "R")]["ops"]
    assert [op[0] for op in ops].count("arc") == 1
    fixed = [facehole("YZ", 42, HOLE, [hole(station)]) if op[0] == "arc" else op for op in ops]
    # One or two small witness notches on the upper edge. Neither is a bolt hole.
    for a in ([-5.0] if station == "camera" else [-7.5, -2.5]):
        fixed.append(("mark", a))
    return fixed


def cap(station, s):
    # The flat exterior prints down. Plate XY maps to -s * fork Y, fork Z.
    # +Z on the print points inward along -s * fork X.
    flip = lambda pts: [(-s * y, z) for y, z in pts]
    yz = [(1, 15)]
    for u in ([8.0] if station == "camera" else [5.0, 11.0]):
        yz.extend([(u - 1.35, 16 - u + 1.35), (u + 1.2, 16 - u + 1.2), (u + 1.35, 16 - u - 1.35)])
    yz.extend([(15, 1), (29.4, 1), (29.4, 26.4), (1, 26.4)])
    # Two flat legs contact the existing top and leading edges. The corner
    # is interrupted so that a radius on the outside corner cannot hold it off.
    return [
        ("poly", "XY", 0.0, flip(yz), LID),
        box(24.8, 2.4, RIB, LID, -s * 13.4, 25.2),
        box(2.4, 21.8, RIB, LID, -s * 28.2, 11.9),
        cy(KEY_D, 3.0, LID, -s * KEY_YZ[0], KEY_YZ[1]),
        drill(HOLE, flip([hole(station)]), LID + RIB + 1.0),
    ]


def models():
    result = {FORK[n]: fork(n) for n in layout}
    for n in ("camera", "A"):
        for side in (-1, 1):
            result[CAP[n, side]] = cap(n, side)
    return result


def stem(key):
    return "FX35_" + key


def newpath(path):
    if path.exists():
        raise FileExistsError(f"Will not overwrite {path}. Provide a new P03_OUTPUT directory.")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def record(path, obj):
    with newpath(path).open("x", encoding="utf8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def pose(n, side=0):
    v, az, pitch, mount = layout[n]
    return dict(
        k=CAP[n, side] if side else FORK[n],
        pos=(np.array(v) + rotmat(az, 2)[:, 0] * side * (EAR + LID)).tolist(),
        g="optic",
        rx=90.0 if side else 0.0,
        ry=0.0,
        rz=az - side * 90.0,
    )


def variant(inst, mode, headset=None):
    """Substitute only fork instances or move only the six non-pivot bolt sets."""
    assert mode in ("direct", "reuse")
    result = []
    for row in inst:
        q = row.copy()
        for station, (v, az, pitch, mount) in layout.items():
            if q["rz"] != az:
                continue
            if q["k"].startswith("P03_Fork2020_"):
                assert np.allclose(q["pos"], v, atol=1e-9)
                if mode == "direct":
                    q["k"] = FORK[station]
                elif headset is None or station in headset:
                    result.extend(pose(station, s) for s in (-1, 1))
            elif mode == "reuse" and q["k"] in ("S05_Pivot", "S08_Washer"):
                delta = rotmat(az, 2).T @ (np.asarray(q["pos"]) - v)
                if np.linalg.norm(delta[1:] - hole(station)) < 1.0e-6:
                    q["pos"] = (
                        np.asarray(q["pos"]) + np.sign(delta[0]) * LID * rotmat(az, 2)[:, 0]
                    ).tolist()
        result.append(q)
    return result


def idle(sw):
    from generate import sw_get

    if sw_get(sw.app, "GetDocumentCount") or sw.get_info().active_doc_title:
        raise RuntimeError("A document is open. Stop without changing any existing document.")


@contextmanager
def session():
    from generate import (
        SolidWorksSession,
        SW_EXPORT_STL_UNITS,
        SW_STL_QUALITY,
        SW_STL_BINARY_FORMAT,
        SW_STL_SHOW_INFO_ON_SAVE,
        SW_STL_DONT_TRANSLATE_POSITIVE,
    )

    with SolidWorksSession() as sw:
        idle(sw)
        app = sw.app
        if app.CommandInProgress:
            raise RuntimeError("Another CAD task is active")
        iv = {
            x: app.GetUserPreferenceIntegerValue(x) for x in (SW_EXPORT_STL_UNITS, SW_STL_QUALITY)
        }
        bv = {
            x: app.GetUserPreferenceToggle(x)
            for x in (
                SW_STL_BINARY_FORMAT,
                SW_STL_SHOW_INFO_ON_SAVE,
                SW_STL_DONT_TRANSLATE_POSITIVE,
            )
        }
        dv = {x: app.GetUserPreferenceDoubleValue(x) for x in (2, 3)}
        try:
            app.CommandInProgress = True
            sw.precision_stl = True
            app.SetUserPreferenceToggle(SW_STL_DONT_TRANSLATE_POSITIVE, True)
            print("SW", sw.get_info().revision_number, "no documents")
            yield sw
        finally:
            try:
                for x, val in dv.items():
                    app.SetUserPreferenceDoubleValue(x, val)
                for x, val in iv.items():
                    app.SetUserPreferenceIntegerValue(x, val)
                for x, val in bv.items():
                    app.SetUserPreferenceToggle(x, val)
            finally:
                app.CommandInProgress = False
        idle(sw)


def create(sw, key, operations, path, color):
    from generate import build_op, PB, paint, sw_get

    idle(sw)
    newpath(path)
    doc = sw.new_part()
    try:
        builder = PB(sw, doc)
        for op in operations:
            if op[0] == "mark":
                u = op[1]
                points = [(u - 2.1, 24.7), (u, 22.6), (u + 2.1, 24.7)]
                builder._begin_sketch_on_plane("YZ", 42.0)
                uv = [builder._world_pair_to_sketch_uv("YZ", *p) for p in points]
                for a, b in zip(uv, uv[1:] + uv[:1]):
                    builder._sm.CreateLine(*a, 0.0, *b, 0.0)
                builder._extrude_cut(depth_mm=None, through_all=True, cut_downward=True)
            else:
                build_op(builder, op)
        builder.rebuild()
        paint(doc, color)
        sw.save_document(doc, path)
    finally:
        sw.close_document(doc)
    idle(sw)


def cylinder_axes(doc):
    from generate import sw_get

    result = []
    for b in doc.GetBodies2(0, False):
        for f in sw_get(b, "GetFaces"):
            surface = sw_get(f, "GetSurface")
            if sw_get(surface, "IsCylinder"):
                p = sw_get(surface, "CylinderParams")
                result.append((np.array(p[:3]) * 1000, np.array(p[3:6]), float(p[-1]) * 2000))
    return result


def verify(sw, key, path, station=None, side=0):
    from generate import PB
    from native_audit import feature_report

    doc = sw.open_part(path)
    try:
        rec = asdict(PB.verify_part_document(doc))
        rec.update(feature_report(doc))
        assert not rec["warnings"] and not rec["feature_errors"] and rec["solid_body_count"] == 1
        axes = cylinder_axes(doc)
        if station is not None:
            center = np.array(hole(station))
            if side:
                target = np.array([-side * center[0], center[1]])
                bores = [x[:2] for x, u, d in axes if abs(d - HOLE) < 1.0e-5 and abs(u[2]) > 0.999]
                assert len(bores) == 1 and np.linalg.norm(bores[0] - target) < 1.0e-6
                bores = [np.array([-side * bores[0][0], bores[0][1]])]
            else:
                bores = [x[1:] for x, u, d in axes if abs(d - HOLE) < 1.0e-5 and abs(u[0]) > 0.999]
                pivots = [x[1:] for x, u, d in axes if abs(d - 4.5) < 1.0e-5 and abs(u[0]) > 0.999]
                assert len(bores) == len(pivots) == 2 and all(
                    np.linalg.norm(y) < 1.0e-6 for y in pivots
                )
                assert not any(abs(d - 39.4) < 1.0e-5 or abs(d - 48.6) < 1.0e-5 for _, _, d in axes)
            assert max(np.linalg.norm(y - center) for y in bores) < 1.0e-6
            rec["index_holes_yz_mm"] = [y.tolist() for y in bores]
            rec["pitch_deg"] = float(math.degrees(math.atan2(*bores[0])))
            rec["pitch_error_deg"] = abs(rec["pitch_deg"] - layout[station][2])
            assert rec["pitch_error_deg"] < 1.0e-7
            sw.save_document(doc, newpath(STEP / (stem(key) + ".STEP")))
            sw.save_document(doc, newpath(STL / (stem(key) + ".STL")))
        print(
            key,
            rec["solid_body_count"],
            rec["features"],
            round(rec["volume_mm3"], 5),
            rec.get("pitch_deg"),
        )
        return rec
    finally:
        sw.close_document(doc)


def parts():
    parts = {}
    with session() as sw:
        for key, ops in models().items():
            where = next((n, s) for n in layout for s in (-1, 0, 1) if key == pose(n, s)["k"])
            path = NATIVE / (stem(key) + ".SLDPRT")
            create(sw, key, ops, path, "EC902F" if key in FORK.values() else "2099B2")
            parts[key] = verify(sw, key, path, *where)
        record(AUDIT / "parts.json", dict(revision=sw.get_info().revision_number, parts=parts))


if __name__ == "__main__":
    parts()
