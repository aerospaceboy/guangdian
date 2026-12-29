"""Checks independent of the shape, true volume and display-selected method."""

from types import SimpleNamespace

import numpy as np
import pytest

from optolab import polar, precision
from opto3d.calibration.axis_calib import AxisCalibration
from opto3d.reconstruction import fusion
from opto3d.volume.heightmap import HeightMap


def _grid():
    x = np.arange(-5.0, 6.0)
    z = np.ones((len(x), len(x)))
    return HeightMap(z, x, x, 1.0, 120.0, np.ones_like(z, dtype=bool))


def _gap(g, lo, hi, d=(1.0, 0.0)):
    blanks = [(0, 0, np.array([lo]), np.array([hi]), np.array(d))]
    q = polar.Polar()
    v = [[0.0]]
    reject = polar._grid_gaps(blanks, g, v, q, 1.0, lambda: None)
    return reject, v[0][0], q.unsupported_area_mm2


@pytest.mark.parametrize("sign", [-1, 1])
def test_exact_thin_step_at_edge_of_gap(sign):
    # One old midpoint (0.32) missed the last 0.01 mm in the higher cell.
    g = _grid()
    g.values[5, 6] = 10.0
    lo, hi = (0.13, 0.51) if sign > 0 else (-0.51, -0.13)
    reason, volume, area = _gap(g, lo, hi, (sign, 0.0))
    assert not reason
    assert volume == pytest.approx(((0.5**2 - 0.13**2) + 10 * (0.51**2 - 0.5**2)) / 2)
    assert area == pytest.approx((0.51**2 - 0.13**2) / 2)


@pytest.mark.parametrize("bad", ["unknown", "outside"])
def test_partial_cell_missing_rejects_instead_of_stepping_over(bad):
    g = _grid()
    if bad == "unknown":
        g.values[5, 6] = np.nan
    else:
        g.domain[5, 6] = False
    reason, volume, _ = _gap(g, 0.13, 0.51)
    assert reason and volume == 0.0


def test_diagonal_corner_and_zero_crossing():
    g = _grid()
    g.values[5, 6] = np.nan  # corner touch only
    reason, volume, area = _gap(g, -3.5, 2.5, np.sqrt(0.5) * np.ones(2))
    assert not reason
    assert volume == pytest.approx(area)
    assert area == pytest.approx((3.5**2 + 2.5**2) / 2)


def test_oblique_gaps_match_scalar_cell_intersections():
    # Independent enumeration of grid boundaries without sorting across rays.
    g = _grid()
    rng = np.random.default_rng(1729)
    start = rng.uniform(-4.0, 2.0, 257)
    stop = start + rng.uniform(0.001, 2, len(start))
    theta = rng.uniform(0, 2 * np.pi, len(start))
    directions = np.c_[np.cos(theta), np.sin(theta)]
    group, left, right = polar._grid_intervals(start, stop, directions, g)
    for i, (a, b, d) in enumerate(zip(start, stop, directions)):
        edges = [e / s for s in d for e in np.arange(-4.5, 5) if a < e / s < b]
        expected = sorted([a, *edges, b])
        np.testing.assert_allclose(left[group == i], expected[:-1], atol=1e-12)
        np.testing.assert_allclose(right[group == i], expected[1:], atol=1e-12)


def test_multiple_filter_stages_keep_frame_identity(monkeypatch):
    axis = AxisCalibration([0, 0, 1], [0, 0, 0], [0, 0, 1], 0)
    rows = []
    # Same location in every frame. Reconstructing frame ownership from XYZ
    # would be ambiguous, especially if an entire frame is removed.
    for i in range(180):
        for name in ("B", "A"):
            p = np.array([[0.0, 0.0, 2.0], [0.0, 0.0, 3.0], [45.0, 0.0, 5.0]])
            rows.append(fusion.Profile(2.0 * i, name, p))

    def select(*args):
        drop = np.array([0, 1, 5])
        return drop, drop, {"preserved": 0}

    def masks(data, *args):
        return [np.arange(len(q)) == i for i, q in enumerate(data)]

    def means(points, *args):
        out = np.full(len(points), 0.12)
        out[[0, len(points) // 2, -1]] = 4.0
        return out

    monkeypatch.setattr(fusion.multipath, "_selection", select)
    monkeypatch.setattr(fusion.cuda_spatial, "conflicts", masks)
    monkeypatch.setattr(fusion.cuda_spatial, "means", means)
    frames = []
    actual = fusion.fuse(rows, axis, radius=10, on_profiles=frames.extend)
    plain = fusion.fuse(rows, axis, radius=10)
    assert len(frames) == len(rows)
    np.testing.assert_array_equal(actual, plain)
    np.testing.assert_array_equal(np.vstack([p for _, p in frames]), plain)
    for j in (0, 1):
        group = frames[j * 180 : (j + 1) * 180]
        assert [key for key, _ in group] == [(j, 2 * i) for i in range(180)]
        assert [len(p) for _, p in group[:4]] == [0, 0, 1, 2]
        np.testing.assert_array_equal(group[2][1][:, 2], [2.0])
        assert not group[3][1].flags.writeable
        assert np.shares_memory(group[3][1], actual)
    assert len(frames[-1][1]) == 1


@pytest.mark.parametrize("changed", [0, 1, 3])
def test_only_selected_optical_pass_supplies_profiles(monkeypatch, changed):
    saved = []
    a = SimpleNamespace(points_mm=np.zeros((1, 3)))
    b = SimpleNamespace(points_mm=np.ones((1, 3)))

    def run(profiles, axis, on_profiles, **kwargs):
        if on_profiles is not None:
            saved.append(profiles)
            on_profiles([profiles[0]])
        return SimpleNamespace(
            report=dict(volume_cm3=1.0, missing_fraction=0.0, spread_pct=0.0, warnings=[])
        )

    def trial(profiles, axis, result, check, *, records):
        assert len(saved) == 1 and profiles is saved[0]
        assert records[0] is (b if changed >= 3 else a)
        return polar.Polar()

    monkeypatch.setattr(precision, "evaluate", run)
    monkeypatch.setattr(precision, "radial_trial", trial)
    pairs = ((a, b if i < changed else a, int(i < changed)) for i in range(1440))
    precision.analyse(pairs, None, step=0.5, synthetic=True)
