"""Calibration-free image tests and numerical equivalence of the optional CPU path."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.laser import extractor as e
from opto3d.laser import _native
from opto3d.laser.metric import refine_profile_pixels
from opto3d.station.scene import Simulator


@pytest.mark.parametrize("shape", [(1, 1), (1, 4), (1, 5), (1, 6), (7, 3), (101, 209), (129, 388)])
@pytest.mark.parametrize("alpha", [0.0, 0.37, 0.9, 1.0])
def test_linearized_diff_is_exact_even_at_vector_tail(shape, alpha):
    rng = np.random.default_rng(102)
    fields = [rng.integers(0, 256, (*shape, 3), dtype=np.uint8) for _ in range(3)]
    left, right, dark = fields
    cfg = e.LaserExtractionConfig(red_dominance_alpha=alpha, gaussian_ksize=1)
    actual = e._differences((left, right), dark, cfg)

    def reference(im):
        b, g, r = np.moveaxis(im.astype(np.float32), 2, 0)
        return np.maximum(r - np.float32(alpha) * np.maximum(b, g), 0)

    expected = [np.maximum(0, reference(f) - reference(dark)) for f in fields[:2]]
    assert all(np.array_equal(a, b) for a, b in zip(actual, expected))
    if _native.library():
        dest = [np.empty(shape, "f") for _ in range(2)]
        for flag in (False, True):
            assert _native.differences((left, right), dark, alpha, dest, vectorized=flag)
            assert all(np.array_equal(a, b) for a, b in zip(dest, expected))
        assert not _native.differences((left[:, ::-1], right), dark, 0.9, dest) or shape[1] == 1


@pytest.mark.parametrize("seed", range(8))
def test_otsu_uses_full_sensor_and_preserves_ties(seed):
    rng = np.random.default_rng(1412 + seed)
    source = rng.integers(0, 256, size=(311, 512), dtype=np.uint8)
    for im in (source, source % 3, (source % 2) * 90, source[:7], np.full_like(source, 81)):
        x = im.astype("f") + 0.499
        expected = cv2.threshold(im, 0, 255, cv2.THRESH_OTSU)[0]
        assert e._otsu_level(x) == expected


def test_acceleration_is_optional_and_non_contiguous_safe(monkeypatch):
    scene = Simulator()
    dark, a, b = scene.triplet(73.35, "C_freeform")
    cfg = e.LaserExtractionConfig(scan_axis="all_ridge", red_dominance_alpha=0.9, steger_sigma=3.0)

    def once(k):
        ims = [(q if k == 0 else q.transpose(1, 0, 2).copy()) for q in (a, b, dark)]
        r = e.extract_dual_centerlines(*ims, cfg)
        pts = refine_profile_pixels(ims[0], ims[2], r[0], cfg)
        return r[0].diff_map, r[0].mask, r[1].points_xy, r[0].intensities, pts

    with ThreadPoolExecutor(2) as pool:
        first = list(pool.map(once, (0, 1)))
    monkeypatch.setattr(_native, "library", lambda: None)
    assert _native.backend() == "numpy"
    for i in (0, 1):
        assert all(np.array_equal(x, y) for x, y in zip(first[i], once(i)))


@pytest.mark.parametrize("transpose", [False, True])
def test_unsupported_gap_and_clipped_seeds_are_not_moved(transpose):
    dark = np.zeros((128, 160, 3), np.uint8)
    lit = dark.copy()
    lit[39:46, 15:81, 2] = 255
    lit[39:46, 100:151, 2] = 255
    points = np.array([[k, 42.0] for k in range(20, 145)], float)
    if transpose:
        dark = dark.transpose(1, 0, 2).copy()
        lit = lit.transpose(1, 0, 2).copy()
        points = points[:, ::-1].copy()
    cfg = e.LaserExtractionConfig(scan_axis="all_ridge", steger_sigma=3.0)
    raw = e.extract_laser_centerline(lit, dark, cfg)
    raw.points_xy = points
    backup = points.copy()
    out = refine_profile_pixels(lit, dark, raw, cfg)
    col = points[:, int(transpose)]
    assert np.array_equal(out, points[(col <= 80) | (col >= 100)])
    assert np.array_equal(backup, points)


@pytest.mark.parametrize("angle", [0.17, 0.45, 1.12, -0.83])
def test_blurred_finite_stripe_ends(angle):
    # A straight stripe truncated at both ends, blurred perpendicular AND parallel.
    center = np.array([125.0, 120.0])
    tangent = np.array([np.cos(angle), np.sin(angle)])
    perp = np.array([-tangent[1], tangent[0]])
    a, b = center - 85 * tangent, center + 85 * tangent
    im = np.zeros((240, 250), np.float32)
    cv2.line(
        im,
        tuple(np.rint(a * 64).astype(int)),
        tuple(np.rint(b * 64).astype(int)),
        1.0,
        1,
        cv2.LINE_8,
        6,
    )
    im = cv2.GaussianBlur(im, (0, 0), 2.0)
    lum = np.rint(im * 180.0 / im.max()).astype(np.uint8)
    dark = np.zeros_like(lum)
    cfg = e.LaserExtractionConfig(scan_axis="all_ridge", steger_sigma=3.0)
    raw = e.extract_laser_centerline(lum, dark, cfg)
    q = refine_profile_pixels(lum, dark, raw, cfg)

    def stats(p):
        edge = abs((p - center) @ tangent) >= 79
        return float(np.percentile(abs((p[edge] - center) @ perp), 95))

    assert len(q) > 120 and stats(q) <= max(0.65, stats(raw.points_xy) + 0.05)
    length = np.ptp((q - center) @ tangent)
    assert 166 < length < 176
