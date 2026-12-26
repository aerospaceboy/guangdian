# -*- coding: utf-8 -*-
"""Assemble FX35_ROTOR, FX35_internal, FX35_full, FX35_check_R in SolidWorks 2024 API."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
import numpy as np
from PIL import Image
import pythoncom
import win32com.client

from generate import R, items, module, npart as partpath, raw, PB, SolidWorksSession, sw_get
from opto3d.cad.assembly_builder import ComponentPlacement, _apply_component_transform
from opto3d.cad.sw_session import vt_byref_long, vt_null_dispatch


def asm_path(sel: str) -> Path:
    return (R / "05_SolidWorks整机装配体" / ("FX35_" + sel + ".SLDASM")).absolute()


def npart(k: str) -> Path:
    return asm_path("ROTOR_R") if k == "ROTOR" else partpath(k)


def xform(sw, M: np.ndarray):
    data = [*M.T.flatten().tolist(), 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]
    mu = module().IMathUtility(raw(sw_get(sw.app, "GetMathUtility")))
    return mu.CreateTransform(win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, data))


def look(sw, d, name: str, eye):
    sw.activate_document(str(sw_get(d, "GetTitle")))
    m = d.ActiveView
    if m is None:
        return
    eye = np.array(eye, dtype=float)
    eye /= np.linalg.norm(eye)
    x = np.cross([0.0, 0.0, 1.0], eye)
    x /= np.linalg.norm(x)
    y = np.cross(eye, x)
    mat = np.vstack([x, y, eye])
    v = module().IModelView(raw(m))
    v.Orientation3 = xform(sw, mat)
    d.ClearSelection2(True)
    sw_get(d, "ViewZoomtofit2")
    sw_get(d, "GraphicsRedraw2")
    bmp = R / "study" / (name + ".bmp")
    if not d.SaveBMP(str(bmp), 1700, 1300):
        raise RuntimeError("SaveBMP failed")
    import time
    output = R / "13_SolidWorks真实验证截图" / (name + ".png")
    tmp = output.with_suffix(".tmp.png")
    with Image.open(bmp) as im:
        im.save(tmp)
    for attempt in range(6):
        try:
            tmp.replace(output)
            break
        except OSError:
            if attempt==5:
                raise
            time.sleep(.5*(attempt+1))


def face(comp, mode: str, value: float):
    doc = sw_get(comp, "GetModelDoc2")
    for body in doc.GetBodies2(0, False):
        for f in sw_get(body, "GetFaces"):
            surf = sw_get(f, "GetSurface")
            if mode == "r" and sw_get(surf, "IsCylinder"):
                data = sw_get(surf, "CylinderParams")
                if abs(data[-1] * 1000 - value) > 0.001 or math.hypot(*data[:2]) > 0.0001:
                    continue
            elif mode == "z" and sw_get(surf, "IsPlane"):
                b = sw_get(f, "GetBox")
                if max(abs(b[i] * 1000 - value) for i in (2, 5)) > 0.01:
                    continue
            else:
                continue
            ent = comp.GetCorresponding(f)
            if ent is None:
                raise ValueError("GetCorresponding failed")
            return module().IEntity(raw(ent))
    raise RuntimeError(("No face", mode, value))


def mate(d, typ: int, src, dst):
    d.ClearSelection2(True)
    data = sw_get(sw_get(d, "SelectionManager"), "CreateSelectData")
    data.Mark = 1
    for idx, obj in enumerate((src, dst)):
        ok = obj.Select4(bool(idx), data, False) if typ == 16 else obj.Select4(bool(idx), data)
        if not ok:
            raise RuntimeError(("select failed", idx, typ))
    stat = vt_byref_long()
    result = d.AddMate5(typ, 2, False, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 0.0, False, False, 0, stat)
    d.ClearSelection2(True)
    if result is None or stat.value != 1:
        raise RuntimeError(("mate failed", typ, stat.value))


def idcheck(d):
    d.ForceRebuild3(False)
    d.ClearSelection2(True)
    m = sw_get(d, "InterferenceDetectionManager")
    m.TreatCoincidenceAsInterference = False
    m.TreatSubAssembliesAsComponents = True
    m.IgnoreHiddenBodies = False
    m.ShowIgnoredInterferences = True
    try:
        res = []
        for a in sw_get(m, "GetInterferences") or ():
            res.append(dict(
                volume_mm3=round(float(sw_get(a, "Volume")) * 1e9, 5),
                names=[str(sw_get(i, "Name2")) for i in sw_get(a, "Components")],
            ))
        return res
    finally:
        m.Done()


def place_batch(d, inst, fixtures=None):
    """Insert in native coordinates and verify returned model identities and transforms."""
    from opto3d.cad.assembly_builder import _euler_xyz_matrix
    def array(kind,seq):
        return win32com.client.VARIANT(pythoncom.VT_ARRAY | kind, seq)
    fixtures = fixtures or {}
    paths = [str(fixtures[i["k"]] if i["k"] in fixtures else npart(i["k"])) for i in inst]
    poses = []
    for it in inst:
        rot = _euler_xyz_matrix(it["rx"],it["ry"],it["rz"])
        poses.append([*rot.T.ravel().tolist(),*[x/1000 for x in it["pos"]],1.,0.,0.,0.])
    comps = module().IAssemblyDoc(raw(d)).AddComponents3(array(pythoncom.VT_BSTR,paths),
                              array(pythoncom.VT_R8,[n for a in poses for n in a]),
                              array(pythoncom.VT_BSTR,[""]*len(paths)))
    if not comps or len(comps)!=len(inst):
        raise RuntimeError(f"SolidWorks returned {len(comps or [])} of {len(inst)} instances")
    by_key = {}
    d.ClearSelection2(True)
    fixed=[]
    for cp,a,pose,path in zip(comps,inst,poses,paths):
        obj=module().IComponent2(raw(cp))
        actual=np.array(module().IMathTransform(raw(obj.Transform2)).ArrayData)
        if not np.allclose(pose[:13],actual[:13],atol=1e-8,rtol=0) or Path(sw_get(cp,"GetPathName"))!=Path(path):
            raise RuntimeError(("Component readback failed",path,sw_get(cp,"GetPathName"),pose,actual))
        by_key.setdefault(a["k"],cp)
        if a["g"]!="spin" and not sw_get(cp,"IsFixed"):
            fixed.append(cp)
    if fixed:
        for cp in fixed:
            if not cp.Select4(True,vt_null_dispatch(),False):
                raise RuntimeError(("select for fixation",sw_get(cp,"Name2")))
        d.FixComponent()
    d.ClearSelection2(True)
    for cp,a in zip(comps,inst):
        if bool(sw_get(cp,"IsFixed")) != (a["g"]!="spin"):
            raise RuntimeError(("Incorrect fixation",sw_get(cp,"Name2")))
    return by_key


def make_asm(sw, name: str, inst: list[dict]):
    active = sw.get_info().active_doc_title
    partdocs = {}
    d = None
    comps = {}
    app = sw.app
    app.CommandInProgress = True
    try:
        d = sw.new_assembly()
        title = str(sw_get(d, "GetTitle"))
        av = d.ActiveView
        av.EnableGraphicsUpdate = False
        if "--serial" not in sys.argv:
            comps = place_batch(d, inst)
        else:
            app.DocumentVisible(False, 1)
            app.DocumentVisible(False, 2)
            for a in inst:
                k = a["k"]
                if k not in partdocs:
                    partdocs[k] = sw.open_assembly(npart(k)) if k == "ROTOR" else sw.open_part(npart(k))
            app.DocumentVisible(True, 1)
            app.DocumentVisible(True, 2)
            sw.activate_document(title)
            for i, a in enumerate(inst):
                if i % 25 == 0:
                    print(f"  [{name}] adding {i}/{len(inst)}", flush=True)
                k = a["k"]
                cp = d.AddComponent5(str(npart(k)), 0, "", False, "", 0.0, 0.0, 0.0)
                if cp is None:
                    raise RuntimeError("AddComponent5 failed: " + k)
                if k not in comps:
                    comps[k] = cp
                if i == 0:
                    d.ClearSelection2(True)
                    cp.Select4(False, vt_null_dispatch(), False)
                    d.UnfixComponent()
                _apply_component_transform(app, cp, ComponentPlacement(npart(k), *a["pos"], rx_deg=a["rx"], ry_deg=a["ry"], rz_deg=a["rz"]))
                if a["g"] != "spin":
                    d.ClearSelection2(True)
                    cp.Select4(False, vt_null_dispatch(), False)
                    d.FixComponent()
            d.ClearSelection2(True)
        d.ForceRebuild3(False)
        if "ROTOR" in comps:
            a_b = comps["T01_Bearing"]
            rot = comps["ROTOR"]
            b_sp = next(ch for ch in sw_get(rot, "GetChildren") if "T02_Spindle" in str(sw_get(ch, "Name2")))
            # Concentric on Ø12 shaft (r=6), Coincident on bearing top Z=8 (-34 world) vs upper inner spacer Z=-34
            mate(d, 1, face(a_b, "r", 6.0), face(b_sp, "r", 6.0))
            spacer = next(ch for ch in sw_get(rot, "GetChildren") if "T19_Shim" in str(sw_get(ch, "Name2")))
            mate(d, 0, face(a_b, "z", 8.0), face(spacer, "z", -34.0))
        d.ForceRebuild3(False)
        status = {"count": len(inst), "interference": idcheck(d), "issues": PB.check_feature_errors(d)}
        print(f"  [{name}] RESULT: count={status['count']} interferences={len(status['interference'])} issues={len(status['issues'])}", flush=True)
        if status["interference"] or status["issues"]:
            for inf in status["interference"][:15]:
                print("    INTERFERENCE:", inf, flush=True)
            raise RuntimeError(f"{name} assembly failed validation: {status}")
        av.EnableGraphicsUpdate = True
        d.ClearSelection2(True)
        d.ShowNamedView2("*Isometric", 7)
        d.ViewZoomtofit2()
        out = asm_path(name)
        sw.save_document(d, out)
        sw.save_document(d, R / "06_STEP交换模型" / ("FX35_" + name + ".STEP"))
        look(sw, d, "SW_" + name + "_iso", (0.62, 1.0, 0.54))
        if name == "internal":
            look(sw, d, "SW_internal_front", (0.0, 1.0, 0.25))
            look(sw, d, "SW_internal_side", (-1.0, 0.22, 0.22))
            look(sw, d, "SW_internal_top", (0.001, 1.0, 12.0))
        (R / "evidence" / (name + ".json")).write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf-8")
    finally:
        app.DocumentVisible(True, 1)
        app.DocumentVisible(True, 2)
        if d is not None:
            sw.close_document(d)
        for dd in partdocs.values():
            try:
                sw.close_document(dd)
            except Exception:
                pass
        app.CommandInProgress = False
        if active:
            sw.activate_document(active)


def select_group(mode: str):
    if mode == "ROTOR":
        return [dict(i, g="rigid") for i in items if i["g"] == "spin"]
    groups = {
        "internal": ["drive", "frame", "optic", "electric", "bolt"],
        "full": ["drive", "frame", "optic", "electric", "bolt", "cover"],
        "check": ["drive", "frame", "optic", "electric", "bolt", "envelope", "cover"],
    }[mode]
    sub = [i for i in items if i["g"] in groups]
    return sub + [dict(k="ROTOR", pos=[0.0, 0.0, 0.0], g="spin", rx=0.0, ry=0.0, rz=0.0)]


if __name__ == "__main__":
    targets = [arg for arg in sys.argv[1:] if arg != "--serial"] or ["internal", "full", "check_R"]
    with SolidWorksSession() as sw:
        if sw_get(sw.app, "GetDocumentCount"):
            raise RuntimeError("Use an empty SolidWorks session for assembly work")
        if not asm_path("ROTOR_R").exists() or "ROTOR_R" in targets:
            make_asm(sw, "ROTOR_R", select_group("ROTOR"))
        for name in targets:
            if name == "ROTOR_R":
                continue
            make_asm(sw, name, select_group(name.split("_")[0]))

