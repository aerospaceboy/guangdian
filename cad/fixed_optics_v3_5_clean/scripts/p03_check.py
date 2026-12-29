"""Read back the actual V3.5 01 and optional P03 print meshes in mm. No SolidWorks access."""

import hashlib
import math
import json
import numpy as np
from manifold3d import Mesh64, Manifold as Solid
from p03_fixed import (
    R,
    OUT,
    STL,
    AUDIT,
    PLATES,
    KEY_D,
    KEY_YZ,
    LID,
    EAR,
    HOLE,
    ARM,
    layout,
    models,
    stem,
    rotmat,
    variant,
    items,
    pose,
    record,
    hole,
    FORK,
    CAP,
)
from p03_plates import CAPS, DIRECT, REST, TEST, orient, verify
from audit_print import plate as original
from verify_sightlines_and_mass import (
    load_stl_triangles,
    stl_to_indexed,
    ray_hits_mesh,
    transform_tris,
    circle,
)
from sweep_clearance import transform, clearance, sweep
from collections import Counter
import xml.etree.ElementTree as ET
import zipfile


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unpack():
    # Invert the packing rotations and offsets after reading vertices back.
    shapes = {}
    plates = {}
    for name in (DIRECT, CAPS, TEST, REST):
        path = PLATES / (name + ".3mf")
        ref = json.loads((AUDIT / (name + ".json")).read_text("utf8"))
        assert ref["slice"]["sha256"] == sha(path) and not ref["slice"]["warning"]
        assert verify(path, name)["models"] == ref["models"]
        with zipfile.ZipFile(path) as z:
            doc = ET.fromstring(z.read("3D/3dmodel.model"))
        index = {}
        for body in doc.findall(".//{*}object"):
            k = body.get("name").removeprefix("FX35_")
            index[body.get("id")] = k
            p = np.array([[float(v.get(c)) for c in "xyz"] for v in body.findall(".//{*}vertex")])
            f = np.array(
                [[int(t.get("v" + c)) for c in "123"] for t in body.findall(".//{*}triangle")]
            )
            src, shift, M = orient(k)
            assert np.max(np.abs(src - p[f])) < 1.2e-5
            tri = (p[f] + shift) @ M
            if k in shapes:
                assert np.array_equal(shapes[k], tri)
            shapes[k] = tri
        plates[name] = Counter(index[o.get("objectid")] for o in doc.findall(".//{*}item"))
    assert plates[REST] + plates[TEST] == plates[CAPS]
    assert len(shapes) == 7
    old = next((R / "08_打印排版3MF").glob("01_*.3mf"))
    assert sha(old) == "809b54a48422c14020dc902e4a1fae279761379977cebaa3e53940cb9e9c9e45"
    for k, t in original("01")[0].items():
        if not k.startswith("P03_"):
            continue
        raw = load_stl_triangles(R / "07_PLA打印STL" / (stem(k) + ".STL"))
        off = np.array([-3.5 if k.endswith("_R") else 3.5, 2, 42])
        assert abs(t - off - raw).max() < 0.0001
        shapes[k] = t - off
    return shapes


def solid(tri):
    v, t, bad = stl_to_indexed(tri)
    assert not bad
    result = Solid(Mesh64(v.astype(float), t.astype(np.uint64)))
    assert result.volume() > 0.0
    return result


def old_gap(tri, side):
    # Rotate the mating face into XY, sample the ear at half depth.
    section = solid(tri[:, :, [1, 2, 0]]).slice(29.3 * side)
    contours = section.to_polygons()

    def gap(point, radius):
        dist = 1.0e6
        for poly in contours:
            a = poly - point
            b = np.roll(a, -1, axis=0) - a
            t = np.clip(-np.sum(a * b, axis=1) / np.sum(b * b, axis=1), 0.0, 1.0)
            dist = min(dist, np.linalg.norm(a + b * t[:, None], axis=1).min())
        return round(float(dist - radius), 5)

    result = dict(
        pivot_m4=gap((0, 0), 2),
        camera_m4=gap(hole("camera"), 2),
        laser_m4=gap(hole("A"), 2),
        peg=gap(KEY_YZ, KEY_D / 2.0),
    )
    assert min(result.values()) > 0.09, result
    return result


def fit(meshes):
    saved = {}
    for station, (pos, az, pitch, mount) in layout.items():
        y, z = hole(station)
        key = "P03_Fork2020_" + ("R" if mount > 0 else "L")
        fork = solid(meshes[key])
        for side in (-1, 1):
            row = pose(station, side)
            local = dict(row, pos=[side * (EAR + LID), 0, 0], rz=-90.0 * side)
            cap = solid(meshes[row["k"]]).transform(transform(local))
            # Do not treat the intentional planar contacts as penetration.
            volume = abs((cap ^ fork).volume())
            assert volume < 0.001, (station, side, volume)
            # A lateral slide, without screws installed, from 8 mm outside.
            for d in np.arange(0.25, 8.1, 0.25):
                assert abs((cap.translate([side * d, 0, 0]) ^ fork).volume()) < 0.0001
            wrong = np.array([[1, 0, 0, 0], [0, 0, 1, 3], [0, 1, 0, -3]], float)
            reverse = abs((cap.transform(wrong) ^ fork).volume())
            assert reverse > 1.0, reverse
            saved[station + ("_P" if side > 0 else "_N")] = dict(
                original_slot_radial_gaps_mm=old_gap(meshes[key], side),
                overlap_mm3=round(volume, 7),
                reversed_top_front_overlap_mm3=round(reverse, 5),
                washer_edge_min_mm=round(min(27 - y, 24 - z) - 4.5, 5),
            )
    return saved


def rays(world):
    # Use the exact same field and start planes as verify_sightlines_and_mass.py.
    obs = [
        (a["k"], t, t.min((0, 1)), t.max((0, 1)))
        for a, t in world
        if a["g"] in ("frame", "optic", "bolt", "cover", "electric") and not a["k"].startswith("O0")
    ]
    lo = np.array([p[2] for p in obs])
    hi = np.array([p[3] for p in obs])
    hits = []
    counts = {}
    for name, (v, az, ph, sign) in layout.items():
        aim = rotmat(az, 2) @ rotmat(-ph, 0) @ np.array([0.0, 1.0, 0.0])
        pupil = np.array(v) + aim * (45 if name == "camera" else 20)
        if name == "camera":
            pts = [
                np.array([*p, z])
                for p in circle(84.853, 120)
                for z in (0.0, 30.0, 60.0, 90.0, 120.0)
            ]
        else:
            u = np.array(v[:2]) / np.linalg.norm(v[:2])
            pts = [
                np.array([*(r * u), z])
                for r in np.linspace(-84.853, 84.853, 35)
                for z in (0.0, 30.0, 60.0, 90.0, 120.0)
            ]
        counts[name] = len(pts)
        for q in pts:
            d = q - pupil
            assert d @ aim > 0.0
            p = pupil + d * ((26.5 if name == "camera" else 0.5) / (d @ aim))
            mask = ((np.maximum(q, p) >= lo - 0.001) & (np.minimum(q, p) <= hi + 0.001)).all(1)
            for j in np.flatnonzero(mask):
                k, t, bmin, bmax = obs[j]
                if ray_hits_mesh(p, q, t, bmin, bmax):
                    hits.append(k)
    assert not hits
    return dict(counts=counts, hits=hits)


def assembly(mode, meshes):
    from service_checks import groups

    sub, tools = next((i, p) for k, i, p in groups() if k == "pivot_before_top")
    expected = variant(items, mode)
    sync = []
    for station, (pos, az, ph, sign) in layout.items():
        y, z = hole(station)
        delta = LID if mode == "reuse" else 0.0
        for side in (-1, 1):
            for is_lock in (0, 1):
                ideal = np.array([0.0, 0.0]) if not is_lock else np.array([y, z])
                centers = []
                for key, x in (
                    ("S05_Pivot", 34.3 + delta * is_lock),
                    ("S08_Washer", 33.3 + delta * is_lock),
                    ("S06_Insert", 17.2),
                ):
                    target = np.array(pos) + rotmat(az, 2) @ np.array([x * side, *ideal])
                    found = [
                        q
                        for q in expected
                        if q["k"] == key and np.linalg.norm(np.array(q["pos"]) - target) < 1e-6
                    ]
                    assert len(found) == 1, (station, side, key)
                    centers.append(rotmat(az, 2).T @ (np.array(found[0]["pos"]) - pos))
                coords = np.array(centers)
                engagement = 16.0 - (abs(coords[0, 0]) - 25.0)
                assert abs(engagement - (6.7 - is_lock * delta)) < 1e-6
                sync.append(
                    dict(
                        station=station,
                        ear=side,
                        index=bool(is_lock),
                        engagement_mm=round(engagement, 3),
                        blind_remaining_mm=round(8.2 - engagement, 3),
                        axis_error_mm=float(np.max(abs(coords[:, 1:] - ideal))),
                    )
                )
    total = [
        (a, transform_tris(meshes[a["k"]], a["pos"], a["rx"], a["ry"], a["rz"]))
        for a in expected
        if a["g"] != "envelope"
    ]
    ray_report = rays(total)
    print(mode, "rays", ray_report)
    world = []
    for a, t in total:
        if t[:, :, 2].max() < 220:
            continue
        body = solid(t)
        world.append((a, body, np.array(body.bounding_box())))
    wire = json.loads((R / "evidence/sweep_clearance.json").read_text("utf8"))[
        "wire_centerlines_mm"
    ]
    wiregaps = {}
    for name, curve in wire.items():
        bead = Solid.sphere(3.03, quality=64)
        pts = np.array(curve)
        volume = [sweep(bead.translate(a), b - a) for a, b in zip(pts, pts[1:])]
        wiregaps[name] = clearance(name, volume, [q for q in world if q[0]["k"] != "O05_Wire"])
    print(mode, "6mm wire", wiregaps)
    fixed = [
        q
        for q in world
        if q[0]["k"].startswith(("P03_", "P03F_", "S04_", "S10_", "S20_", "A05_2020"))
    ]
    optics = [
        q
        for q in world
        if q[0]["k"].startswith(
            ("P01_", "P02_", "O01_", "O02_", "O04_", "O05_", "S01_", "S02_", "S03_", "S06_")
        )
    ]
    paths = {}
    for name, (pos, az, ph, sign) in layout.items():
        group = [q for q in optics if np.linalg.norm(np.asarray(q[0]["pos"]) - pos) < 50.0]
        direction = rotmat(az, 2)[:, 1]
        tight = dict(gap_mm=100)
        for offset in np.arange(75.0, -0.1, -0.5):
            moving = [q[1].translate(offset * direction) for q in group]
            check = clearance(name, moving, fixed)
            if check["gap_mm"] < tight["gap_mm"]:
                tight = dict(**check, at_mm=float(offset))
        fixed.extend(group)
        assert tight["gap_mm"] > 0.28
        paths[name] = dict(samples=151, closest=tight)
    print(mode, "insertion", paths)
    return dict(fasteners=sync, wire=wiregaps, rays=ray_report, insertion=paths)


def run():
    meshes = unpack()
    result = dict(fit=fit(meshes))
    print("Clearances", result["fit"]["camera_P"])
    for key in set(a["k"] for a in items):
        if key not in meshes:
            meshes[key] = load_stl_triangles(R / "stl_all" / (stem(key) + ".STL"))
    for mode in ("direct", "reuse"):
        result[mode] = assembly(mode, meshes)
    result["split_kit_matches"] = True
    result["unmodified_optical_plate_sha256"] = sha(next((R / "08_打印排版3MF").glob("01_*.3mf")))
    record(AUDIT / "mesh_checks.json", result)


if __name__ == "__main__":
    run()
