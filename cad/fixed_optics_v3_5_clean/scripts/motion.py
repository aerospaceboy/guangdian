# -*- coding: utf-8 -*-
"""Reopen V3.5 assemblies, verify zero errors, drive 360-deg rotor motion (0.25/0.5/1/45..360 deg), check interferences."""
from __future__ import annotations

import json
import sys
from math import atan2, cos, degrees, radians, sin
from pathlib import Path
import numpy as np

from assembly import PB, R, SolidWorksSession, asm_path, idcheck, look, module, raw, sw_get, xform


def coords(comp):
    x = module().IComponent2(raw(comp)).Transform2
    return np.array(module().IMathTransform(raw(x)).ArrayData)


def validate_asm(sw, name: str, steps: list[float]):
    doc = sw.open_assembly(asm_path(name))
    app = sw.app
    app.CommandInProgress = True
    try:
        doc.ForceRebuild3(False)
        comps = doc.GetComponents(False)
        dd = {}
        frames = []
        for comp in comps:
            n = str(sw_get(comp, "Name2")).split("/")[-1].split("-")[0].replace("FX35_", "")
            dd[n] = comp
            frames.append(dict(key=n, matrix=coords(comp).tolist()))
        rec = {"name": name, "instances": len(comps), "errors": PB.check_feature_errors(doc), "poses": [], "frames": frames}
        print(f"  REOPEN [{name}]: instances={len(comps)} errors={len(rec['errors'])}", flush=True)
        if "ROTOR_R" in dd and "T04_Table" in dd:
            sp = module().IComponent2(raw(dd["ROTOR_R"]))
            for angle in steps:
                c, s = cos(radians(angle)), sin(radians(angle))
                m = xform(sw, np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]))
                solved = sp.SetTransformAndSolve2(m)
                sw_get(doc, "EditRebuild3")
                a = coords(dd["T04_Table"])
                t_deg = degrees(atan2(a[1], a[0])) % 360.0
                mag = np.round(coords(dd["T08_HomeMark"])[9:12] * 1000.0, 4).tolist()
                pose = dict(command_deg=angle, solve=bool(solved), readback_deg=round(t_deg, 5), magnet_mm=mag)
                if name in ("internal","full","check_R"):
                    pose["interference"] = idcheck(doc)
                print(f"    angle={angle:6.2f}deg -> readback={t_deg:8.4f}deg mag={mag} inf={len(pose.get('interference', []))}", flush=True)
                rec["poses"].append(pose)
            if not all(p["solve"] and not p["interference"] and
                       abs((p["command_deg"]-p["readback_deg"]+180)%360-180)<1e-4 for p in rec["poses"]):
                raise RuntimeError(f"Motion rejected in {name}: {rec['poses']}")
            # Reset to 0
            sp.SetTransformAndSolve2(xform(sw, np.eye(3)))
            sw_get(doc, "EditRebuild3")
        (R / "evidence" / (name + "_reopen.json")).write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        # Compute actual assembly bounding box in mm
        box = doc.GetBox(0)
        if box is not None and len(box) >= 6:
            bbox_mm = [round((box[i + 3] - box[i]) * 1000.0, 2) for i in range(3)]
            min_mm = [round(box[i] * 1000.0, 2) for i in range(3)]
            max_mm = [round(box[i + 3] * 1000.0, 2) for i in range(3)]
            rec["bbox_mm"] = bbox_mm
            rec["min_mm"] = min_mm
            rec["max_mm"] = max_mm
            (R / "evidence" / (name + "_reopen.json")).write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  BBOX [{name}]: {bbox_mm} mm (min={min_mm}, max={max_mm})", flush=True)
        if name == "check_R":
            look(sw, doc, "SW_check_R_reopen", (0.64, 1.0, 0.56))
    finally:
        sw.close_document(doc)
        app.CommandInProgress = False


if __name__ == "__main__":
    targets = sys.argv[1:] or ["internal", "full", "check_R"]
    for name in targets:
        prev = json.loads((R/"evidence"/(name+".json")).read_text(encoding="utf-8"))
        if prev["issues"] or prev["interference"]:
            raise RuntimeError(f"Correct static assembly errors before motion test: {name}")
    with SolidWorksSession() as sw:
        if sw_get(sw.app, "GetDocumentCount"):
            raise RuntimeError("Use an empty SolidWorks session for assembly work")
        for arg in targets:
            steps = [0, 0.25, 0.5, 1.0, 10.37, 45, 90, 142.6, 180, 270, 349.63, 359, 360] if arg in ("full", "check_R") else [0]
            validate_asm(sw, arg, steps)

