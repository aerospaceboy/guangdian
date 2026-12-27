"""Small, localized defects must not take evidence from unrelated observations."""

from pathlib import Path
import sys
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.reconstruction import multipath, repeatability
from opto3d.reconstruction.agreement import lattice, moments
from opto3d.volume.heightmap import HeightMap
from opto3d.scanning.analysis import render_review


def repeated_locations(locations):
    x, y = np.meshgrid(np.arange(-10, 10, dtype=float), np.arange(-10, 10, dtype=float))
    flat = np.c_[x.ravel() * 0.8 + 0.3, y.ravel() * 0.8 + 0.3, np.full(x.size, 16.0)]
    duplicate = np.array([[i * 0.8 + 0.34, j * 0.8 + 0.3, z] for i, j, z in locations])
    a = np.vstack((flat, duplicate))
    slices = [a] * 3 + [flat] * 3
    clouds = [np.vstack(slices), np.vstack([flat] * 6)]
    counts = [np.cumsum(list(map(len, s))) for s in (slices, [flat] * 6)]
    halves = [np.arange(len(p)) >= n[2] for p, n in zip(clouds, counts)]
    w, c = lattice(*clouds)
    obs = [moments(p, w, c) for p in clouds]
    review = {}
    selected = multipath.suppress(clouds, ["A", "B"], counts, halves, obs, 1.0, review)
    return clouds[0], selected[0], review


@pytest.mark.parametrize(
    "locations",
    [
        [(-6, -6, 25), (-6, 6, 25), (6, 6, 25), (6, -6, 25)],
        [(0, 0, 25), (0, 1, 25), (1, 0, 9), (1, 1, 9)],
    ],
)
def test_disconnected_or_opposed_spots_do_not_pool_votes(locations):
    before, after, _ = repeated_locations(locations)
    np.testing.assert_array_equal(before, after)


def test_dense_region_cannot_authorize_an_isolated_point():
    region = [(i, j, 25) for i in (0, 1) for j in (0, 1)]
    before, after, r = repeated_locations(region + [(6, -6, 25)])
    assert len(before) - len(after) == 12
    assert r["secondary_echo"]["A"]["removed"] == 12
    assert np.sum(after[:, 2] == 25) == 3


def test_missing_region_differs_from_a_measured_hole_and_a_grid_edge():
    pitch = 0.2
    x = np.arange(-50, 50, pitch)
    values = np.full((len(x), len(x)), 40.0)
    y, xx = np.meshgrid(x, x, indexing="ij")
    domain = xx**2 + y**2 < 48**2
    values[~domain] = np.nan
    grid = HeightMap(values, x, x, pitch, 120.0, domain)
    core = (xx - 12) ** 2 + (y + 6) ** 2 <= 1.7**2
    grid.values[core] = 0.0
    grid.values[(xx - 1) ** 2 + (y - 1) ** 2 < 0.42**2] = np.nan
    grid.values[(xx + 47) ** 2 + (y - 2) ** 2 < 2**2] = np.nan
    assert repeatability.interior_gaps(grid) == []
    grid.values[core] = np.nan
    copy = grid.values.copy()
    gaps = repeatability.interior_gaps(grid)
    np.testing.assert_array_equal(copy, grid.values)
    assert len(gaps) == 1
    np.testing.assert_allclose(gaps[0]["center_xy_mm"], [12, -6], atol=0.1)
    assert gaps[0]["area_mm2"] == pytest.approx(core.sum() * pitch**2)
    image = np.zeros((*values.shape, 3), np.uint8)
    overlay = render_review(image, grid, {"interior_gaps": gaps})
    assert not image.any() and overlay.any()
    affected = np.argwhere(overlay.any(2))
    assert abs(affected[:, 1].mean() - 310) < 2
    assert abs(affected[:, 0].mean() - 279) < 2
