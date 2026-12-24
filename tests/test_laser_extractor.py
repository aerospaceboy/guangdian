"""Synthetic-signal unit tests for Stage 1 laser differential and subpixel centerline extraction.

NOTE: These tests intentionally use mathematically known synthetic Gaussian laser stripes
to verify algorithm accuracy only. They do NOT replace real-hardware testing with MV-CS016-10UC.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.laser.extractor import (
    LaserExtractionConfig,
    extract_laser_centerline,
    render_debug_panel,
    save_points_csv,
)


def _make_synthetic_laser_pair(
    height: int = 240,
    width: int = 320,
    sigma_px: float = 2.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate a synthetic ON/OFF BGR pair with bright white background and curved red laser stripe."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)

    # Strong non-uniform white ambient background (tests differential + red-dominance suppression)
    bg_gray = 60.0 + 40.0 * np.sin(xx / 45.0) * np.cos(yy / 55.0)
    bg_gray = np.clip(bg_gray, 10.0, 140.0)
    laser_off = np.stack([bg_gray, bg_gray, bg_gray], axis=-1).astype(np.uint8)

    # Known subpixel vertical-ish curved laser stripe x_true(y)
    y_rows = np.arange(30, height - 30)
    x_true = 160.35 + 18.0 * np.sin((y_rows - 120.0) / 40.0)

    laser_on = laser_off.astype(np.float64)
    for y, x0 in zip(y_rows, x_true):
        profile = 160.0 * np.exp(-0.5 * ((xx[y] - x0) / sigma_px) ** 2)
        laser_on[y, :, 2] = np.clip(laser_on[y, :, 2] + profile, 0.0, 255.0)  # Red channel
        laser_on[y, :, 1] = np.clip(laser_on[y, :, 1] + 0.08 * profile, 0.0, 255.0)  # Slight Bayer crosstalk

    return laser_on.astype(np.uint8), laser_off, y_rows, x_true


@pytest.mark.parametrize("method,max_rmse", [("steger", 0.15), ("centroid", 0.25)])
def test_synthetic_subpixel_centerline_accuracy(method: str, max_rmse: float, tmp_path: Path) -> None:
    img_on, img_off, y_rows, x_true = _make_synthetic_laser_pair()
    cfg = LaserExtractionConfig(
        channel_mode="red_dominance",
        method=method,
        scan_axis="horizontal_scan",
        steger_sigma=1.8,
        min_abs_threshold=20.0,
        min_peak_intensity=25.0,
    )

    result = extract_laser_centerline(img_on, img_off, cfg)
    assert len(result.points_xy) >= int(0.9 * len(y_rows))

    # Compare extracted x(y) against analytical ground truth in interior rows (excluding stripe endpoints)
    interior_mask = (result.points_xy[:, 1] >= y_rows[5]) & (result.points_xy[:, 1] <= y_rows[-6])
    pts_inner = result.points_xy[interior_mask]
    assert len(pts_inner) > 50

    expected_x = 160.35 + 18.0 * np.sin((pts_inner[:, 1] - 120.0) / 40.0)
    rmse = float(np.sqrt(np.mean((pts_inner[:, 0] - expected_x) ** 2)))
    assert rmse < max_rmse, f"{method} RMSE={rmse:.4f} px exceeded limit {max_rmse} px"

    panel = render_debug_panel(img_on, result)
    assert panel.ndim == 3 and panel.shape[2] == 3

    csv_path = save_points_csv(result.points_xy, result.intensities, tmp_path / f"{method}.csv")
    assert csv_path.exists()


def test_identical_on_off_returns_no_points() -> None:
    blank = np.full((120, 160, 3), 90, dtype=np.uint8)
    result = extract_laser_centerline(blank, blank, LaserExtractionConfig())
    assert len(result.points_xy) == 0
    assert int(np.count_nonzero(result.mask)) == 0
