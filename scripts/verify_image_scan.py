"""Offline image-chain validation. No SDK, no physical devices or real calibration writes.

Generate independent planar board views and Gaussian laser stripes using the
V3.5 projection. The idealised images deliberately exclude secondary
reflections, saturation, rolling shutter, sidewalls and object shadows.
"""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
from pathlib import Path
import sys
from time import perf_counter
import numpy as np
import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.simulation import geometry, surface, ALL_TARGETS
from opto3d.scanning.alignment import fit_planes, fit_cylinder, empty_platform, CylinderProbe
from opto3d.scanning.manifest import reconstruct
from opto3d.scanning.analysis import replay
from opto3d.scanning.calibrations import Rig, CalibrationStore
from opto3d.utils.image_io import save_lossless_image
from opto3d.utils.atomic import write_json


from opto3d.station.scene import Simulator


def write_pose(root, images):
    for k, im in zip(["off", "a", "b"], images):
        save_lossless_image(im, root / (k + ".bmp"))
    write_json(
        root / "triplet.json",
        dict(serial="SIMULATOR", frame_numbers=[1, 2, 3], synthetic=True, status="complete"),
    )


def run(
    directory, step=0.5, case="B_pockets", sign=1, prepare_only=False, return_radius=None, radius=90
):
    start = perf_counter()
    sim = Simulator(return_radius)
    # Never make these known synthetic calibrations active in the application.
    store = CalibrationStore(directory / "synthetic-only", ROOT / "config")
    for i, z in enumerate([0, 12, 24, 36, 48, 60, 72]):
        write_pose(directory / "poses" / f"pose_{i}", sim.triplet(0, "plane", z, board=True))
    planes = fit_planes(directory / "poses", store.original)
    root = store.publish_planes(planes)
    rig = Rig.load(root, need_axis=False)
    print("planes", [(k, p.pose_count, round(p.rmse_mm, 5)) for k, p in planes.items()], flush=True)
    write_pose(directory / "empty", sim.triplet(0, "plane", 0))
    empty = empty_platform(directory / "empty", rig)
    probe = CylinderProbe(empty, rig.camera)
    profiles = []
    for angle in range(0, 360, 10):
        dark, a, b = sim.triplet(sign * angle)
        profiles.extend(reconstruct(angle, a, b, dark, rig, chord_probe=probe))
    fit = fit_cylinder(profiles, empty)
    center_error = float(np.linalg.norm(fit.axis.c - sim.axis.c))
    print("axis", fit.axis, center_error, flush=True)
    root = store.publish_axis(fit.axis)
    assert fit.axis.rotation_sign == sign
    report = dict(
        synthetic=True,
        description="Synthetic images, not physical measurements",
        case=case,
        step=step,
        return_radius_mm=sim.return_radius,
        axis_center_error_mm=center_error,
        radial_rmse_mm=fit.axis.radial_rmse_mm,
        plane_rmse_mm={k: p.rmse_mm for k, p in planes.items()},
        calibration_s=perf_counter() - start,
        detected_positions=len(fit.angles),
    )
    if prepare_only:
        return report
    manifest = directory / "scan.csv"
    with manifest.open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["angle_deg", "laser_id", "on", "off"])
        save_lossless_image(sim.blank, directory / "background.bmp")
        for i, angle in enumerate(np.arange(0, 360, step)):
            _, a, b = sim.triplet(sign * angle, case)
            for name, img in (("laser_a", a), ("laser_b", b)):
                path = f"{i:04d}_{name}.png"
                save_lossless_image(img, directory / path)
                w.writerow([angle, name, path, "background.bmp"])
    write_json(directory / "session.json", dict(status="complete", synthetic=True, step_deg=step))
    report["projection_and_storage_s"] = perf_counter() - start - report["calibration_s"]
    print("Replay", step, flush=True)
    result = replay(manifest, root, radius=radius, folder=directory / "result", save_cloud=False)
    r = result.report
    assert r["synthetic"]
    report["truth_mm3"] = float(ALL_TARGETS[case])
    report["errors_pct"] = [
        float(100 * (r[k] / ALL_TARGETS[case] - 1))
        for k in ("height_mm3", "slices_mm3", "mesh_mm3")
    ]
    report["result"] = r
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path)
    p.add_argument("--case", choices=list(ALL_TARGETS), default="B_pockets")
    p.add_argument("--step", type=float, choices=(0.25, 0.5, 1.0), default=0.5)
    p.add_argument("--reverse", action="store_true")
    p.add_argument("--calibration-only", action="store_true")
    p.add_argument(
        "--return-radius",
        type=float,
        default=None,
        help="Synthetic stripe endpoint in mm (default: table rim)",
    )
    p.add_argument("--radius", type=float, default=90, help="Integration domain in mm")
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="opto_image_") as tmp:
        result = run(
            Path(tmp),
            args.step,
            args.case,
            -1 if args.reverse else 1,
            args.calibration_only,
            args.return_radius,
            args.radius,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.output:
            write_json(args.output, result)


if __name__ == "__main__":
    main()
