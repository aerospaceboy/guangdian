"""Check cached BGR blocks against an independent full-frame reference."""

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from opto3d.laser import (
    LaserExtractionConfig,
    compute_laser_differential,
    extract_dual_centerlines,
    extract_laser_centerline,
)


@pytest.mark.parametrize("alpha", [0, 0.9, 1.0, 1.2])
def test_bgr_blocks_never_change_the_dark_response(alpha):
    rng = np.random.default_rng(421)
    on, off = rng.integers(0, 256, (2, 207, 1323, 3), dtype=np.uint8)[:, :, ::-1]
    cfg = LaserExtractionConfig(red_dominance_alpha=alpha, scan_axis="all_ridge")
    before = off.copy()

    def red(im):
        b, g, r = [x.astype(np.float32) for x in cv2.split(im)]
        return np.clip(r - np.float32(alpha) * np.maximum(g, b), 0, 255)

    expected = cv2.GaussianBlur(np.maximum(0, red(on) - red(off)), (5, 5), 1.2)
    assert np.array_equal(compute_laser_differential(on, off, cfg), expected)
    assert np.array_equal(off, before)


def test_two_independent_masks_and_order():
    y, x = np.mgrid[:251, :761]
    dark = np.full((251, 761, 3), 30, np.uint8)
    a, b = dark.copy(), dark.copy()
    for img, c, amp in [(a, 300 + 0.6 * y, 180), (b, 420 - 0.3 * y, 90)]:
        img[:, :, 2] += (amp * np.exp(-0.5 * ((x - c) / 2.4) ** 2)).astype("uint8")
    cfg = LaserExtractionConfig(scan_axis="all_ridge")
    pair = extract_dual_centerlines(a, b, dark, cfg)
    for im, got in zip([a, b], pair):
        expected = extract_laser_centerline(im, dark, cfg)
        assert len(expected.points_xy) > 150
        for key in ("diff_map", "mask", "points_xy", "intensities", "threshold_used"):
            assert np.array_equal(getattr(expected, key), getattr(got, key))
    assert not np.shares_memory(pair[0].diff_map, pair[1].diff_map)
    with pytest.raises(ValueError, match="shape mismatch"):
        extract_dual_centerlines(a, b[5:], dark, cfg)


def test_many_dust_pixels_and_offset_in_components():
    img = np.zeros((500, 600), np.uint8)
    img[105:490:7, 51:140:5] = 120
    img[180:310, 340:349] = 210
    result = extract_laser_centerline(
        img, config=LaserExtractionConfig(gaussian_ksize=1, scan_axis="all_ridge")
    )
    assert np.count_nonzero(result.mask) == 130 * 9
    assert (result.mask[180:310, 340:349] == 255).all()
