"""Regression tests for geometrically unobservable planes and non-destructive saves."""

import sys
from pathlib import Path
from dataclasses import replace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.calibration.laser_plane_calib import (
    LaserPoseObservation,
    calibrate_laser_plane_from_observations as fit,
    save_laser_plane_calibration as save,
)


def poses(step=10.0):
    x = np.linspace(-30, 30, 50)
    return [
        LaserPoseObservation(
            f"pose{i}",
            0.01,
            50,
            np.stack([x, x * 0 + 40, x * 0 + 300 + step * i], axis=1),
            np.array([0, 0, 1]),
            -300 - step * i,
        )
        for i in range(5)
    ]


def test_identical_line_five_times_is_not_a_plane():
    with pytest.raises(ValueError, match="collinear"):
        fit("a", poses(0))
    obs = poses()
    for p in obs:
        p.board_d_mm = -300
    with pytest.raises(ValueError, match="distinct"):
        fit("a", obs)


def test_laser_acceptance_guards(tmp_path):
    with pytest.raises(ValueError, match="at least"):
        fit("a", poses()[:4])
    with pytest.raises(ValueError, match="depth"):
        fit("a", poses(1.5))
    obs = poses()
    for p in obs:
        p.in_board_points_3d_mm[:6, 1] += 5
    with pytest.raises(ValueError, match="ratio"):
        fit("a", obs)
    obs = poses()
    for p in obs:
        p.in_board_points_3d_mm[::2, 1] += 0.30
    with pytest.raises(ValueError, match="RMSE"):
        fit("a", obs, inlier_threshold_mm=1.0)
    good = fit("a", poses())
    path = save(good, tmp_path / "existing.yaml")
    original = path.read_bytes()
    for bad in [
        replace(good, rmse_mm=0.11),
        replace(good, inlier_count=224),
        replace(good, pose_count=4),
    ]:
        with pytest.raises(ValueError):
            save(bad, path)
        assert path.read_bytes() == original


def test_band_boundaries_and_image_edges():
    from opto3d.laser.extractor import LaserExtractionConfig, extract_laser_centerline

    y, x = np.indices((191, 217))
    arr = (200 * np.exp(-0.5 * ((x - 18.1 - 0.72 * y) / 2) ** 2)).astype("uint8")
    p = extract_laser_centerline(
        arr, config=LaserExtractionConfig(scan_axis="all_ridge", steger_sigma=3.0)
    ).points_xy
    for boundary in (64, 128):
        nearby = p[np.abs(p[:, 1] - boundary) < 2]
        assert len(nearby) >= 3
        assert np.abs(nearby[:, 0] - 0.72 * nearby[:, 1] - 18.1).max() < 0.05
