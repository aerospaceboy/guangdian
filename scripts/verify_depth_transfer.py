"""Check recovered geometry on unseen heights, separate from the stripe detector."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tempfile

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.reconstruction.triangulation import triangulate_laser_points
from opto3d.scanning.calibrations import CalibrationStore, Rig, LASERS
from opto3d.simulation import geometry
from opto3d.utils.atomic import write_json
from verify_image_scan import run as prepare


def check(folder):
    """Only the independent test fixture knows the true object-frame coordinates."""
    cfg, intrinsics, R, pupil, truth_axis = geometry()
    rig = Rig.load(CalibrationStore(Path(folder) / "synthetic-only").current)
    trials = []
    for level in (5.8, 17.3, 35.5, 53.7, 69.1, 83.7, 99.1, 114.6, 119.8):
        errors = []
        for name, key in zip(LASERS, ("A", "B")):
            xy = np.asarray(cfg[key][:2])
            xy = xy / np.linalg.norm(xy)
            s = np.linspace(-45, 45, 801)
            world = np.column_stack([s[:, None] * xy, np.full(len(s), level)])
            cam = (world - pupil) @ R.T
            uv = cv2.projectPoints(
                cam, np.zeros(3), np.zeros(3), intrinsics.camera_matrix, intrinsics.dist_coeffs
            )[0].reshape(-1, 2)
            q = triangulate_laser_points(uv, rig.camera, rig.planes[name], **rig.triangulation)
            if q.rejected_count:
                raise ValueError("A synthetic ray failed the incidence guard")
            recovered = (q.points_3d_mm - rig.axis.c) @ rig.axis.basis().T
            errors.append(recovered - world)
        diff = np.concatenate(errors)
        z = diff[:, 2]
        trials.append(
            dict(
                height_mm=level,
                points=len(z),
                height_rms_mm=float(np.sqrt(np.mean(z * z))),
                height_max_abs_mm=float(abs(z).max()),
                xyz_rms_mm=float(np.sqrt(np.mean(np.sum(diff * diff, 1)))),
                channel_means_mm=[float(p[:, 2].mean()) for p in errors],
            )
        )
    return dict(
        synthetic=True,
        hardware=False,
        noise_free_validation_rays=True,
        plane_rmse_mm=[rig.planes[name].rmse_mm for name in LASERS],
        holdout_mm={name: rig.planes[name].held_out_rmse_mm for name in LASERS},
        axis_center_error_mm=float(np.linalg.norm(rig.axis.c - truth_axis.c)),
        platform_rmse_mm=rig.axis.platform_rmse_mm,
        axis_angular_error_deg=float(
            np.rad2deg(np.arccos(np.clip(truth_axis.n @ rig.axis.n, -1.0, 1.0)))
        ),
        axis_radial_rmse_mm=rig.axis.radial_rmse_mm,
        overall_z_rms_mm=float(np.sqrt(np.mean([trial["height_rms_mm"] ** 2 for trial in trials]))),
        overall_xyz_rms_mm=float(np.sqrt(np.mean([trial["xyz_rms_mm"] ** 2 for trial in trials]))),
        trials=trials,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument(
        "--existing-fixture",
        type=Path,
        help="Existing synthetic-only fixture from verify_image_scan",
    )
    args = cli.parse_args()
    if args.out.exists():
        cli.error("Use a new JSON path")
    if args.existing_fixture:
        report = check(args.existing_fixture)
    else:
        with tempfile.TemporaryDirectory(prefix="e3_depth_") as folder:
            prepare(Path(folder), prepare_only=True)
            report = check(folder)
    write_json(args.out, report)
    print("RMS z / xyz (mm)", report["overall_z_rms_mm"], report["overall_xyz_rms_mm"])


if __name__ == "__main__":
    main()
