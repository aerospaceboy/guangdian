"""Read-only reprocessing of existing camera views and Stage 1 single-stripe photographs.

No SDK, no image capture and no change to active calibration. The optional
reference-image tests are separate from the redistributable synthetic suite.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import json
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.calibration.camera_calib import (
    calibrate_camera_from_detections,
    load_camera_calibration,
    solve_board_pose,
)
from opto3d.calibration.target_detector import TargetSpec, detect_calibration_target
from opto3d.scanning.inspection import signal_counts
from opto3d.scanning.calibrations import validate_camera
from opto3d.laser import LaserExtractionConfig, extract_dual_centerlines, extract_laser_centerline
from opto3d.utils.config_loader import load_yaml_config
from opto3d.utils.image_io import load_image
from opto3d.utils.atomic import write_json


def camera_recheck():
    source = ROOT / "config/calib_camera.yaml"
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    deployed = load_camera_calibration(source)
    settings = load_yaml_config(ROOT / "config/calib_stage2.yaml")
    target = TargetSpec.from_dict(settings)
    opts = settings["camera_calibration"]
    folder = ROOT / opts["images_dir"]
    all_frames = sorted(list(folder.glob("*.png")) + list(folder.glob("*.bmp")))
    dims = (deployed.image_width, deployed.image_height)
    frames = []
    for f in all_frames:
        raw = load_image(f)
        detection = detect_calibration_target(raw, target)
        if detection.found and tuple(raw.shape[1::-1]) == dims:
            frames.append((f.name, detection))
    if len(frames) < opts["min_images"] + 1:
        raise ValueError(
            "Not enough valid, previously acquired camera images for leave-one-view-out"
        )

    def calibrate(d):
        fit = calibrate_camera_from_detections(
            image_names=[name for name, x in d],
            object_points_list=[x.object_points_mm for name, x in d],
            image_points_list=[x.corners_px for name, x in d],
            image_size=dims,
            pixel_pitch_um=settings["sensor"]["pixel_pitch_um"],
            use_rational_model=opts.get("use_rational_model", False),
            outlier_threshold_px=opts["max_reproj_error_px"],
        )
        validate_camera(fit.calibration, opts["target_rms_error_px"])
        return fit

    whole = calibrate(frames)
    cam = whole.calibration
    results = []
    for i, (image, detection) in enumerate(frames):
        fold = calibrate(frames[:i] + frames[i + 1 :]).calibration
        rms = solve_board_pose(detection.corners_px, detection.object_points_mm, fold)[-1]
        results.append(
            dict(
                file=image,
                excluded_view_pnp_rmse_px=rms,
                estimated_focal_mm=float(fold.estimated_focal_mm),
            )
        )
    errors = [s["excluded_view_pnp_rmse_px"] for s in results]
    focus = [s["estimated_focal_mm"] for s in results]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    return dict(
        total_files=len(all_frames),
        valid_views=len(frames),
        active_yaml_sha256=digest,
        resolution=dims,
        fit_rms_px=cam.rms_reproj_error_px,
        fit_focal_mm=cam.estimated_focal_mm,
        max_K_delta_px=float(abs(cam.camera_matrix - deployed.camera_matrix).max()),
        flagged_views=whole.flagged_outliers,
        heldout_pnp_median_px=float(np.median(errors)),
        heldout_pnp_max_px=max(errors),
        heldout_focal_range_mm=[min(focus), max(focus)],
        folds=results,
    )


def stripe_recheck():
    settings = LaserExtractionConfig.from_dict(load_yaml_config(ROOT / "config/laser_stage1.yaml"))
    rows = []
    for exp in (1000, 2000, 5000, 10000, 20000):
        a, b = [
            load_image(ROOT / f"data/raw/stage1_laser_{kind}_{exp}us.png") for kind in ("on", "off")
        ]
        ref = extract_laser_centerline(a, b, settings)
        # One old stripe in two orders. A duplicate dark frame must yield no
        # returns, even if its companion contains a strong laser line.
        left, empty = extract_dual_centerlines(a, b, b, settings)
        no_light, right = extract_dual_centerlines(b, a, b, settings)
        assert len(no_light.points_xy) == len(empty.points_xy) == 0
        assert len(left.points_xy) == len(right.points_xy) == len(ref.points_xy) > 0
        delta = max(
            float(np.linalg.norm(s.points_xy - ref.points_xy, axis=1).max()) for s in (left, right)
        )
        assert delta < 1e-3
        n, s = signal_counts(a, ref)
        rows.append(
            dict(
                exposure_us=exp,
                points=n,
                saturated_fraction=s / n,
                empty_channel_points=0,
                max_dual_vs_single_px=delta,
            )
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    cli = parser.parse_args()
    report = dict(
        real_saved_images=True,
        live_io=False,
        limits="Repeated single-stripe processing; no physical dual-laser volume claim",
        camera=camera_recheck(),
        single_stripe=stripe_recheck(),
    )
    if cli.output:
        if cli.output.suffix.lower() != ".json" or cli.output.exists():
            raise SystemExit("Use a new .json report path")
        write_json(cli.output, report)
    print(json.dumps(report, indent=2))
