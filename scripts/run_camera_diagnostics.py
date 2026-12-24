"""Stage 1 automated real-hardware diagnostics for Hikrobot MV-CS016-10UC.

Verifies:
1. Full 1440x1080 ROI restoration
2. Exposure linearity sweep (manual ExposureAuto=Off)
3. Gain sweep (manual GainAuto=Off)
4. 60-frame continuous FPS, frame continuity (drop count), and temporal noise std
5. Lossless PNG/BMP capture + metadata JSON
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.camera.hik_camera import HikCamera
from opto3d.utils.config_loader import load_yaml_config, resolve_project_path
from opto3d.utils.image_io import load_image, save_lossless_image


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Stage 1 automated real-hardware camera diagnostics.")
    parser.add_argument("--camera-config", default="config/camera_default.yaml")
    parser.add_argument("--frames", type=int, default=60, help="Number of frames for continuous FPS/stability check.")
    parser.add_argument("--out-name", default="stage1_online_diag", help="Output filename prefix in data/raw/.")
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
        w, h = cam.get_resolution()
        exp_r = cam.get_exposure_time()
        gain_r = cam.get_gain()

        print("=" * 72)
        print(f"Device      : {dev.model_name} (SN={dev.serial_number}, {dev.transport})")
        print(f"Resolution  : {w}x{h}")
        print(f"Exposure    : {exp_r.current:.1f} us  [min={exp_r.minimum:.1f}, max={exp_r.maximum:.1f}]")
        print(f"Gain        : {gain_r.current:.2f} dB [min={gain_r.minimum:.2f}, max={gain_r.maximum:.2f}]")
        print("=" * 72)

        cam.start_grabbing()

        # 1. Exposure sweep
        print("\n[1] Exposure Linearity Sweep (Gain = 0.0 dB)")
        cam.set_gain(0.0)
        best_frame = None
        best_score = -1e9
        for exp_us in (2000.0, 5000.0, 10000.0, 25000.0):
            actual_exp = cam.set_exposure_time(exp_us)
            frame = None
            for _ in range(4):
                frame = cam.grab_frame(timeout_ms=1000)
            assert frame is not None, f"Failed to grab frame at exposure {exp_us} us"

            bgr = frame.image_bgr
            b_m, g_m, r_m = float(bgr[:, :, 0].mean()), float(bgr[:, :, 1].mean()), float(bgr[:, :, 2].mean())
            sat_pct = float((bgr.max(axis=2) >= 250).mean() * 100.0)
            red_dom = np.clip(
                bgr[:, :, 2].astype(np.float32) - 0.5 * np.maximum(bgr[:, :, 0], bgr[:, :, 1]).astype(np.float32),
                0.0,
                255.0,
            )
            print(
                f"  Exp={actual_exp:8.1f} us | Mean BGR=({b_m:5.1f}, {g_m:5.1f}, {r_m:5.1f}) "
                f"| Sat>=250: {sat_pct:5.2f}% | RedDom max={float(red_dom.max()):5.1f}, p99.9={float(np.percentile(red_dom, 99.9)):5.1f}"
            )
            score = -abs(float(bgr.mean()) - 105.0)
            if score > best_score:
                best_score = score
                best_frame = frame

        # 2. Gain sweep
        print("\n[2] Gain Linearity Sweep (Exposure = 10000.0 us)")
        cam.set_exposure_time(10000.0)
        for g_db in (0.0, 6.0, 12.0):
            actual_g = cam.set_gain(g_db)
            frame = None
            for _ in range(4):
                frame = cam.grab_frame(timeout_ms=1000)
            assert frame is not None
            print(
                f"  Gain={actual_g:5.2f} dB | Mean Gray={float(frame.image_bgr.mean()):6.2f} "
                f"| Max={int(frame.image_bgr.max())}"
            )

        # 3. Continuous stream FPS & frame continuity & temporal noise
        print(f"\n[3] {args.frames}-Frame Continuous Stream & Temporal Noise (10000 us, 0 dB)")
        cam.set_exposure_time(10000.0)
        cam.set_gain(0.0)
        for _ in range(4):
            cam.grab_frame(timeout_ms=1000)

        t0 = time.perf_counter()
        fnums: list[int] = []
        sample_a = None
        sample_b = None
        for idx in range(args.frames):
            frame = cam.grab_frame(timeout_ms=1000)
            assert frame is not None, f"Frame timeout at index {idx}"
            fnums.append(frame.frame_num)
            if idx == 10:
                sample_a = frame.image_bgr.astype(np.float32)
            elif idx == 11:
                sample_b = frame.image_bgr.astype(np.float32)
        dt = time.perf_counter() - t0
        dropped = int(np.sum(np.diff(fnums) - 1)) if len(fnums) > 1 else 0
        noise_std = float(np.std(sample_a - sample_b) / np.sqrt(2.0)) if (sample_a is not None and sample_b is not None) else 0.0
        print(
            f"  Frames={args.frames} | Elapsed={dt:.3f}s | Real FPS={args.frames / dt:.2f} "
            f"| Dropped={dropped} | Temporal Noise Std={noise_std:.2f} DN"
        )

        # 4. Save lossless PNG + BMP for visual inspection
        assert best_frame is not None
        png_path = out_dir / f"{args.out_name}.png"
        bmp_path = out_dir / f"{args.out_name}.bmp"
        meta = {
            "tag": "stage1_online_diagnostics",
            "camera_model": dev.model_name,
            "serial_number": dev.serial_number,
            "exposure_time_us": best_frame.exposure_time_us,
            "gain_db": best_frame.gain_db,
            "frame_num": best_frame.frame_num,
            "pixel_type_hex": f"0x{best_frame.pixel_type:08X}",
        }
        save_lossless_image(best_frame.image_bgr, png_path, metadata=meta)
        save_lossless_image(best_frame.image_bgr, bmp_path)
        im_png = load_image(png_path)
        im_bmp = load_image(bmp_path)
        print(
            f"\n[4] Saved lossless inspection frame (Exp={best_frame.exposure_time_us:.1f} us, Gain={best_frame.gain_db:.2f} dB):"
        )
        print(f"  PNG: {png_path} ({png_path.stat().st_size} bytes)")
        print(f"  BMP: {bmp_path} ({bmp_path.stat().st_size} bytes)")
        print(f"  Bit-exact PNG == BMP: {bool(np.array_equal(im_png, im_bmp))}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
