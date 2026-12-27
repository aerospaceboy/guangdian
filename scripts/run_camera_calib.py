"""Stage 2 Zhang camera intrinsic calibration CLI script."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.calibration.camera_calib import calibrate_camera_from_detections, save_camera_calibration
from opto3d.scanning.calibrations import validate_camera
from opto3d.calibration.target_detector import TargetSpec, detect_calibration_target, draw_target_detection
from opto3d.utils.config_loader import load_yaml_config, resolve_project_path
from opto3d.utils.image_io import load_image, save_lossless_image
from opto3d.utils.logging_setup import setup_logging


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Zhang camera calibration on captured target images.")
    parser.add_argument("--config", default="config/calib_stage2.yaml")
    parser.add_argument("--images-dir", default=None, help="Override calibration images directory.")
    parser.add_argument("--output", default=None, help="Override output YAML path.")
    parser.add_argument("--save-overlays", action="store_true", help="Save corner overlay PNGs for review.")
    args = parser.parse_args()

    logger = setup_logging("stage2_camera_calib")
    cfg = load_yaml_config(args.config)
    spec = TargetSpec.from_dict(cfg)
    cam_cal_cfg = cfg["camera_calibration"]
    pixel_pitch_um = float(cfg.get("sensor", {}).get("pixel_pitch_um", 3.45))

    images_dir = resolve_project_path(args.images_dir or cam_cal_cfg["images_dir"])
    output_yaml = resolve_project_path(args.output or cam_cal_cfg["output_yaml"])
    overlay_dir = resolve_project_path("data/results/stage2/camera_calib_overlays")

    image_paths = sorted(list(images_dir.glob("*.png")) + list(images_dir.glob("*.bmp")))
    if not image_paths:
        logger.error("No PNG/BMP images found in %s", images_dir)
        return 1

    names: list[str] = []
    obj_list = []
    img_list = []
    img_size: tuple[int, int] | None = None

    for path in image_paths:
        bgr = load_image(path)
        h, w = bgr.shape[:2]
        if img_size is None:
            img_size = (w, h)
        elif img_size != (w, h):
            logger.warning("Skipping %s due to mismatched resolution %dx%d != %dx%d", path.name, w, h, *img_size)
            continue

        det = detect_calibration_target(bgr, spec)
        if not det.found:
            logger.warning("[SKIP] Target not found in %s (sharpness=%.1f)", path.name, det.sharpness_laplacian)
            continue

        names.append(path.name)
        obj_list.append(det.object_points_mm)
        img_list.append(det.corners_px)
        logger.info("[OK]   %s | sharpness=%.1f", path.name, det.sharpness_laplacian)

        if args.save_overlays:
            save_lossless_image(draw_target_detection(bgr, det, spec), overlay_dir / f"{path.stem}_corners.png")

    min_imgs = int(cam_cal_cfg.get("min_images", 12))
    if len(names) < max(3,min_imgs) or img_size is None:
        logger.error("Insufficient valid target detections (%d < %d). Existing calibration unchanged.", len(names),max(3,min_imgs))
        return 2

    report = calibrate_camera_from_detections(
        image_names=names,
        object_points_list=obj_list,
        image_points_list=img_list,
        image_size=img_size,
        pixel_pitch_um=pixel_pitch_um,
        use_rational_model=bool(cam_cal_cfg.get("use_rational_model", False)),
        outlier_threshold_px=float(cam_cal_cfg.get("max_reproj_error_px", 0.25)),
    )
    cal = report.calibration
    try:
        validate_camera(cal,float(cam_cal_cfg.get("target_rms_error_px",.20)))
    except ValueError as e:
        logger.error("Calibration rejected. Existing calibration unchanged. %s",e)
        return 2
    saved = save_camera_calibration(cal, output_yaml)
    hfov, vfov = cal.fov_hv_deg
    wd_200 = cal.recommended_working_distance_mm(200.0)

    print("\n" + "=" * 72)
    print("Stage 2 Camera Intrinsic Calibration Result")
    print("=" * 72)
    print(f"Valid Images      : {len(names)} / {len(image_paths)}")
    print(f"Resolution        : {cal.image_width} x {cal.image_height}")
    print(f"RMS Reproj Error  : {cal.rms_reproj_error_px:.4f} px  (target < {cam_cal_cfg.get('target_rms_error_px', 0.20)} px)")
    print(f"fx, fy (px)       : {cal.fx:.2f}, {cal.fy:.2f}")
    print(f"cx, cy (px)       : {cal.cx:.2f}, {cal.cy:.2f}")
    print(f"Distortion Coeffs : {[round(float(x), 6) for x in cal.dist_coeffs.reshape(-1)]}")
    print(f"Est. Lens Focal   : {cal.estimated_focal_mm:.2f} mm (IMX273 pixel pitch = {pixel_pitch_um} um)")
    print(f"Field of View     : H={hfov:.2f} deg, V={vfov:.2f} deg")
    print(f"Min WD (200mm obj): {wd_200:.1f} mm (to fit 200 mm height inside 78% of VFOV)")
    print(f"Saved YAML        : {saved}")
    if report.flagged_outliers:
        print(f"[WARN] High-error images (> {cam_cal_cfg.get('max_reproj_error_px', 0.25)} px): {report.flagged_outliers}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
