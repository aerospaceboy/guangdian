"""Local optical disagreement, half-turn drift and valid discontinuities."""

from pathlib import Path
import sys
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.reconstruction import repeatability
from opto3d.reconstruction.agreement import compare_channels, agreement_notes
from opto3d.reconstruction.fusion import Profile
from opto3d.calibration.axis_calib import AxisCalibration
from opto3d.scanning.analysis import evaluate, render_review
from opto3d.volume.heightmap import HeightMap


def samples():
    # Flat surface with a real blind hole, slot and base returns inside a through hole.
    x, y = np.mgrid[-32:32:0.18, -27:27:0.18]
    z = np.full_like(x, 55)
    z[(x + 13) ** 2 + (y + 6) ** 2 < 5**2] -= 6.0
    z[(abs(x) < 3) & (abs(y - 6) < 5)] -= 5.0
    z[(x + 18) ** 2 + (y - 10) ** 2 < 4**2] = 0.0
    return np.column_stack([q.ravel() for q in (x, y, z)])


def audit(first, second):
    early, late = first
    a, b = second
    result = {}
    flags = [np.repeat([False, True], [len(u), len(v)]) for u, v in (first, second)]
    shared = compare_channels(
        np.vstack((early, late)), np.vstack((a, b)), halves=flags, review=result
    )
    return result, agreement_notes(shared, 0.05), repeatability.notes(result, shared)


@pytest.mark.parametrize("displacement", [1.26, -2.65])
def test_local_glint_is_visible_below_old_global_cutoff(displacement):
    original = samples()
    a = original.copy()
    patch = np.hypot(a[:, 0] - 14.1, a[:, 1] - 4.7) < 5
    a[patch, 2] += displacement
    review, old, new = audit((a, a), (original, original))
    assert not old and len(new) == 1 and "双光局部" in new[0]
    issue = review["channels"]["regions"][0]
    assert issue["area_mm2"] >= 40
    assert issue["median_mm"] == pytest.approx(displacement)
    assert np.linalg.norm(np.array(issue["center_xy_mm"]) - [14.1, 4.7]) < 0.5
    grid = HeightMap(
        np.zeros((80, 80)),
        np.arange(-40.0, 40.0),
        np.arange(-40.0, 40.0),
        1.0,
        120.0,
        np.ones((80, 80), bool),
    )
    image = np.zeros((80, 80, 3), np.uint8)
    annotated = render_review(image, grid, review)
    assert image.max() == 0
    y, x = np.where(annotated[:, :, 2] > 128)
    assert x.mean() == pytest.approx(54.1, abs=1)
    assert y.mean() == pytest.approx(39 - 4.7, abs=1)


@pytest.mark.parametrize(
    "problem", ["normal", "single_visibility", "small_sparkles", "half", "drift"]
)
def test_drift_is_distinct_from_occlusion_and_physical_voids(problem):
    original = samples()
    late = original.copy()
    patch = np.hypot(original[:, 0] - 12, original[:, 1] + 7) < 6
    if problem == "single_visibility":
        late = late[~patch]
    if problem == "small_sparkles":
        late[np.arange(500, len(late), 313), 2] += 3
    if problem == "half":
        late[patch, 2] += 0.78
    if problem == "drift":
        late[:, 2] += 0.235
    review, old, new = audit((original, late), (original, late))
    assert not old
    if problem in ("normal", "small_sparkles", "single_visibility"):
        assert new == [] and not review["channels"]["regions"]
    else:
        assert len(new) == 2 and all("半圈" in m for m in new)
        q = review["half_turns"]["laser_a"]
        if problem == "half":
            assert q["regions"][0]["median_mm"] == pytest.approx(0.78)
        else:
            assert q["median_mm"] == pytest.approx(0.235)


def test_full_turn_rewind_preserves_ambiguity_and_disables_compensation():
    # A deterministic full revolution, with coincident surfaces shifted
    # together after half a turn. No channel offset exists in either half.
    axis = AxisCalibration([0, 0, 1], [0, 0, 0], [0, 0, 1], 0)
    frames = []
    r = np.arange(-29.95, 30, 0.16)
    for angle in range(360):
        for name, a in (("laser_a", 0.0), ("laser_b", np.pi / 2)):
            z = np.where(abs(r) < 22, 45 + 0.21 * (angle >= 180), 0)
            frames.append(
                Profile(float(angle), name, np.column_stack((r * np.cos(a), r * np.sin(a), z)))
            )
    out = evaluate(frames, axis, source="fixture", step=1.0, radius=29.0, position_count=360)
    assert out.report["assessment"] == "review" and not out.report["correction"]["applied"]
    assert sum("半圈" in q for q in out.report["warnings"]) == 2
    # Local tangent estimation uses nonidentical radial subpixel phases.
    assert out.report["repeatability"]["half_turns"]["laser_b"]["median_mm"] == pytest.approx(
        0.21, abs=0.001
    )
    # Both heights still present. The check cannot shift, rescale or fill either view.
    assert np.nanmax(out.grid.values) == pytest.approx(45.21)
    assert np.any(out.grid.values == 45)


def test_signed_edges_do_not_merge_to_one_defect():
    valid = np.ones(120**2, dtype=bool)
    grid = np.zeros((120, 120))
    grid[21:23, 10:80] = 1.8
    grid[40:44, 52:56] = 1.7
    grid[44:48, 52:56] = -1.7
    result = repeatability.regions(valid, grid.ravel(), 120, 0.8)
    assert result["discrepant_cells"] > 170
    assert not result["regions"]
