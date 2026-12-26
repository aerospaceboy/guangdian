"""Optional independent clearance audit (manifold3d 4.0 and NumPy).

Uses actual STL for fixed shapes. Swept slide and rotation tests are conservative
solid envelopes. The optical approach test samples 0.5 mm increments. Distances
are nominal geometry, not an as-built tolerance or strength guarantee.
"""

import json
import math
import numpy as np
from manifold3d import Manifold as Solid, Mesh64
from layout import R, C, spec, items, layout, rotmat, beltlength
from verify_sightlines_and_mass import load_stl_triangles, stl_to_indexed


def part(k):
    tri = load_stl_triangles(R / "stl_all" / ("FX35_" + k + ".STL"))
    points, faces, edges = stl_to_indexed(tri)
    if edges:
        raise ValueError(k)
    shape = Solid(Mesh64(points.astype(float), faces.astype(np.uint64)))
    assert shape.volume() > 0, k
    return shape


def transform(a):
    matrix = rotmat(a["rz"], 2) @ rotmat(a["ry"], 1) @ rotmat(a["rx"], 0)
    return np.column_stack((matrix, a["pos"]))


def cylinder(r, lo, hi, x=0, y=0):
    # Circumscribed polygon to avoid overestimating space at chord midpoints.
    return Solid.cylinder(hi - lo, r / math.cos(math.pi / 192), quality=192).translate((x, y, lo))


def block(width, depth, lo, hi, x=0, y=0):
    return Solid.cube((width, depth, hi - lo)).translate((x - width / 2, y - depth / 2, lo))


def sweep(solid, delta):
    # Exact for convex translational sweeps only.
    return Solid.batch_hull([solid, solid.translate(delta)])


def clearance(name, move, obstacles, limit=10):
    minimum = limit
    nearest = None
    for i, gauge in enumerate(move):
        bb = np.array(gauge.bounding_box())
        for a, shape, b in obstacles:
            if np.any(np.maximum(bb[:3] - b[3:], b[:3] - bb[3:]) >= minimum):
                continue
            clash = (gauge ^ shape).volume()
            if clash > 1e-5:
                raise AssertionError((name, i, a["k"], a["pos"], "intersection_mm3", clash))
            gap = gauge.min_gap(shape, minimum)
            if gap < minimum:
                nearest = a["k"]
                minimum = gap
    return dict(gap_mm=round(minimum, 5), nearest=nearest)


def inspect_geometry():
    models = {k: part(k) for k in spec}
    world = []
    for a in items:
        solid = models[a["k"]].transform(transform(a))
        world.append((a, solid, np.array(solid.bounding_box())))

    def include(*prefixes):
        return [entry for entry in world if entry[0]["k"].startswith(prefixes)]

    report = {}
    # Omit installed belt and moving group only. The mounting face is intentional
    # contact, so evaluate the body and sliding post/washer contacts separately.
    moving = ("T11_", "T12_", "T13_", "T18_", "S12_", "S19_", "T16_")
    obstacles = [obj for obj in world if not obj[0]["k"].startswith(moving)]
    bare = [o for o in obstacles if not o[0]["k"].startswith("T14_")]
    full_stroke = [
        block(42, 42 + 8, -86.5, -38.5, 0, -C),
        block(44, 44 + 8, -106.5, -86.5, 0, -C),
        block(20, 14 + 8, -102.5, -92.5, 0, -C - 29),
    ]
    report["motor_body_driver_plug"] = clearance("drive", full_stroke, bare)

    # Cylinder extruded across the full 8 mm slot. The pilot and four threaded
    # fasteners translate inside the unmodified T14.
    def slide(r, z0, z1, x=0, y=0):
        return sweep(cylinder(r, z0, z1, x, -C + y - 4), (0, 8, 0))

    report["pilot"] = clearance("pilot", [slide(11, -38.5, -36.5)], obstacles)
    report["shaft_and_flanges"] = clearance(
        "pinion", [slide(2.5, -38.5, -17), slide(10, -32, -17)], obstacles
    )
    report["motor_threads_in_slots"] = clearance(
        "slots",
        [slide(1.5, -41.9, -31.9, x, y) for x in (-15.5, 15.5) for y in (-15.5, 15.5)],
        obstacles,
    )
    report["heads_washers"] = clearance(
        "washers", [slide(3.5, -32.5, -29.5, x, y) for x in (-15.5, 15.5) for y in (-15.5, 15.5)], bare
    )
    for rad in (4.0, 3.2):
        tool = [
            cylinder(rad / 2, -29.45, 20.55, x, -C + y) for x in (-15.5, 15.5) for y in (-15.5, 15.5)
        ]
        report[f"tool_{rad:g}_vs_nominal_belt"] = clearance("belt tools", tool, include("T16_"))
    report["tensioning_range"] = {
        str(n): dict(center=round(C + n, 5), pitch_path=round(beltlength(C + n), 5)) for n in (-4, 0, 4)
    }
    # Account for all angles, including magnetic home positions between SW samples.
    report["magnet_360"] = clearance(
        "magnet",
        [cylinder(85, -8, -5) - cylinder(78.99, -9, -4)],
        include("A02_", "B04_M4x12", "T10_", "T09_", "B05_", "A04_"),
    )
    report["table_360"] = clearance(
        "table", [cylinder(95, -5, 0)], include("A04_", "B05_", "B04_M4x12", "T10_", "T09_")
    )
    report["hub_360"] = clearance(
        "hub", [cylinder(28, -14, -5)], include("A02_", "B04_M4x12", "T10_", "T09_", "B05_", "A04_")
    )
    report["lower_collar_vs_cap"] = clearance(
        "collar", [cylinder(10, -104.9, -96.9)], include("T07_", "T21_", "S17_", "T06_", "A01_")
    )
    report["belt_vs_posts_and_fasteners"] = clearance(
        "belt", [include("T16_")[0][1]], include("T15_", "B04_", "S12_", "S19_", "A02_", "A07_")
    )
    # Vertically insert the assembled four-piece deck before adding any clip,
    # fork or upper brace. All protrusions are vertical extrusions here.
    deck = include("A02_", "A04_", "B05_", "E05_", "T10_", "T09_", "B04_M4x12")
    deck += [o for o in include("A07_", "S16_") if -25 <= o[0]["pos"][2] <= -15]
    report["deck_lowering"] = clearance(
        "deck", [a[1] for a in include("A05_2020", "B04_M4x115", "T02_", "T05_", "T13_", "T16_")], deck
    )
    report["upper_bolts_vs_roof"] = clearance(
        "roof", [a[1] for a in include("S13_", "B04_M4x14")], include("G04_")
    )
    # SW models the engaged M6 thread at 4.9 mm to avoid artificial thread
    # collisions in the 5 mm tapping pilot. Explicitly test the 6 mm envelope
    # through the printed clearance holes without counting tapped stock.
    from layout import post_anchors

    for label, prefix, start, end in [("base","A01_",-115,-109),("brace","A06_",357,360.5)]:
        report["M6_passage_"+label]=clearance(label,
            [cylinder(3,start-.01,end+.01,x,y) for x,y in post_anchors],include(prefix))
    # Check screw tips against the bench, including the inverted middle strap.

    report["downward_hardware_vs_ground"] = clearance(
        "feet", [block(360, 400, -132, -127, 0, -64)], include("S11_", "B04_", "S16_", "B01_", "S23_")
    )
    report["motor_insertion_at_nominal"] = clearance(
        "motor insertion",
        [
            block(42, 42, -86.5, 35, 0, -C),
            block(44, 44, -106.5, 15, 0, -C),
            block(20, 14, -102.5, 20, 0, -C - 29),
        ],
        [
            e
            for e in include("T15_", "A01_", "B04_M4x95", "A07_", "B04_M4x14", "B04_M4x16")
            if e[2][2] < -38.5
        ],
    )
    # The U-brackets are already bolted to the uprights. Approach from the
    # open (+local Y) side, with the cage pre-tilted and USB unplugged.
    fixed = include("P03_", "S04_", "S10_", "S20_", "A05_2020")
    optics = include("P01_", "P02_", "O01_", "O02_", "O04_", "O05_", "S01_", "S02_", "S03_", "S06_")
    horizontal = {}
    for key, (position, az, ph, sgn) in layout.items():
        moving = [
            (a, m, b) for a, m, b in optics if np.linalg.norm(np.asarray(position) - a["pos"]) < 50
        ]
        direction = rotmat(az, 2)[:, 1]
        tightest = dict(gap_mm=10.0)
        for offset in np.arange(75.0, -0.01, -0.5):
            shifted = [m.translate(offset * direction) for a, m, b in moving]
            gap = clearance(key, shifted, fixed)
            if gap["gap_mm"] < tightest["gap_mm"]:
                tightest = dict(**gap, offset_mm=offset)
        horizontal[key] = dict(
            n=len(moving), samples=151, direction_from=direction.tolist(), closest=tightest
        )
        fixed.extend(moving)
    report["horizontal_insertion"] = horizontal
    cage = include("P01_")[0][1]
    reject = sum((cage.translate((0, 0, 8)) ^ m).volume() for a, m, b in include("S04_", "S20_"))
    assert reject > 0, "Update instructions: obstruction no longer reproduced"
    report["forbidden_camera_drop_at_plus_8_overlap_mm3"] = round(reject, 4)
    # Key fit checks use nominal threads. No thermal-insert retention is inferred.
    # Verify actual solids block the two former Ø44 floor openings. The lower
    # cable exit faces -Y. The upper and lower hoods both have solid 3 mm caps.
    for y, k in [(1, "A01_Base_FR"), (-1, "A01_Base_FL")]:
        sample = cylinder(21.9, -114.9, -109.1, y * 125, 45)
        assert (sample - models[k]).volume() < 1e-6
    hoods = []
    for k, lo in [("E05_Baffle", -51.5), ("E06_Hood", -85)]:
        hood = include(k)[0][1]
        solid = cylinder(16, lo + 0.05, lo + 2.95, 135, -195)
        assert (solid - hood).volume() < 1e-6
        # Rear slot open, front side closed.
        z = -96 if k == "E06_Hood" else -37.5
        rear = block(14, 5, z - 6, z + 6, 135, -217)
        front = block(14, 2.5, z - 6, z + 6, 135, -172.75)
        assert (rear ^ hood).volume() < 1.0e-6 and (front - hood).volume() < 1.0e-6
        hoods.append(dict(part=k, closed_skin_mm=3, exit_side="-Y", clear_passage_test_mm=[14, 12]))
    report["light_baffles"] = {"floor_openings_closed": 2, "hoods": hoods, "laser_safety_tested": False}
    report["front_knob_to_sheet_edges_mm"] = min(350 - (-115), 364.5 - 350, -94.5 + 115) - 6
    report["cover_clearance_minus_risers"] = clearance(
        "roof_to_optics",
        [o[1] for o in include("G04_")],
        include("O01_", "O02_", "O03_", "O04_", "O05_", "P01_", "P02_", "P03_", "A06_"),
    )
    return report


if __name__ == "__main__":
    result = inspect_geometry()
    print(json.dumps(result, indent=2))
    (R / "evidence" / "sweep_clearance.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf8"
    )
