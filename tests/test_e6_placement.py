"""Check the offline geometry experiment against direct rays, independently of volume."""

from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import verify_x02_placement as planner
from opto3d.station import scene, specimens


@pytest.mark.parametrize("offset", [(0, 0), (6, -4), (-10, 0), (12, -14)])
def test_continuous_illumination_matches_explicit_eye_rays(offset):
    plan = planner.Aperture(0.4)
    x = plan.x + offset[0]
    y = plan.y + offset[1]
    floor = np.full_like(x, 115.0)
    azimuth = np.arctan2(y, x)
    seen = np.zeros(len(x), bool)
    for point in plan.beams:
        forward = np.arctan2(point[1], point[0])
        for turn in (0, np.pi):
            seen |= planner.shifted_visibility(
                planner.SHAPE,
                x,
                y,
                floor,
                forward + turn - azimuth,
                point,
                plan.eye,
                shift=offset,
            )
    np.testing.assert_array_equal(plan.hidden(*offset), ~seen)
    estimate = plan.estimate(*offset)
    assert estimate["common_mm2"] == pytest.approx(sum(estimate["by_opening_mm2"]))
    assert estimate["common_mm2"] <= estimate["alone_mm2"]


def test_injection_changes_only_simulated_specimen_and_always_restores():
    forward = scene.Simulator()
    original = forward.triplet(37.25, planner.SHAPE)
    baseline = forward.triplet(37.25, "A_cylinder")
    with planner.move_virtual_specimen((0, 0)):
        for a, b in zip(original, forward.triplet(37.25, planner.SHAPE)):
            np.testing.assert_array_equal(a, b)
    source = specimens.observed
    old = scene.surface
    with pytest.raises(RuntimeError):
        with planner.move_virtual_specimen((4, -6)):
            shifted = forward.triplet(37.25, planner.SHAPE)
            assert not np.array_equal(original[1], shifted[1])
            for a, b in zip(baseline, forward.triplet(37.25, "A_cylinder")):
                np.testing.assert_array_equal(a, b)
            raise RuntimeError("cancel")
    assert scene.surface is old and specimens.observed is source
    np.testing.assert_array_equal(original[1], forward.triplet(37.25, planner.SHAPE)[1])


@pytest.mark.parametrize("delta", [(1, 2), (-1, 2), (0, 0), (0, -3), (-2, -1)])
def test_known_pose_comparison_never_fills_or_wraps_missing_cells(delta):
    a = np.arange(60, dtype=float).reshape(6, 10)
    a[2, 2] = np.nan
    dx, dy = delta
    b = planner.aligned_values(a, dx * 0.2, dy * 0.2, 0.2)
    ref = np.full_like(a, np.nan)
    for j, i in np.ndindex(a.shape):
        if 0 <= j + dy < a.shape[0] and 0 <= i + dx < a.shape[1]:
            ref[j, i] = a[j + dy, i + dx]
    np.testing.assert_array_equal(b, ref)
    with pytest.raises(ValueError):
        planner.aligned_values(a, 0.31, 0.2, 0.2)
    with pytest.raises(ValueError):
        planner.aligned_values(a, 20, 0, 0.2)
