"""Offline profile reconstruction and three-way volume comparison. No hardware I/O."""

import argparse
from dataclasses import asdict
import csv
import json
from pathlib import Path
import sys
from time import perf_counter
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.calibration.axis_calib import AxisCalibration, calibrate_axis
from opto3d.calibration.camera_calib import load_camera_calibration
from opto3d.calibration.laser_plane_calib import load_laser_plane_calibration
from opto3d.laser.extractor import LaserExtractionConfig, extract_laser_centerline
from opto3d.reconstruction.fusion import Profile
from opto3d.reconstruction.triangulation import triangulate_laser_points
from opto3d.utils.config_loader import load_yaml_config
from opto3d.utils.image_io import load_image
from opto3d.volume import measure_profiles


def read_profiles(manifest):
    """Read angle_deg,laser_id,csv OR angle_deg,laser_id,on,off. Paths relative to manifest."""
    with manifest.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    seen = set()
    for row in rows:
        key = (row["laser_id"], float(row["angle_deg"]) % 360)
        if (
            key in seen
            or not np.isfinite(key[1])
            or key[0] not in ("laser_a", "laser_b")
        ):
            raise ValueError(f"Invalid or duplicate scan {key}")
        seen.add(key)
    for name in ("laser_a", "laser_b"):
        angles = np.array(sorted(angle for laser, angle in seen if laser == name))
        if not len(angles) or np.diff(np.r_[angles, angles[0] + 360]).max() > 1.001:
            raise ValueError(f"{name}: expected one complete revolution, gaps <= 1 deg")
    planes = {}
    cfg = LaserExtractionConfig.from_dict(load_yaml_config("config/laser_stage1.yaml"))
    camera = load_camera_calibration("config/calib_camera.yaml")
    for row in rows:
        laser = row["laser_id"]
        if row.get("csv"):
            path = manifest.parent / row["csv"]
            with path.open(encoding="utf-8-sig") as f:
                if next(csv.reader(f))[:3] != ["x_mm", "y_mm", "z_mm"]:
                    raise ValueError(f"Expected a single-profile CSV: {path}")
                pts = np.loadtxt(f, delimiter=",", usecols=(0, 1, 2), ndmin=2)
        else:
            if laser not in planes:
                plane = load_laser_plane_calibration(f"config/calib_{laser}.yaml")
                if (
                    plane.laser_id != laser
                    or plane.pose_count < 5
                    or plane.rmse_mm > 0.1
                    or plane.inlier_count / max(1, plane.total_points) < 0.9
                ):
                    raise ValueError(f"Unqualified calibration for {laser}")
                planes[laser] = plane
            on, off = [load_image(manifest.parent / row[k]) for k in ("on", "off")]
            if on.shape[:2] != (camera.image_height, camera.image_width):
                raise ValueError("Calibration resolution mismatch")
            ridge = extract_laser_centerline(on, off, cfg)
            pts = triangulate_laser_points(
                ridge.points_xy, camera, planes[laser]
            ).points_3d_mm
        if not len(pts) or not np.isfinite(pts).all():
            raise ValueError(f"Missing or invalid profile {row}")
        yield Profile(float(row["angle_deg"]), laser, pts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument(
        "--fit-axis", type=Path, help="NPZ with angles_deg, tracks_mm and platform_mm"
    )
    inputs.add_argument("--manifest", type=Path)
    inputs.add_argument(
        "--synthetic",
        choices=["A_cylinder", "A_cube", "A_cone", "B_pockets", "C_freeform"],
    )
    parser.add_argument("--axis", type=Path, default=ROOT / "config/calib_axis.yaml")
    parser.add_argument("--output", type=Path, help="Result JSON (stdout if omitted)")
    parser.add_argument(
        "--radius", type=float, default=90.0, help="Measured disk radius in mm"
    )
    parser.add_argument("--pitch", type=float, default=0.2)
    parser.add_argument("--support", type=float, default=0.26)
    args = parser.parse_args()
    start = perf_counter()
    if args.fit_axis:
        with np.load(args.fit_axis, allow_pickle=False) as a:
            axis = calibrate_axis(a["angles_deg"], a["tracks_mm"], a["platform_mm"])
        axis.save(args.axis)
        print(args.axis.read_text("utf8"))
        return
    if args.synthetic:
        from synthetic_scan import scan

        frames, axis = scan(args.synthetic)
        radius = 60.0
    else:
        frames = read_profiles(args.manifest)
        axis = AxisCalibration.load(args.axis)
        radius = args.radius
    measurement = measure_profiles(
        frames,
        axis,
        pitch=args.pitch,
        support=args.support,
        bounds=(-radius, radius, -radius, radius),
        radius=radius,
    )
    report = dict(
        source=args.synthetic or str(args.manifest),
        synthetic=bool(args.synthetic),
        **asdict(measurement),
        elapsed_s=perf_counter() - start,
    )
    if args.synthetic:
        from synthetic_scan import TRUTHS

        report["truth_mm3"] = TRUTHS[args.synthetic]
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf8")
    print(text)


if __name__ == "__main__":
    main()
