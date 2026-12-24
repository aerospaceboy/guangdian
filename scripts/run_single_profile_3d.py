"""Stage 2 single-profile 3D laser triangulation CLI script."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.calibration.camera_calib import load_camera_calibration
from opto3d.calibration.laser_plane_calib import load_laser_plane_calibration
from opto3d.laser.extractor import LaserExtractionConfig, extract_laser_centerline, render_debug_panel
from opto3d.reconstruction.triangulation import save_points_3d_csv, save_points_3d_ply, triangulate_laser_points
from opto3d.utils.config_loader import load_yaml_config, resolve_project_path
from opto3d.utils.image_io import load_image, save_lossless_image
from opto3d.utils.logging_setup import setup_logging


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconstruct a single 3D laser profile from an ON/OFF image pair.")
    parser.add_argument("--on", required=True, help="Laser-ON lossless PNG/BMP path.")
    parser.add_argument("--off", default=None, help="Optional Laser-OFF lossless PNG/BMP path.")
    parser.add_argument("--camera-calib", default="config/calib_camera.yaml")
    parser.add_argument("--laser-calib", default="config/calib_laser_a.yaml")
    parser.add_argument("--calib-config", default="config/calib_stage2.yaml")
    parser.add_argument("--laser-config", default="config/laser_stage1.yaml")
    parser.add_argument("--prefix", default=None, help="Output file prefix.")
    args = parser.parse_args()

    logger = setup_logging("stage2_single_profile")
    calib_cfg = load_yaml_config(args.calib_config)
    tri_cfg = calib_cfg.get("triangulation", {})
    laser_cfg = LaserExtractionConfig.from_dict(load_yaml_config(args.laser_config))

    cam_calib = load_camera_calibration(args.camera_calib)
    laser_calib = load_laser_plane_calibration(args.laser_calib)

    on_path = Path(args.on)
    img_on = load_image(on_path)
    img_off = load_image(args.off) if args.off else None

    ext_res = extract_laser_centerline(img_on, img_off, laser_cfg)
    prof = triangulate_laser_points(
        ext_res.points_xy,
        cam_calib,
        laser_calib,
        z_min_mm=float(tri_cfg.get("z_min_mm", 50.0)),
        z_max_mm=float(tri_cfg.get("z_max_mm", 1200.0)),
        min_ray_plane_angle_deg=float(tri_cfg.get("min_ray_plane_angle_deg", 10.0)),
    )

    out_dir = resolve_project_path(tri_cfg.get("output_dir", "data/results/stage2"))
    prefix = args.prefix or f"{on_path.stem}_{laser_calib.laser_id}_3d"
    ply_path = save_points_3d_ply(prof.points_3d_mm, out_dir / f"{prefix}.ply")
    csv_path = save_points_3d_csv(prof.points_3d_mm, out_dir / f"{prefix}.csv", prof.source_pixels_xy)
    panel_path = save_lossless_image(render_debug_panel(img_on, ext_res), out_dir / f"{prefix}_debug.png")

    pts = prof.points_3d_mm
    logger.info("Reconstructed %d 3D points (rejected %d).", len(pts), prof.rejected_count)
    if len(pts) > 0:
        pmin, pmax = pts.min(axis=0), pts.max(axis=0)
        logger.info(
            "3D Span (mm): X=[%.2f, %.2f] | Y=[%.2f, %.2f] | Z=[%.2f, %.2f] | Mean tri-angle=%.1f deg",
            pmin[0], pmax[0], pmin[1], pmax[1], pmin[2], pmax[2], float(np.mean(prof.triangulation_angles_deg)),
        )
    logger.info("Saved PLY -> %s | CSV -> %s | Debug -> %s", ply_path, csv_path, panel_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
