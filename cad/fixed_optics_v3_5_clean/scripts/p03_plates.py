"""Pack only verified changed parts, then measure the serialized 3MF meshes and slice offline."""

from pathlib import Path
import json, math, os, zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from tempfile import TemporaryDirectory
import numpy as np
from p03_fixed import (
    R,
    OUT,
    STL,
    PLATES,
    AUDIT,
    STEP,
    stem,
    hole,
    layout,
    FORK,
    CAP,
    HOLE,
    ARM,
    LID,
    rotmat,
    record,
    newpath,
)
from verify_sightlines_and_mass import load_stl_triangles, stl_to_indexed, signed_volume_mm3
import a1_slice

CAPS = "01K_P03_Reuse_6Caps"
DIRECT = "01F_P03_3FixedForks"
TEST = "01T_P03_Try_1Cam_1Laser"
REST = "01R_P03_AfterTrial_4Caps"
columns = list(layout)


def placements(name):
    if name == CAPS:
        return [
            (CAP[station, s], x, y)
            for station, x in zip(columns, [88.0, 128.0, 168.0])
            for s, y in ((-1, 110.0), (1, 146.0))
        ]
    if name == TEST:
        return [(CAP["camera", 1], 108.0, 128.0), (CAP["A", 1], 148.0, 128.0)]
    if name == REST:
        return [
            (CAP["camera", -1], 108.0, 110.0),
            (CAP["A", -1], 148.0, 110.0),
            (CAP["B", -1], 108.0, 146.0),
            (CAP["B", 1], 148.0, 146.0),
        ]
    assert name == DIRECT
    return [
        (FORK[station], x, y)
        for station, x, y in zip(columns, [128.0, 77.0, 179.0], [76.0, 170.0, 170.0])
    ]


def orient(key, angle=90.0):
    raw = load_stl_triangles(STL / (stem(key) + ".STL"))
    M = rotmat(angle if key in FORK.values() else 0.0, 0)
    p = raw @ M.T
    lo, hi = p.min((0, 1)), p.max((0, 1))
    shift = (lo + hi) / 2
    shift[2] = lo[2]
    return p - shift, shift, M


def write_plate(path, name, angle=90.0):
    indices = {}
    objects, build = [], []
    for key, x, y in placements(name):
        if key not in indices:
            idx = indices[key] = len(indices) + 1
            t, _, _ = orient(key, angle)
            points, faces, bad = stl_to_indexed(t)
            assert not bad
            vs = "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in points)
            fs = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces)
            objects.append(
                f'<object id="{idx}" type="model" name="{stem(key)}"><mesh><vertices>{vs}</vertices><triangles>{fs}</triangles></mesh></object>'
            )
        build.append(f'<item objectid="{indices[key]}" transform="1 0 0 0 1 0 0 0 1 {x} {y} 0"/>')
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        f'<resources>{"".join(objects)}</resources><build>{"".join(build)}</build></model>'
    )
    source = next((R / "08_打印排版3MF").glob("01_*.3mf"))
    with (
        zipfile.ZipFile(source) as ref,
        zipfile.ZipFile(newpath(path), "x", zipfile.ZIP_DEFLATED) as archive,
    ):
        for key in ("[Content_Types].xml", "_rels/.rels"):
            archive.writestr(key, ref.read(key))
        archive.writestr("3D/3dmodel.model", xml.encode("utf8"))


def measure_bore(uv, center, d):
    pts = np.unique(np.round(uv, 5), axis=0)
    rel = pts - center
    rim = rel[np.abs(np.linalg.norm(rel, axis=1) - d / 2) < 0.002]
    # Join duplicate STL seam vertices even across the 2pi branch.
    theta = np.arctan2(rim[:, 1], rim[:, 0])
    rim = rim[np.argsort(theta)]
    a = np.roll(rim, -1, axis=0)
    chord = np.linalg.norm(rim - a, axis=1)
    ok = chord > 0.0001
    cut = 2 * np.abs(rim[:, 0] * a[:, 1] - rim[:, 1] * a[:, 0])[ok] / chord[ok]
    assert len(cut) >= 72 and min(cut) > d - 0.01
    center_fit = (
        np.linalg.lstsq(
            np.column_stack((2 * rim, np.ones(len(rim)))), (rim * rim).sum(1), rcond=None
        )[0][:2]
        + center
    )
    assert np.linalg.norm(center_fit - center) < 1e-4
    return dict(
        inscribed_mm=round(float(min(cut)), 6),
        edges=int(ok.sum()),
        center_mm=center_fit.round(6).tolist(),
    )


def verify(path, name, angle=90.0):
    with zipfile.ZipFile(path) as f:
        assert f.testzip() is None
        doc = ET.fromstring(f.read("3D/3dmodel.model"))
    assert doc.get("unit") == "millimeter"
    partinfo = json.loads((AUDIT / "parts.json").read_text("utf8"))["parts"]
    src, results = {}, {}
    for body in doc.findall(".//{*}object"):
        key = body.get("name").removeprefix("FX35_")
        uv = np.array([[float(v.get(c)) for c in "xyz"] for v in body.findall(".//{*}vertex")])
        tri = np.array(
            [[int(t.get("v" + k)) for k in "123"] for t in body.findall(".//{*}triangle")]
        )
        edges = np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
        a, cnt = np.unique(edges, axis=0, return_counts=True)
        assert cnt.max() == 1 and set(map(tuple, a)) == set(map(tuple, a[:, ::-1]))
        volume = signed_volume_mm3(uv[tri])
        delta = 100 * (volume / partinfo[key]["volume_mm3"] - 1)
        assert abs(delta) < 0.02 and abs(uv[:, 2].min()) < 1.0e-5
        _, shift, M = orient(key, angle)
        model = (uv + shift) @ M
        step = (STEP / (stem(key) + ".STEP")).read_text("latin1")
        assert "END-ISO-10303-21" in step and "MANIFOLD_SOLID_BREP" in step
        report = dict(
            volume_mm3=round(float(volume), 5),
            delta_pct=round(float(delta), 7),
            triangles=len(tri),
            closed=True,
            holes=[],
        )
        if key in FORK.values():
            station = next(n for n in columns if FORK[n] == key)
            for x in (-33.3, -25.3, 25.3, 33.3):
                yz = model[np.abs(model[:, 0] - x) < 0.001, 1:]
                center = measure_bore(yz, np.array(hole(station)), HOLE)
                pivot = measure_bore(yz, np.array([0.0, 0.0]), 4.5)
                dy, dz = np.subtract(center["center_mm"], pivot["center_mm"])
                assert abs(math.hypot(dy, dz) - ARM) < 0.0001
                pitch = math.degrees(math.atan2(dy, dz))
                assert abs(pitch - layout[station][2]) < 0.0001
                report["holes"].append(
                    dict(x_mm=x, pivot=pivot, lock=center, pitch_deg=round(pitch, 6))
                )
        else:
            station, side = next((n, s) for (n, s), v in CAP.items() if v == key)
            for z in (0.0, LID):
                yz = model[np.abs(model[:, 2] - z) < 0.001, :2] * [-side, 1]
                center = measure_bore(yz, np.array(hole(station)), HOLE)
                pitch = math.degrees(math.atan2(*center["center_mm"]))
                assert abs(pitch - layout[station][2]) < 0.0001
                report["holes"].append(dict(z_mm=z, lock=center, pitch_deg=round(pitch, 6)))
        results[key] = report
        src[body.get("id")] = key, uv
    locations = []
    for i in doc.findall(".//{*}item"):
        key, points = src[i.get("objectid")]
        shift = np.fromstring(i.get("transform"), sep=" ")
        assert np.array_equal(shift[:9], np.eye(3).ravel())
        mins, maxs = points.min(0) + shift[9:], points.max(0) + shift[9:]
        assert min(mins[:2]) >= 6 and max(maxs[:2]) < 250 and mins[2] == 0.0
        for _, lo, hi in locations:
            assert np.maximum(mins[:2] - hi[:2], lo[:2] - maxs[:2]).max() > 6.0
        locations.append((key, mins, maxs))
    assert Counter(k for k, _, _ in locations) == Counter(k for k, x, y in placements(name))
    print(
        "Plate:",
        name,
        len(locations),
        [r["holes"][0]["lock"]["inscribed_mm"] for r in results.values()],
    )
    return dict(models=results, items=placements(name), rotation_x=angle if name == DIRECT else 0)


def trial(path, support):
    exe = Path(os.environ.get("BAMBU_EXE", r"D:\bambu\Bambu Studio\bambu-studio.exe"))
    profiles = Path(os.environ["APPDATA"]) / "BambuStudio/system/BBL"
    code = "P03D" if support else "P03K"
    a1_slice.FINE.add(code)
    if support:
        a1_slice.SUPPORT.add(code)
    with TemporaryDirectory(prefix="P03_Bambu_", ignore_cleanup_errors=True) as temp:
        row = a1_slice.trial(Path(temp), path, code, profiles, exe)
    print(path.name, row["count"], row["seconds"], row["grams"], row["warning"])
    return row


def main(names=(CAPS, TEST, REST, DIRECT)):
    evidence = {}
    assert Counter(k for k, *_ in placements(CAPS)) == Counter(
        k for k, *_ in placements(TEST) + placements(REST)
    )
    for name in names:
        out = PLATES / (name + ".3mf")
        write_plate(out, name)
        evidence[name] = verify(out, name)
        evidence[name]["slice"] = trial(out, name == DIRECT)
        assert not evidence[name]["slice"]["warning"]
        record(AUDIT / (name + ".json"), evidence[name])


if __name__ == "__main__":
    main()
