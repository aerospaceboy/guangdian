"""Capture a multi-exposure lossless bracket (laser_on or laser_off) with identical camera settings."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.camera.hik_camera import HikCamera
from opto3d.utils.config_loader import load_yaml_config, resolve_project_path
from opto3d.utils.image_io import save_lossless_image


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture lossless multi-exposure bracket from Hikrobot camera.")
    parser.add_argument("--tag", required=True, help="Tag prefix, e.g. laser_on or laser_off.")
    parser.add_argument(
        "--exposures",
        nargs="+",
        type=float,
        default=[2000.0, 5000.0, 10000.0, 20000.0],
        help="Exposure times in microseconds.",
    )
    parser.add_argument("--gain", type=float, default=0.0, help="Fixed gain in dB.")
    parser.add_argument("--camera-config", default="config/camera_default.yaml")
    args = parser.parse_args()

    cfg = load_yaml_config(args.camera_config)
    cam_cfg = cfg["camera"]
    sdk_cfg = cfg.get("sdk", {})
    out_dir = resolve_project_path(cfg.get("capture", {}).get("output_dir", "data/raw"))

    with HikCamera(
        mv_import_dir=sdk_cfg.get("mv_import_dir") or None,
        bayer_cvt_quality=int(sdk_cfg.get("bayer_cvt_quality", 1)),
    ) as cam:
        dev = cam.open(device_index=int(cam_cfg.get("device_index", 0)))
        cam.configure_from_dict(cam_cfg)
        cam.set_gain(args.gain)
        cam.start_grabbing()

        print(f"Capturing bracket tag='{args.tag}' on {dev.model_name} (SN={dev.serial_number}), Gain={args.gain:.2f} dB")
        for exp_us in args.exposures:
            actual_exp = cam.set_exposure_time(exp_us)
            frame = None
            for _ in range(4):
                frame = cam.grab_frame(timeout_ms=1000)
            assert frame is not None, f"Grab failed at {exp_us} us"

            bgr = frame.image_bgr
            r = bgr[:, :, 2].astype(np.float32)
            g = bgr[:, :, 1].astype(np.float32)
            b = bgr[:, :, 0].astype(np.float32)
            red_dom = np.clip(r - 0.9 * np.maximum(g, b), 0.0, 255.0)
            r_sat_count = int(np.sum(r >= 250))
            red_strong_count = int(np.sum(red_dom >= 40.0))

            out_path = out_dir / f"{args.tag}_{int(round(exp_us))}us.png"
            save_lossless_image(
                bgr,
                out_path,
                metadata={
                    "tag": args.tag,
                    "camera_model": dev.model_name,
                    "serial_number": dev.serial_number,
                    "exposure_time_us": actual_exp,
                    "gain_db": frame.gain_db,
                    "frame_num": frame.frame_num,
                    "r_saturated_pixels_ge250": r_sat_count,
                    "red_dom_pixels_ge40": red_strong_count,
                },
            )
            print(
                f"  Exp={actual_exp:7.1f} us -> {out_path.name:<28} | "
                f"MeanGray={float(bgr.mean()):5.1f} | R_max={int(r.max()):3d} | "
                f"R>=250 px={r_sat_count:6d} | RedDom>=40 px={red_strong_count:6d} | RedDom_max={float(red_dom.max()):5.1f}"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
