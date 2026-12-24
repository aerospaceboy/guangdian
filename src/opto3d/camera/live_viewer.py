"""Stage 1 minimal interactive live camera viewer, parameter adjuster, and lossless saver."""

from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from opto3d.camera.hik_camera import CapturedFrame, HikCamera
from opto3d.laser.extractor import LaserExtractionConfig, extract_laser_centerline, render_debug_panel
from opto3d.utils.config_loader import load_yaml_config, resolve_project_path
from opto3d.utils.image_io import save_lossless_image

WINDOW_NAME = "Opto3D Stage1 - Hikrobot Live View"
DEBUG_WINDOW_NAME = "Opto3D Stage1 - Laser Diff Debug"


def _draw_hud(
    image_bgr: np.ndarray,
    model_name: str,
    frame: CapturedFrame,
    fps: float,
    save_fmt: str,
    has_on: bool,
    has_off: bool,
) -> np.ndarray:
    canvas = image_bgr.copy()
    lines = [
        f"{model_name} | {frame.width}x{frame.height} | FPS: {fps:.1f} | Frame #{frame.frame_num}",
        f"Exposure: {frame.exposure_time_us:.0f} us (+/-) | Gain: {frame.gain_db:.1f} dB ([/]) | Save: {save_fmt.upper()}",
        f"Keys: [P] PNG | [B] BMP | [1] Laser ON ({'OK' if has_on else '-'}) | [0] Laser OFF ({'OK' if has_off else '-'}) | [D] Diff | [Q] Quit",
    ]
    y = 28
    for text in lines:
        cv2.putText(canvas, text, (14, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(canvas, text, (14, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 180), 1, cv2.LINE_AA)
        y += 28
    return canvas


def run_live_viewer(
    camera_config_path: str | Path = "config/camera_default.yaml",
    laser_config_path: str | Path = "config/laser_stage1.yaml",
    device_index: int | None = None,
    serial_number: str | None = None,
    logger: logging.Logger | None = None,
) -> None:
    """Launch the Stage 1 live camera preview with real-time exposure/gain control and saving."""
    log = logger or logging.getLogger("opto3d.live_viewer")
    cfg = load_yaml_config(camera_config_path)
    laser_cfg_raw = load_yaml_config(laser_config_path)
    laser_cfg = LaserExtractionConfig.from_dict(laser_cfg_raw)

    sdk_cfg = cfg.get("sdk", {})
    cam_cfg = cfg.get("camera", {})
    cap_cfg = cfg.get("capture", {})

    mv_dir = sdk_cfg.get("mv_import_dir") or None
    bayer_quality = int(sdk_cfg.get("bayer_cvt_quality", 1))
    target_idx = int(cam_cfg.get("device_index", 0)) if device_index is None else int(device_index)
    out_dir = resolve_project_path(cap_cfg.get("output_dir", "data/raw"))
    results_dir = resolve_project_path(laser_cfg_raw.get("output", {}).get("results_dir", "data/results"))
    save_meta = bool(cap_cfg.get("save_metadata_json", True))
    display_scale = float(cap_cfg.get("display_scale", 0.75))
    timeout_ms = int(cam_cfg.get("grab_timeout_ms", 1000))
    exp_step = float(cam_cfg.get("exposure_step_us", 1000.0))
    gain_step = float(cam_cfg.get("gain_step_db", 1.0))

    with HikCamera(mv_import_dir=mv_dir, bayer_cvt_quality=bayer_quality) as cam:
        dev = cam.open(device_index=target_idx, serial_number=serial_number)
        log.info("Connected camera: %s (SN=%s, transport=%s)", dev.model_name, dev.serial_number, dev.transport)
        cam.configure_from_dict(cam_cfg)
        width, height = cam.get_resolution()
        exp_range = cam.get_exposure_time()
        gain_range = cam.get_gain()
        log.info(
            "Resolution: %dx%d | Exposure: %.1f us [%.1f, %.1f] | Gain: %.2f dB [%.2f, %.2f]",
            width,
            height,
            exp_range.current,
            exp_range.minimum,
            exp_range.maximum,
            gain_range.current,
            gain_range.minimum,
            gain_range.maximum,
        )

        cam.start_grabbing()

        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        max_exp_slider = int(min(cam_cfg.get("exposure_max_us", 200000.0), exp_range.maximum))
        max_gain_slider = int(round(min(cam_cfg.get("gain_max_db", 15.0), gain_range.maximum) * 10))
        pending: dict[str, float | None] = {"exposure_us": None, "gain_db": None}

        def on_exposure_trackbar(val: int) -> None:
            pending["exposure_us"] = float(max(val, int(exp_range.minimum)))

        def on_gain_trackbar(val: int) -> None:
            pending["gain_db"] = float(val) / 10.0

        cv2.createTrackbar("Exposure(us)", WINDOW_NAME, int(exp_range.current), max_exp_slider, on_exposure_trackbar)
        cv2.createTrackbar("Gain(0.1dB)", WINDOW_NAME, int(round(gain_range.current * 10)), max_gain_slider, on_gain_trackbar)

        last_fps_t = time.perf_counter()
        fps_frames = 0
        fps = 0.0
        laser_on_frame: CapturedFrame | None = None
        laser_off_frame: CapturedFrame | None = None
        save_fmt = str(cap_cfg.get("default_format", "png")).lower()

        try:
            while True:
                if pending["exposure_us"] is not None:
                    new_exp = cam.set_exposure_time(pending["exposure_us"])
                    pending["exposure_us"] = None
                    log.info("Updated ExposureTime -> %.1f us", new_exp)

                if pending["gain_db"] is not None:
                    new_gain = cam.set_gain(pending["gain_db"])
                    pending["gain_db"] = None
                    log.info("Updated Gain -> %.2f dB", new_gain)

                frame = cam.grab_frame(timeout_ms=timeout_ms)
                if frame is None:
                    log.warning("Frame timeout (%d ms).", timeout_ms)
                    continue

                fps_frames += 1
                now = time.perf_counter()
                dt = now - last_fps_t
                if dt >= 0.5:
                    fps = fps_frames / dt
                    fps_frames = 0
                    last_fps_t = now

                hud = _draw_hud(
                    frame.image_bgr,
                    dev.model_name,
                    frame,
                    fps,
                    save_fmt,
                    laser_on_frame is not None,
                    laser_off_frame is not None,
                )
                if 0.1 < display_scale < 1.0:
                    shown = cv2.resize(hud, None, fx=display_scale, fy=display_scale, interpolation=cv2.INTER_AREA)
                else:
                    shown = hud

                cv2.imshow(WINDOW_NAME, shown)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break

                if key in (ord("p"), ord("b")):
                    ext = "png" if key == ord("p") else "bmp"
                    save_fmt = ext
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
                    path = out_dir / f"capture_{ts}.{ext}"
                    meta = _build_metadata(dev, frame, tag="single") if save_meta else None
                    save_lossless_image(frame.image_bgr, path, metadata=meta)
                    log.info("Saved lossless %s -> %s", ext.upper(), path)

                elif key == ord("1"):
                    laser_on_frame = frame
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    path = out_dir / f"laser_on_{ts}.{save_fmt}"
                    meta = _build_metadata(dev, frame, tag="laser_on") if save_meta else None
                    save_lossless_image(frame.image_bgr, path, metadata=meta)
                    log.info("Captured LASER ON frame -> %s", path)

                elif key == ord("0"):
                    laser_off_frame = frame
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    path = out_dir / f"laser_off_{ts}.{save_fmt}"
                    meta = _build_metadata(dev, frame, tag="laser_off") if save_meta else None
                    save_lossless_image(frame.image_bgr, path, metadata=meta)
                    log.info("Captured LASER OFF frame -> %s", path)

                elif key == ord("d"):
                    if laser_on_frame is None or laser_off_frame is None:
                        log.warning("Press [1] (Laser ON) and [0] (Laser OFF) before running differential debug [D].")
                    else:
                        result = extract_laser_centerline(
                            laser_on_bgr=laser_on_frame.image_bgr,
                            laser_off_bgr=laser_off_frame.image_bgr,
                            config=laser_cfg,
                        )
                        panel = render_debug_panel(laser_on_frame.image_bgr, result)
                        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                        out_panel = results_dir / f"live_diff_debug_{ts}.png"
                        save_lossless_image(panel, out_panel)
                        log.info(
                            "Laser diff extracted %d subpixel points (thresh=%.1f) -> %s",
                            len(result.points_xy),
                            result.threshold_used,
                            out_panel,
                        )
                        cv2.namedWindow(DEBUG_WINDOW_NAME, cv2.WINDOW_NORMAL)
                        cv2.imshow(DEBUG_WINDOW_NAME, panel)

                elif key in (ord("+"), ord("=")):
                    updated = cam.set_exposure_time(frame.exposure_time_us + exp_step)
                    cv2.setTrackbarPos("Exposure(us)", WINDOW_NAME, int(min(updated, max_exp_slider)))
                    log.info("ExposureTime -> %.1f us", updated)

                elif key in (ord("-"), ord("_")):
                    updated = cam.set_exposure_time(frame.exposure_time_us - exp_step)
                    cv2.setTrackbarPos("Exposure(us)", WINDOW_NAME, int(min(updated, max_exp_slider)))
                    log.info("ExposureTime -> %.1f us", updated)

                elif key == ord("]"):
                    updated = cam.set_gain(frame.gain_db + gain_step)
                    cv2.setTrackbarPos("Gain(0.1dB)", WINDOW_NAME, int(round(min(updated * 10, max_gain_slider))))
                    log.info("Gain -> %.2f dB", updated)

                elif key == ord("["):
                    updated = cam.set_gain(frame.gain_db - gain_step)
                    cv2.setTrackbarPos("Gain(0.1dB)", WINDOW_NAME, int(round(min(updated * 10, max_gain_slider))))
                    log.info("Gain -> %.2f dB", updated)
        finally:
            cv2.destroyAllWindows()


def _build_metadata(dev: Any, frame: CapturedFrame, tag: str) -> dict[str, Any]:
    return {
        "tag": tag,
        "camera_model": dev.model_name,
        "serial_number": dev.serial_number,
        "transport": dev.transport,
        "frame_num": frame.frame_num,
        "pixel_type_hex": f"0x{frame.pixel_type:08X}",
        "exposure_time_us": frame.exposure_time_us,
        "gain_db": frame.gain_db,
        "host_timestamp": frame.host_timestamp,
    }
