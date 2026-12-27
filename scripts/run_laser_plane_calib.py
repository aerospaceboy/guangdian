"""Stage 2 laser light-plane calibration CLI script (supports dual lasers via --laser-id)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.calibration.camera_calib import load_camera_calibration
from opto3d.calibration.laser_plane_calib import (
    calibrate_laser_plane_from_observations,
    extract_board_laser_points_3d,
    save_laser_plane_calibration,
)
from opto3d.calibration.target_detector import TargetSpec
from opto3d.laser.extractor import LaserExtractionConfig
from opto3d.utils.config_loader import load_yaml_config, resolve_project_path
from opto3d.utils.image_io import load_image
from opto3d.utils.logging_setup import setup_logging


def _discover_pairs(pairs_dir: Path) -> list[tuple[str, Path, Path]]:
    pairs: list[tuple[str, Path, Path]] = []
    for off_path in sorted(pairs_dir.glob("*_off.png")) + sorted(pairs_dir.glob("*_off.bmp")):
        stem_base = off_path.stem[:-4]  # strip "_off"
        on_png = off_path.with_name(f"{stem_base}_on.png")
        on_bmp = off_path.with_name(f"{stem_base}_on.bmp")
        on_path = on_png if on_png.exists() else (on_bmp if on_bmp.exists() else None)
        if on_path is not None:
            pairs.append((stem_base, off_path, on_path))
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run Stage 2 laser light-plane calibration from OFF/ON target pairs."
    )
    parser.add_argument("--calib-config", default="config/calib_stage2.yaml")
    parser.add_argument("--laser-config", default="config/laser_stage1.yaml")
    parser.add_argument("--camera-calib", default=None, help="Path to calib_camera.yaml.")
    parser.add_argument(
        "--laser-id", default=None, help="Laser identifier, e.g. laser_a or laser_b."
    )
    parser.add_argument(
        "--pairs-dir",
        default=None,
        help="Directory containing pose_*_off.png and pose_*_on.png.",
    )
    parser.add_argument("--output", default=None, help="Output laser plane YAML path.")
    args = parser.parse_args()

    logger = setup_logging("stage2_laser_plane_calib")
    cfg = load_yaml_config(args.calib_config)
    laser_cfg = LaserExtractionConfig.from_dict(load_yaml_config(args.laser_config))
    spec = TargetSpec.from_dict(cfg)
    lp_cfg = cfg["laser_plane_calibration"]

    laser_id = args.laser_id or str(lp_cfg.get("laser_id", "laser_a"))
    cam_calib_path = resolve_project_path(
        args.camera_calib or cfg["camera_calibration"]["output_yaml"]
    )
    pairs_dir = resolve_project_path(args.pairs_dir or f"data/calibration/{laser_id}")
    output_yaml = resolve_project_path(args.output or f"config/calib_{laser_id}.yaml")

    cam_calib = load_camera_calibration(cam_calib_path)
    pairs = _discover_pairs(pairs_dir)
    if not pairs:
        logger.error("No *_off / *_on calibration pairs found in %s", pairs_dir)
        return 1

    observations = []
    for pose_name, off_path, on_path in pairs:
        try:
            obs = extract_board_laser_points_3d(
                pose_name=pose_name,
                laser_off_bgr=load_image(off_path),
                laser_on_bgr=load_image(on_path),
                target_spec=spec,
                cam_calib=cam_calib,
                laser_cfg=laser_cfg,
                board_inner_margin_px=float(lp_cfg.get("board_inner_margin_px", 8.0)),
                max_pnp_reproj_error_px=float(lp_cfg.get("max_pnp_reproj_error_px", 0.40)),
            )
            observations.append(obs)
            logger.info(
                "[OK] %s | PnP=%.3f px | in-board 3D pts=%d (raw 2D=%d)",
                pose_name,
                obs.pnp_reproj_error_px,
                len(obs.in_board_points_3d_mm),
                obs.raw_laser_points_count,
            )
        except Exception as exc:
            logger.warning("[SKIP] %s: %s", pose_name, exc)

    limits = dict(
        min_poses=int(lp_cfg.get("min_poses", 5)),
        min_inlier_ratio=float(lp_cfg.get("min_inlier_ratio", 0.90)),
        target_plane_rmse_mm=float(lp_cfg.get("target_plane_rmse_mm", 0.10)),
    )
    try:
        plane_cal = calibrate_laser_plane_from_observations(
            laser_id=laser_id,
            observations=observations,
            inlier_threshold_mm=float(lp_cfg.get("ransac_inlier_threshold_mm", 0.25)),
            ransac_iterations=int(lp_cfg.get("ransac_iterations", 800)),
            **limits,
        )
        saved = save_laser_plane_calibration(plane_cal, output_yaml, **limits)
    except (ValueError, RuntimeError) as exc:
        logger.error("Laser calibration rejected, existing YAML unchanged: %s", exc)
        return 2
    a, b, c, d = plane_cal.abcd

    print("\n" + "=" * 72)
    print(f"Stage 2 Laser Plane Calibration Result ({laser_id})")
    print("=" * 72)
    print(f"Poses Used        : {plane_cal.pose_count} / {len(pairs)}")
    if plane_cal.held_out_rmse_mm:
        print(
            f"Max held-out RMS  : {max(plane_cal.held_out_rmse_mm.values()):.5f} mm (90% trimmed support)"
        )
    print(
        f"Points (Inliers)  : {plane_cal.inlier_count} / {plane_cal.total_points} ({100.0 * plane_cal.inlier_count / max(plane_cal.total_points, 1):.1f}%)"
    )
    print(f"Plane (mm)        : {a:+.6f}*X {b:+.6f}*Y {c:+.6f}*Z {d:+.4f} = 0")
    print(
        f"Orthogonal RMSE   : {plane_cal.rmse_mm:.4f} mm  (target < {lp_cfg.get('target_plane_rmse_mm', 0.10)} mm)"
    )
    print(f"P95 / Max Inlier  : {plane_cal.p95_mm:.4f} mm / {plane_cal.max_inlier_mm:.4f} mm")
    print(
        f"Per-Pose RMSE(mm) : { {k: round(v, 4) for k, v in plane_cal.per_pose_rmse_mm.items()} }"
    )
    print(f"Saved YAML        : {saved}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
