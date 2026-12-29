"""SolidWorks acceptance of the opt-in P03 alternatives with readback and interference tests."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json, sys
import numpy as np
from PIL import Image

from p03_fixed import (
    R,
    OUT,
    NATIVE,
    STEP,
    PICS,
    AUDIT,
    EAR,
    LID,
    ARM,
    layout,
    items,
    rotmat,
    stem,
    record,
    newpath,
    models,
    variant,
    pose,
    session,
    idle,
    create,
    FORK,
    CAP,
)
from assembly import (
    place_batch,
    idcheck,
    sw_get,
    select_group,
    face,
    mate,
    module,
    raw,
    xform,
    npart,
)
from native_audit import feature_report
from service_checks import groups, GAUGES, probe


def image(sw, d, name, eye):
    # Direct viewport grab, same convention as V3.5 assembly.py.
    direction = np.array(eye, dtype=float)
    direction /= np.linalg.norm(direction)
    x = np.cross([0.0, 0.0, 1.0], direction)
    x /= np.linalg.norm(x)
    y = np.cross(direction, x)
    mat = np.vstack((x, y, direction))
    d.ClearSelection2(True)
    view = module().IModelView(raw(d.ActiveView))
    view.Orientation3 = xform(sw, mat)
    sw_get(d, "ViewZoomtofit2")
    sw_get(d, "GraphicsRedraw2")
    with TemporaryDirectory(prefix="p03view_") as tmp:
        path = Path(tmp) / "view.bmp"
        assert d.SaveBMP(str(path), 1800, 1040)
        with Image.open(path) as im:
            im.save(newpath(PICS / (name + ".png")))


def check(d, inst, fixtures):
    from opto3d.cad.assembly_builder import _euler_xyz_matrix

    d.ForceRebuild3(False)
    stats = feature_report(d)
    problems = idcheck(d)
    if problems or stats["warnings"]:
        raise ValueError((problems, stats))
    cp = d.GetComponents(True)
    assert len(cp) == len(inst), (len(cp), len(inst))
    expected = Counter()
    actual = Counter()

    def ident(path, pose):
        return (str(path).casefold(), tuple(np.round(pose, 8)))

    for it in inst:
        rot = _euler_xyz_matrix(it["rx"], it["ry"], it["rz"])
        coords = [*rot.T.ravel(), *[x / 1000 for x in it["pos"]], 1.0]
        key = it["k"]
        if key == "ROTOR":
            coords = []
        expected[ident(fixtures.get(key, npart(key)), coords)] += 1
    for c in cp:
        which = Path(sw_get(c, "GetPathName")).resolve()
        assert not sw_get(c, "IsSuppressed") and sw_get(c, "GetModelDoc2") is not None, which
        loc = module().IMathTransform(raw(module().IComponent2(raw(c)).Transform2)).ArrayData
        coords = loc[:13] if which.suffix.lower() != ".sldasm" else []
        actual[ident(which, coords)] += 1
    if expected != actual:
        raise ValueError(
            (list((expected - actual).items())[:2], list((actual - expected).items())[:2])
        )
    stats.update(
        top=len(cp),
        interferences=problems,
        unresolved=0,
        transforms_verified=len(cp) - int(any(i["k"] == "ROTOR" for i in inst)),
    )
    if any(i["k"] == "ROTOR" for i in inst):
        children = d.GetComponents(False)
        stats["leaf_parts"] = len(children) - 1
        assert all(
            not sw_get(c, "IsSuppressed") and sw_get(c, "GetModelDoc2") is not None
            for c in children
        )
    return stats


def run(sw, label, inst, fixtures, *, save=False, step=False, eyes=()):
    idle(sw)
    d = sw.new_assembly()
    try:
        d.ActiveView.EnableGraphicsUpdate = False
        by = place_batch(d, inst, fixtures)
        if "ROTOR" in by:
            bearing = by["T01_Bearing"]
            children = sw_get(by["ROTOR"], "GetChildren")
            shaft = next(c for c in children if "T02_Spindle" in str(sw_get(c, "Name2")))
            shim = next(c for c in children if "T19_Shim" in str(sw_get(c, "Name2")))
            mate(d, 1, face(bearing, "r", 6.0), face(shaft, "r", 6.0))
            mate(d, 0, face(bearing, "z", 8.0), face(shim, "z", -34.0))
        d.ForceRebuild3(False)
        if not save:
            issues = feature_report(d)
            clashes = idcheck(d)
            assert not issues["warnings"] and not clashes, (label, issues, clashes[:6])
            issues.update(interferences=clashes, top=len(inst))
        d.ActiveView.EnableGraphicsUpdate = True
        if save or eyes:
            d.ShowNamedView2("*Isometric", 7)
            d.ViewZoomtofit2()
        if save:
            path = newpath(NATIVE / (stem(label) + ".SLDASM"))
            sw.save_document(d, path)
        else:
            for name, eye in eyes:
                image(sw, d, name, eye)
    finally:
        sw.close_document(d)
    idle(sw)
    if save:
        d = sw.open_assembly(path)
        try:
            issues = check(d, inst, fixtures)
            if step:
                sw.save_document(d, newpath(STEP / (stem(label) + ".STEP")))
            for name, eye in eyes:
                image(sw, d, name, eye)
        finally:
            sw.close_document(d)
        idle(sw)
    issues.update(reopened=save, tool_count=len([i for i in inst if i["g"] == "gauge"]))
    print(label, issues, flush=True)
    return issues


def tools_for(inst):
    p = []
    for it in inst:
        if it["k"] != "S05_Pivot":
            continue
        r = rotmat(it["rz"], 2) @ rotmat(it["ry"], 1)
        p.append(probe("bit4", np.array(it["pos"]) + 4.05 * r[:, 2], ry=it["ry"], rz=it["rz"]))
    assert len(p) == 12
    return p


def comparison(station):
    # Local planes on the same scale, with no bolts hiding the new bores.
    old = "P03_Fork2020_L" if layout[station][3] < 0 else "P03_Fork2020_R"

    def move(k, y):
        return dict(k=k, pos=[0.0, y, 0.0], g="optic", rx=0.0, ry=0.0, rz=0.0)

    group = [move(old, -76.0), move(FORK[station], 0.0), move(old, 76.0)]
    for s in (-1, 1):
        cap = pose(station, s)
        cap.update(pos=[s * (EAR + LID), 76.0, 0.0], rz=-90.0 * s)
        group.append(cap)
    return group


def build(section):
    fixtures = {k: NATIVE / (stem(k) + ".SLDPRT") for k in models()}
    assert all(f.exists() for f in fixtures.values())
    ops = {name: (parts, tools) for name, parts, tools in groups()}
    station, unused = ops["pivot_before_top"]
    report = {}
    with session() as sw, TemporaryDirectory(prefix="fx35pitch_") as tmp:
        if section == "tools":
            for k in ("bit4", "bit_short", "wire_corridor", "wire_peak", "wire_drop"):
                fixtures[k] = Path(tmp) / ("P03V35_" + k + ".SLDPRT")
                create(sw, k, GAUGES[k], fixtures[k], "CC6633")
        for mode in ("direct", "reuse"):
            if section == "tools":
                inst = variant(station, mode)
                for k in (
                    "empty_forks",
                    "approach_camera_8mm",
                    "approach_A_8mm",
                    "approach_B_8mm",
                    "left_laser_wire",
                    "right_laser_wire",
                    "pivot_before_top",
                ):
                    parts, tools = ops[k]
                    if mode == "reuse" and (k == "empty_forks" or k.startswith("approach_")):
                        # The caps are fitted after all three fixtures have been slid into place.
                        continue
                    if k == "pivot_before_top":
                        parts = inst
                        tools = tools_for(inst)
                    else:
                        parts = variant(parts, mode)
                    key = mode + "_" + k
                    report[key] = run(sw, key, parts + tools, fixtures)
            elif section == "views":
                n = "camera" if mode == "direct" else "B"
                key = "comparison_" + n
                report[key] = run(sw, key, comparison(n), fixtures, eyes=[(key, (1.0, 0.05, 0.06))])
                bare = [
                    q
                    for q in station
                    if q["k"].startswith(
                        ("P03_", "P01_", "P02_", "S06_", "O0", "S02_", "S03_", "S01_")
                    )
                ]
                bare = variant(bare, mode)
                key = "heads_" + mode
                report[key] = run(sw, key, bare, fixtures, eyes=[(key, (0.82, 1.0, 0.5))])
            elif section in ("direct", "reuse") and mode == section:
                optical = variant(station, mode)
                # Leave no tools or derived envelope in the installed assemblies.
                key = "P03_" + mode + "_Optics"
                report[key] = run(
                    sw,
                    key,
                    optical,
                    fixtures,
                    save=True,
                    step=True,
                    eyes=[(key, (0.74, 1.0, 0.34))],
                )
                complete = variant(select_group("full"), mode)
                key = "P03_" + mode + "_Full"
                report[key] = run(
                    sw, key, complete, fixtures, save=True, eyes=[(key, (0.8, 1.0, 0.4))]
                )
        record(
            AUDIT / (section + ".json"),
            dict(revision=sw.get_info().revision_number, records=report),
        )


if __name__ == "__main__":
    for section in sys.argv[1:] or ("views", "tools", "direct", "reuse"):
        build(section)
