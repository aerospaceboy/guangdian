"""Stage 2 interactive Hikrobot camera capture tool for camera & laser-plane calibration.

Modes:
  --mode camera      : Live target lock + corner coverage overlay; press [Space] to save PNG.
  --mode laser_plane : Per-pose paired capture: [0] Laser OFF (verifies target lock) -> [1] Laser ON -> auto-saves pair.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.calibration.target_detector import (
    TargetSpec,
    detect_calibration_target,
    draw_target_detection,
    filter_points_inside_target,
)
from opto3d.camera.hik_camera import HikCamera
from opto3d.laser.extractor import LaserExtractionConfig, extract_laser_centerline
from opto3d.utils.config_loader import load_yaml_config, resolve_project_path
from opto3d.utils.image_io import save_lossless_image
from opto3d.utils.logging_setup import setup_logging


def _next_index(out_dir: Path, prefix: str) -> int:
    existing = sorted(out_dir.glob(f"{prefix}_*.png"))
    if not existing:
        return 1
    nums: list[int] = []
    for p in existing:
        parts = p.stem.split("_")
        for token in parts:
            if token.isdigit():
                nums.append(int(token))
    return (max(nums) + 1) if nums else (len(existing) + 1)


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 2 live calibration capture with MV-CS016-10UC.")
    parser.add_argument("--mode", choices=["camera", "laser_plane"], required=True)
    parser.add_argument("--camera-config", default="config/camera_default.yaml")
    parser.add_argument("--calib-config", default="config/calib_stage2.yaml")
    parser.add_argument("--laser-config", default="config/laser_stage1.yaml")
    parser.add_argument("--laser-id", default="laser_a", help="Laser identifier for laser_plane mode.")
    parser.add_argument("--exposure-us", type=float, default=None, help="Override initial exposure (us).")
    args = parser.parse_args()

    logger = setup_logging(f"stage2_capture_{args.mode}")
    cam_cfg_all = load_yaml_config(args.camera_config)
    calib_cfg = load_yaml_config(args.calib_config)
    laser_cfg = LaserExtractionConfig.from_dict(load_yaml_config(args.laser_config))
    target_spec = TargetSpec.from_dict(calib_cfg)

    cam_cfg = dict(cam_cfg_all["camera"])
    if args.exposure_us is not None:
        cam_cfg["exposure_time_us"] = float(args.exposure_us)
    elif args.mode == "camera":
        # Brighter default exposure for crisp chessboard corners under room light
        cam_cfg["exposure_time_us"] = max(float(cam_cfg.get("exposure_time_us", 10000.0)), 15000.0)
    else:
        # Laser-plane calibration: low exposure prevents red stripe flat-top saturation
        cam_cfg["exposure_time_us"] = 3000.0

    if args.mode == "camera":
        out_dir = resolve_project_path(calib_cfg["camera_calibration"]["images_dir"])
    else:
        out_dir = resolve_project_path(f"data/calibration/{args.laser_id}")
    out_dir.mkdir(parents=True, exist_ok=True)

    win = f"Opto3D Stage2 Capture ({args.mode})"
    saved_corners: list[np.ndarray] = []
    pose_idx = _next_index(out_dir, "cam" if args.mode == "camera" else "pose")
    pending_off_bgr: np.ndarray | None = None
    pending_off_det = None

    with HikCamera(
        mv_import_dir=cam_cfg_all.get("sdk", {}).get("mv_import_dir") or None,
        bayer_cvt_quality=int(cam_cfg_all.get("sdk", {}).get("bayer_cvt_quality", 1)),
    ) as cam:
        dev = cam.open(device_index=int(cam_cfg.get("device_index", 0)))
        cam.configure_from_dict(cam_cfg)
        cam.start_grabbing()
        logger.info("Opened %s (SN=%s) | Target=%s | Output=%s", dev.model_name, dev.serial_number, target_spec, out_dir)

        cv2.namedWindow(win, cv2.WINDOW_NORMAL)
        display_scale = float(cam_cfg_all.get("capture", {}).get("display_scale", 0.75))
        exp_step = float(cam_cfg.get("exposure_step_us", 1000.0))

        try:
            while True:
                frame = cam.grab_frame(timeout_ms=1000)
                if frame is None:
                    continue

                det = detect_calibration_target(frame.image_bgr, target_spec)
                vis = draw_target_detection(frame.image_bgr, det, target_spec)

                # Draw accumulated corner coverage dots in camera mode so user covers all 4 image corners
                for pts in saved_corners:
                    for x, y in pts.reshape(-1, 2)[::4]:
                        cv2.circle(vis, (int(x), int(y)), 3, (255, 180, 0), -1)

                if args.mode == "camera":
                    tip = f"Saved: {pose_idx - 1} | Exp={frame.exposure_time_us:.0f}us (+/-) | [SPACE] Save if LOCKED | [Q] Quit"
                else:
                    off_state = "READY" if pending_off_bgr is not None else "NONE"
                    tip = (
                        f"Pose #{pose_idx:03d} | OFF={off_state} | Exp={frame.exposure_time_us:.0f}us (+/-) "
                        f"| [0] Grab OFF -> [1] Grab ON & Save Pair | [Q] Quit"
                    )
                cv2.putText(vis, tip, (14, 66), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 4, cv2.LINE_AA)
                cv2.putText(vis, tip, (14, 66), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 0), 2, cv2.LINE_AA)

                shown = cv2.resize(vis, None, fx=display_scale, fy=display_scale, interpolation=cv2.INTER_AREA)
                cv2.imshow(win, shown)

                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key in (ord("+"), ord("=")):
                    cam.set_exposure_time(frame.exposure_time_us + exp_step)
                elif key in (ord("-"), ord("_")):
                    cam.set_exposure_time(max(100.0, frame.exposure_time_us - exp_step))
                elif args.mode == "camera" and key == ord(" "):
                    if not det.found:
                        logger.warning("Target NOT locked; hold steady and ensure all corners are inside frame.")
                        continue
                    out_path = out_dir / f"cam_{pose_idx:03d}.png"
                    save_lossless_image(
                        frame.image_bgr,
                        out_path,
                        metadata={
                            "mode": "camera_calibration",
                            "exposure_time_us": frame.exposure_time_us,
                            "gain_db": frame.gain_db,
                            "sharpness_laplacian": det.sharpness_laplacian,
                        },
                    )
                    saved_corners.append(det.corners_px)
                    logger.info("Saved %s (sharpness=%.1f)", out_path.name, det.sharpness_laplacian)
                    pose_idx += 1
                elif args.mode == "laser_plane" and key == ord("0"):
                    if not det.found:
                        logger.warning("Target NOT locked on Laser OFF frame; adjust lighting/exposure so board is visible.")
                        continue
                    pending_off_bgr = frame.image_bgr.copy()
                    pending_off_det = det
                    logger.info("Pose #%03d Laser-OFF locked (sharpness=%.1f). Now turn laser ON without moving board and press [1].", pose_idx, det.sharpness_laplacian)
                elif args.mode == "laser_plane" and key == ord("1"):
                    if pending_off_bgr is None or pending_off_det is None:
                        logger.warning("Press [0] to capture Laser-OFF frame first!")
                        continue
                    res = extract_laser_centerline(frame.image_bgr, pending_off_bgr, laser_cfg)
                    in_mask = filter_points_inside_target(
                        res.points_xy,
                        pending_off_det.hull_px,
                        inner_margin_px=float(calib_cfg["laser_plane_calibration"]["board_inner_margin_px"]),
                    )
                    in_count = int(np.count_nonzero(in_mask))
                    if in_count < 20:
                        logger.warning("Only %d laser points detected inside board! Check laser aim/exposure.", in_count)
                        continue
                    off_path = out_dir / f"pose_{pose_idx:03d}_off.png"
                    on_path = out_dir / f"pose_{pose_idx:03d}_on.png"
                    meta = {
                        "mode": "laser_plane_calibration",
                        "laser_id": args.laser_id,
                        "pose_index": pose_idx,
                        "exposure_time_us": frame.exposure_time_us,
                        "gain_db": frame.gain_db,
                        "in_board_laser_points": in_count,
                    }
                    save_lossless_image(pending_off_bgr, off_path, metadata={**meta, "state": "off"})
                    save_lossless_image(frame.image_bgr, on_path, metadata={**meta, "state": "on"})
                    logger.info("Saved pose #%03d pair (%d in-board laser pts) -> %s / %s", pose_idx, in_count, off_path.name, on_path.name)
                    pending_off_bgr = None
                    pending_off_det = None
                    pose_idx += 1
        finally:
            cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
