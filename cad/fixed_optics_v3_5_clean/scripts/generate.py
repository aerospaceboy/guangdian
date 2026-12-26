# -*- coding: utf-8 -*-
"""Generate all V3.5 native SolidWorks .SLDPRT parts, .STEP, .STL and verification JSONs."""
from __future__ import annotations

import json
import sys
import traceback
from dataclasses import asdict
from math import sqrt
from pathlib import Path
import numpy as np
from PIL import Image
import pythoncom
import win32com.client as win

from layout import R, items, spec
from opto3d.cad.assembly_builder import _get_sw_typelib_module as module, _unwrap_oleobj as raw
from opto3d.cad.part_builder import ParametricPartBuilder as PB
from opto3d.cad.sw_constants import (
    SW_EXPORT_STL_UNITS,
    SW_STL_BINARY_FORMAT,
    SW_STL_DONT_TRANSLATE_POSITIVE,
    SW_STL_QUALITY,
    SW_STL_QUALITY_FINE,
    SW_STL_SHOW_INFO_ON_SAVE,
)
from opto3d.cad.sw_session import SolidWorksSession, sw_get


def build_op(b: PB, op):
    cmd, *a = op
    if cmd == "polycut":
        offset, points = a
        b._begin_sketch_on_z(offset)
        for (x, y), (u, v) in zip(points, points[1:] + points[:1]):
            b._sm.CreateLine(x / 1000.0, y / 1000.0, 0.0, u / 1000.0, v / 1000.0, 0.0)
        return b._extrude_cut(depth_mm=None, through_all=True, cut_downward=True)
    if cmd == "slot_up":
        return b.add_straight_slot_cut_on_plane(*a, through_all=False, cut_negative_normal=False)
    if cmd == "s2":
        return b.add_straight_slot_cut_on_plane(*a, through_all=False)
    if cmd == "belt":
        U, r, c, width, h = a
        b._begin_sketch_on_z(0)
        m = b._sm
        f = (U - r) / c
        g = sqrt(1.0 - f * f)
        for d in (0.0, width):
            L = (U + d) / 1000.0
            S = (r + d) / 1000.0
            Cc = c / 1000.0
            m.CreateArc(0.0, 0.0, 0.0, L * f, L * g, 0.0, L * f, -L * g, 0.0, 1)
            m.CreateLine(L * f, -L * g, 0.0, Cc + S * f, -S * g, 0.0)
            m.CreateArc(Cc, 0.0, 0.0, Cc + S * f, -S * g, 0.0, Cc + S * f, S * g, 0.0, 1)
            m.CreateLine(Cc + S * f, S * g, 0.0, L * f, L * g, 0.0)
        return b._extrude_boss(h, flip_dir=False, merge=True)
    if cmd in ("fblind", "fup"):
        return b.add_circle_cut_on_plane(*a, through_all=False, cut_negative_normal=(cmd == "fblind"))
    if cmd == "blind_rect":
        plane, offset, x1, x2, y1, y2, depth, negative = a
        return b.add_rect_cut_on_plane(plane,offset,x1,x2,y1,y2,depth_mm=depth,
                                       through_all=False,cut_negative_normal=negative)
    if cmd == "rect":
        return b.add_rect_cut_on_plane(*a, through_all=True)
    return {
        "b": b.add_box,
        "r": b.add_ring,
        "c": b.add_cylinder,
        "p": b.add_groove,
        "h": b.add_through_holes,
        "s": b.add_straight_slot_cut_on_plane,
        "f": b.add_circle_cut_on_plane,
        "poly": b.add_polygon_boss_on_plane,
        "boss": b.add_box_on_plane,
        "arc": b.add_arc_slot_cut_on_plane,
        "bossC": b.add_circle_boss_on_plane,
    }[cmd](*a)


COLORS = {
    "Driver": "374c5c", "Door": "486789", "Brass": "ce994a", "Al": "99b0c4",
    "Steel": "62798f", "BlackAl": "29394a", "Motor": "22324b", "PLA": "17868c",
    "Bearing": "8097af", "Magnet": "f49342", "Belt": "374154", "PCB": "44806c",
    "Ref": "34445a", "Glass": "d1a435", "Shade": "47637b", "Test": "d4904e",
    "Switch": "cd532d", "Laser": "af4e35", "Ins": "cc8432", "Seal": "1c2e41",
}


def paint(doc, color_hex: str):
    try:
        arr = [int(color_hex[i:i + 2], 16) / 255.0 for i in (0, 2, 4)] + [0.35, 0.82, 0.25, 0.25, 0.0, 0.0]
        doc.MaterialPropertyValues = win.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, arr)
    except Exception:
        pass


def stem(k: str) -> str:
    return "FX35_" + k


def npart(k: str) -> Path:
    if k.startswith(("X02_", "X03_")):
        return (R / "15_极限孔槽与自由曲面实物测试件" / (stem(k) + ".SLDPRT")).absolute()
    return (R / "04_SolidWorks原生零件" / (stem(k) + ".SLDPRT")).absolute()


def shot_part(sw, d, name: str):
    bmp = sw.save_viewport_screenshot(d, R / "study" / (name + ".bmp"), 1400, 1050)
    with Image.open(bmp) as im:
        im.save(R / "13_SolidWorks真实验证截图" / (name + ".png"))


def generate_one(sw, k: str):
    a = spec[k]
    path = npart(k)
    ver = R / "evidence" / (k + ".json")
    if k in {"T14_Tension", "T07_Retainer", "A03_Standoff", "A07_Splice",
             "P01_CamCage", "P02_LaserCollar", "P02_LaserJaw","P03_Fork2020_R","P03_Fork2020_L"}:
        # Preserve the 22 physical parts, including the exact tessellation, even on
        # a fresh checkout without STEP or stl_all. Do not re-tessellate their bodies.
        if json.loads(ver.read_text("utf-8"))["source"] != json.loads(json.dumps(a)):
            raise RuntimeError(f"{k} is a locked printed interface")
        frozen = R / "07_PLA打印STL" / (stem(k) + ".STL")
        cached = R / "stl_all" / frozen.name
        cached.parent.mkdir(exist_ok=True)
        if not cached.exists() or cached.read_bytes()!=frozen.read_bytes():
            cached.write_bytes(frozen.read_bytes())
        step = R / "06_STEP交换模型" / (stem(k) + ".STEP")
        if not step.exists():
            doc=sw.open_part(path)
            try:
                sw.save_document(doc,step)
            finally:
                sw.close_document(doc)
        return
    sw.precision_stl = k in {
        "T03_Hub",
        "T04_Table",
        "T06_Seat",
        "T15_Pillar",
        "T19_Shim",
        "X02_HoleSlotGauge",
        "X03_FreeformTest",
        "T20_Sleeve",
        "T21_Cap",
        "T10_HallClip",
        "A04_Lip",
        "A06_Brace_L",
        "A06_Brace_R",
        "P12_Corner",
        "S20_SlideShim",
        "P10_Control",
        "G09_Support",
        "E05_Baffle",
        "E06_Hood",
        "A02_Deck_RL",
        "T12_Axis",
        "S12_Motor",
        "A01_Base_RL",
    }
    if ver.exists() and path.exists() and "--force" not in sys.argv and (R/"stl_all"/(stem(k)+".STL")).exists() and (
            not sw.precision_stl or json.loads(ver.read_text("utf-8")).get("stl_quality") == 3):
        if json.loads(ver.read_text(encoding="utf-8")).get("source") == json.loads(json.dumps(a)):
            return
    doc = sw.new_part()
    try:
        doc.ActiveView.EnableGraphicsUpdate = False
    except Exception:
        pass
    try:
        b = PB(sw, doc)
        for op in a["ops"]:
            try:
                build_op(b, op)
            except Exception:
                print("FAILED OP", k, op, flush=True)
                raise
        b.rebuild()
        try:
            doc.ActiveView.EnableGraphicsUpdate = True
        except Exception:
            pass
        paint(doc, COLORS[a["mat"]])
        sw.save_document(doc, path)
    finally:
        sw.close_document(doc)

    # Reopen and verify geometry, solid body count, feature errors, export STEP & STL
    d = sw.open_part(path)
    try:
        rec = asdict(PB.verify_part_document(d))
        print(f"  {k:18s} | bodies={rec['solid_body_count']} errs={rec['feature_error_count']} vol={rec['volume_mm3']:9.1f}mm3 size={np.round(rec['size_xyz_mm'], 2).tolist()}", flush=True)
        assert rec["solid_body_count"] == 1 and rec["volume_mm3"] > 0 and rec["feature_error_count"] == 0, (k, rec)

        step_target = (R / "15_极限孔槽与自由曲面实物测试件" if k.startswith(("X02_", "X03_")) else R / "06_STEP交换模型") / (stem(k) + ".STEP")
        sw.save_document(d, step_target)

        stl_all = R / "stl_all" / (stem(k) + ".STL")
        sw.save_document(d, stl_all)
        if a["mat"] == "PLA":
            dst = (R / "15_极限孔槽与自由曲面实物测试件" if k.startswith(("X02_", "X03_")) else R / "07_PLA打印STL") / (stem(k) + ".STL")
            dst.write_bytes(stl_all.read_bytes())

        if k in (
            "T12_Axis",
            "T18_Driver",
            "A02_Deck_RL",
            "A06_Brace_L",
            "T03_Hub",
            "A04_Lip",
            "T21_Cap",
            "P01_CamCage",
            "P02_LaserCollar",
            "P03_Fork2020_R",
            "A01_Base_FR",
            "A01_Base_RL",
            "A06_Brace_R",
            "T04_Table",
            "T06_Seat",
            "T14_Tension",
            "X02_HoleSlotGauge",
            "X03_FreeformTest",
        ):
            shot_part(sw, d, stem(k))

        rec["stl_quality"] = sw.app.GetUserPreferenceIntegerValue(SW_STL_QUALITY)
        rec["export_deviation_mm"] = sw.app.GetUserPreferenceDoubleValue(2)*1000
        rec["export_angle_rad"] = sw.app.GetUserPreferenceDoubleValue(3)
        rec["source"] = a
        ver.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        sw.close_document(d)


if __name__ == "__main__":
    (R / "evidence" / "placement.json").write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")
    with SolidWorksSession() as sw:
        print("SolidWorks:", sw.get_info(), flush=True)
        active = sw.get_info().active_doc_title
        app = sw.app
        iv = [SW_EXPORT_STL_UNITS, SW_STL_QUALITY]
        bv = [SW_STL_BINARY_FORMAT, SW_STL_SHOW_INFO_ON_SAVE, SW_STL_DONT_TRANSLATE_POSITIVE]
        old = [app.GetUserPreferenceIntegerValue(v) for v in iv] + [app.GetUserPreferenceToggle(v) for v in bv]
        doubles = {p: app.GetUserPreferenceDoubleValue(p) for p in (2,3)}
        failed = []
        try:
            if sw_get(app, "GetDocumentCount"):
                raise RuntimeError("Use an empty SolidWorks session for export")
            app.CommandInProgress = True
            app.SetUserPreferenceIntegerValue(SW_STL_QUALITY, SW_STL_QUALITY_FINE)
            assert app.GetUserPreferenceIntegerValue(SW_STL_QUALITY) == SW_STL_QUALITY_FINE
            app.SetUserPreferenceToggle(bv[-1], True)
            for k in spec:
                if len(sys.argv) > 1 and k not in sys.argv[1:]:
                    continue
                try:
                    generate_one(sw, k)
                except Exception:
                    traceback.print_exc()
                    failed.append(k)
        finally:
            for pref, original in doubles.items():
                app.SetUserPreferenceDoubleValue(pref, original)
            for v, orig in zip(iv, old):
                app.SetUserPreferenceIntegerValue(v, orig)
            for v, orig in zip(bv, old[2:]):
                app.SetUserPreferenceToggle(v, orig)
            app.CommandInProgress = False
            if active:
                sw.activate_document(active)
        if failed:
            print("FAILED PARTS:", failed, flush=True)
            sys.exit(1)
        print("Requested V3.5 part export complete", flush=True)
