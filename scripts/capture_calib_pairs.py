"""Stage 2 interactive Hikrobot camera capture tool for camera & laser-plane calibration.

Uses Tkinter + PIL.ImageTk so it works cleanly even when opencv-python-headless is installed.

Modes:
  --mode camera      : Live target lock + corner coverage overlay; press [Space] or click Save to save PNG.
  --mode laser_plane : Per-pose paired capture: [0] Laser OFF (verifies target lock) -> [1] Laser ON -> auto-saves pair.
"""

from __future__ import annotations

import argparse
import sys
import tkinter as tk
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageTk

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
        cam_cfg["exposure_time_us"] = max(float(cam_cfg.get("exposure_time_us", 10000.0)), 15000.0)
    else:
        cam_cfg["exposure_time_us"] = 3000.0

    if args.mode == "camera":
        out_dir = resolve_project_path(calib_cfg["camera_calibration"]["images_dir"])
    else:
        out_dir = resolve_project_path(f"data/calibration/{args.laser_id}")
    out_dir.mkdir(parents=True, exist_ok=True)

    saved_corners: list[np.ndarray] = []
    state = {
        "pose_idx": _next_index(out_dir, "cam" if args.mode == "camera" else "pose"),
        "pending_off_bgr": None,
        "pending_off_det": None,
        "last_frame": None,
        "last_det": None,
        "running": True,
        "photo": None,
        "exp_us": float(cam_cfg["exposure_time_us"]),
    }

    display_scale = float(cam_cfg_all.get("capture", {}).get("display_scale", 0.72))
    exp_step = float(cam_cfg.get("exposure_step_us", 2000.0))

    with HikCamera(
        mv_import_dir=cam_cfg_all.get("sdk", {}).get("mv_import_dir") or None,
        bayer_cvt_quality=int(cam_cfg_all.get("sdk", {}).get("bayer_cvt_quality", 1)),
    ) as cam:
        dev = cam.open(device_index=int(cam_cfg.get("device_index", 0)))
        cam.configure_from_dict(cam_cfg)
        cam.start_grabbing()
        logger.info("Opened %s (SN=%s) | Target=%s | Output=%s", dev.model_name, dev.serial_number, target_spec, out_dir)

        root = tk.Tk()
        root.title(f"Opto3D 实时标定采图 ({args.mode}) — {dev.model_name} | 11x8 @ {target_spec.square_size_mm:.1f}mm")
        root.configure(bg="#0f172a")

        status_var = tk.StringVar(value="初始化相机中...")
        bar = tk.Frame(root, bg="#1e293b", pady=6, padx=10)
        bar.pack(fill=tk.X)
        tk.Label(bar, textvariable=status_var, fg="#f8fafc", bg="#1e293b", font=("Microsoft YaHei", 11, "bold")).pack(side=tk.LEFT)

        btn_frame = tk.Frame(root, bg="#0f172a", pady=6)
        btn_frame.pack(fill=tk.X)

        def adjust_exp(delta: float):
            new_exp = max(100.0, min(150000.0, state["exp_us"] + delta))
            cam.set_exposure_time(new_exp)
            state["exp_us"] = new_exp

        def save_camera_frame(_event=None):
            frame = state["last_frame"]
            det = state["last_det"]
            if frame is None or det is None or not det.found:
                logger.warning("Target NOT locked; hold steady and ensure all 11x8 corners are inside frame.")
                status_var.set("未锁定棋盘格角点！请保持稳定并让全部 11×8 角点完整入画")
                return
            out_path = out_dir / f"cam_{state['pose_idx']:03d}.png"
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
            state["pose_idx"] += 1

        def grab_laser_off(_event=None):
            frame = state["last_frame"]
            det = state["last_det"]
            if frame is None or det is None or not det.found:
                logger.warning("Target NOT locked on Laser OFF frame.")
                status_var.set("激光关闭帧未锁定角点！请调高曝光或扶稳标定板")
                return
            state["pending_off_bgr"] = frame.image_bgr.copy()
            state["pending_off_det"] = det
            logger.info("Pose #%03d Laser-OFF locked (sharpness=%.1f). Turn laser ON and press [1].", state["pose_idx"], det.sharpness_laplacian)

        def grab_laser_on(_event=None):
            frame = state["last_frame"]
            if frame is None or state["pending_off_bgr"] is None or state["pending_off_det"] is None:
                logger.warning("Press [0] to capture Laser-OFF frame first!")
                return
            res = extract_laser_centerline(frame.image_bgr, state["pending_off_bgr"], laser_cfg)
            in_mask = filter_points_inside_target(
                res.points_xy,
                state["pending_off_det"].hull_px,
                inner_margin_px=float(calib_cfg["laser_plane_calibration"]["board_inner_margin_px"]),
            )
            in_count = int(np.count_nonzero(in_mask))
            if in_count < 20:
                logger.warning("Only %d laser points detected inside board! Check laser aim/exposure.", in_count)
                return
            idx = state["pose_idx"]
            off_path = out_dir / f"pose_{idx:03d}_off.png"
            on_path = out_dir / f"pose_{idx:03d}_on.png"
            meta = {
                "mode": "laser_plane_calibration",
                "laser_id": args.laser_id,
                "pose_index": idx,
                "exposure_time_us": frame.exposure_time_us,
                "gain_db": frame.gain_db,
                "in_board_laser_points": in_count,
            }
            save_lossless_image(state["pending_off_bgr"], off_path, metadata={**meta, "state": "off"})
            save_lossless_image(frame.image_bgr, on_path, metadata={**meta, "state": "on"})
            logger.info("Saved pose #%03d pair (%d in-board laser pts)", idx, in_count)
            state["pending_off_bgr"] = None
            state["pending_off_det"] = None
            state["pose_idx"] += 1

        def quit_app(_event=None):
            state["running"] = False
            root.destroy()

        bstyle = dict(font=("Microsoft YaHei", 10, "bold"), padx=12, pady=5, bd=0, cursor="hand2")
        if args.mode == "camera":
            tk.Button(btn_frame, text="拍摄保存 [空格 Space]", command=save_camera_frame, bg="#10b981", fg="#fff", **bstyle).pack(side=tk.LEFT, padx=8)
        else:
            tk.Button(btn_frame, text="[0] 采激光关帧", command=grab_laser_off, bg="#3b82f6", fg="#fff", **bstyle).pack(side=tk.LEFT, padx=8)
            tk.Button(btn_frame, text="[1] 采激光开并保存", command=grab_laser_on, bg="#10b981", fg="#fff", **bstyle).pack(side=tk.LEFT, padx=8)
        tk.Button(btn_frame, text="曝光 - [ - ]", command=lambda: adjust_exp(-exp_step), bg="#334155", fg="#fff", **bstyle).pack(side=tk.LEFT, padx=6)
        tk.Button(btn_frame, text="曝光 + [ + ]", command=lambda: adjust_exp(+exp_step), bg="#334155", fg="#fff", **bstyle).pack(side=tk.LEFT, padx=6)
        tk.Button(btn_frame, text="完成退出 [Q]", command=quit_app, bg="#ef4444", fg="#fff", **bstyle).pack(side=tk.RIGHT, padx=10)

        img_label = tk.Label(root, bg="#000000")
        img_label.pack(padx=6, pady=4)

        root.bind("<space>", save_camera_frame if args.mode == "camera" else lambda _e: None)
        root.bind("0", grab_laser_off if args.mode == "laser_plane" else lambda _e: None)
        root.bind("1", grab_laser_on if args.mode == "laser_plane" else lambda _e: None)
        root.bind("+", lambda _e: adjust_exp(+exp_step))
        root.bind("=", lambda _e: adjust_exp(+exp_step))
        root.bind("-", lambda _e: adjust_exp(-exp_step))
        root.bind("_", lambda _e: adjust_exp(-exp_step))
        root.bind("q", quit_app)
        root.bind("Q", quit_app)
        root.bind("<Escape>", quit_app)
        root.protocol("WM_DELETE_WINDOW", quit_app)

        def update_loop():
            if not state["running"]:
                return
            frame = cam.grab_frame(timeout_ms=200)
            if frame is not None:
                det = detect_calibration_target(frame.image_bgr, target_spec)
                state["last_frame"] = frame
                state["last_det"] = det
                state["exp_us"] = float(frame.exposure_time_us)

                vis = draw_target_detection(frame.image_bgr, det, target_spec)
                for pts in saved_corners:
                    for x, y in pts.reshape(-1, 2)[::4]:
                        cv2.circle(vis, (int(x), int(y)), 4, (255, 180, 0), -1)

                lock_txt = f"已锁定 88角点 | 清晰度={det.sharpness_laplacian:.0f}" if det.found else f"未锁定角点 | 清晰度={det.sharpness_laplacian:.0f}"
                if args.mode == "camera":
                    status_var.set(f"已拍: {state['pose_idx'] - 1} 张 (建议20-25张) | {lock_txt} | 曝光={frame.exposure_time_us:.0f}us")
                else:
                    off_st = "就绪" if state["pending_off_bgr"] is not None else "待采"
                    status_var.set(f"位姿 #{state['pose_idx']:03d} | 关灯帧:{off_st} | {lock_txt} | 曝光={frame.exposure_time_us:.0f}us")

                shown_bgr = cv2.resize(vis, None, fx=display_scale, fy=display_scale, interpolation=cv2.INTER_AREA)
                shown_rgb = cv2.cvtColor(shown_bgr, cv2.COLOR_BGR2RGB)
                photo = ImageTk.PhotoImage(Image.fromarray(shown_rgb))
                state["photo"] = photo
                img_label.configure(image=photo)

            root.after(20, update_loop)

        root.after(10, update_loop)
        root.mainloop()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
