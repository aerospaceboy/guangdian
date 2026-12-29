"""P2 checks on independent rays, including cases where correction is unsafe."""

from types import SimpleNamespace

import numpy as np
import pytest

from opto3d.volume.heightmap import HeightMap
from optolab import contour
from optolab.polar import Polar
from optolab.validate_features import specimen, occlusion_cases


def scan():
    x = np.arange(-30, 30, 0.2) + 0.1
    xx, yy = np.meshgrid(x, x)
    body = xx**2 + yy**2 < 20**2
    z = np.where(body, 55.0, 0.0)
    z[(xx - 8) ** 2 + yy**2 < 4**2] = 50.0
    g = HeightMap(z, x, x, 0.2, 120, xx**2 + yy**2 <= 30**2)
    rays = []
    s = np.arange(-30, 30, 0.1) + 0.05
    for channel in range(2):
        for step in range(720):
            a = np.deg2rad(90 * channel - step * 0.5)
            u, v = np.cos(a) * s, np.sin(a) * s
            h = np.where(np.abs(s) < 20, 55.0, 0.0)
            h[(u - 8) ** 2 + v**2 < 4**2] = 50.0
            rays.append(((channel, step * 0.5), np.c_[u, v, h]))
    report = dict(
        warnings=[],
        step_deg=0.5,
        points=len(s) * len(rays),
        radius_mm=30.0,
        base_tolerance_mm=0.05,
        support_mm=0.26,
        missing_fraction=0.0,
        missing_bound_mm3=0.0,
        volume_cm3=g.volume_mm3 / 1000,
    )
    return rays, SimpleNamespace(report=report, grid=g)


def run(rays, result, radial=None, check=lambda: None):
    return contour.refine(rays, result, radial or Polar(), result.report["volume_cm3"], "E6", check)


def test_signed_pitch_bias_and_clamping():
    s = np.r_[np.arange(-6, 1) * 0.1, 0.13 + np.arange(7) * 0.2]
    z = np.where(s > 0, 0.0, 20.0)
    mid, corrected, valid = contour._edges(s, z, np.array([6]), 0.26)
    assert valid[0] and mid[0] == pytest.approx(0.065)
    assert corrected[0] == pytest.approx(0.04)
    r = contour._edges(-s[::-1], z[::-1], np.array([6]), 0.26)
    assert r[1][0] == pytest.approx(-corrected[0])
    s[7:] -= 0.129
    assert 0 <= contour._edges(s, z, np.array([6]), 0.26)[1][0] <= s[7]
    s[7:] += 1.0
    mid, corrected, valid = contour._edges(s, z, np.array([6]), 0.26)
    assert not valid[0] and mid[0] == corrected[0]


def test_enclosed_low_return_and_contiguous_shelf_are_not_speckles():
    _, result = scan()
    z = result.grid.values
    z[141:160, 141:160] = 0
    z[150, 150] = 0.08
    z[150, 280] = 0.08
    z[165:172, 278:286] = 0.08
    outside, speckle = contour._footprint(result.grid)
    assert not outside[150, 150] and not speckle[150, 150]
    assert speckle[150, 280] and not speckle[165:172, 278:286].any()


def test_flat_rim_updates_only_footprint_and_preserves_missing():
    rays, result = scan()
    g = result.grid
    g.values[150, 190] = np.nan
    result.report.update(
        missing_fraction=g.missing_fraction,
        missing_bound_mm3=g.missing_bound_mm3,
        volume_cm3=g.volume_mm3 / 1000,
    )
    old = g.values.copy()
    r = run(rays, result)
    assert r.value_cm3 is not None and r.missing_cells == 1
    assert r.footprint_mm2 == pytest.approx(np.pi * 400)
    assert r.value_cm3 == pytest.approx(
        (g.volume_mm3 + (np.pi * 400 - r.grid_footprint_mm2) * 55) / 1000
    )
    np.testing.assert_array_equal(g.values, old)


@pytest.mark.parametrize(
    "fault",
    [
        "angle",
        "duplicate",
        "offset",
        "asymmetric",
        "missing",
        "budget",
        "alarm",
        "rejected",
        "mismatch",
        "sweep",
        "sloped",
    ],
)
def test_invalid_evidence_cannot_select_contour(fault):
    rays, result = scan()
    radial = Polar()
    if fault == "angle":
        rays[0] = ((0, 0.2), rays[0][1])
    elif fault == "duplicate":
        rays[0] = rays[1]
    elif fault == "offset":
        rays[0][1][:, 1] += 0.5
    elif fault == "asymmetric":
        for _, p in rays[720:]:
            p[:, :2] *= 1.002
    elif fault == "missing":
        result.grid.values[150, 249] = np.nan
    elif fault == "budget":
        result.report["missing_fraction"] = 0.001
    elif fault == "alarm":
        result.report["warnings"] = ["复核"]
    elif fault == "rejected":
        radial.results_cm3 = (62.0, 79.0)
    elif fault == "mismatch":
        result.report["points"] -= 1
    elif fault == "sweep":
        rays = [(key, rays[0][1]) for key, _ in rays]
    elif fault == "sloped":
        result.grid.values[:, 150:] *= 0.9
    r = run(rays, result, radial)
    assert r.value_cm3 is None and r.status


def test_ray_with_missing_grid_segment_never_fills_it():
    _, result = scan()
    d = np.array([1.0, 0.0])
    assert contour._grid_edge(result.grid, d, 19.5, 20.5, False) == pytest.approx(20)
    result.grid.values[149:151, 250] = np.nan
    assert contour._grid_edge(result.grid, d, 19.5, 20.5, False) is None


def test_cancellation_during_contour_analysis():
    def stop():
        raise InterruptedError

    with pytest.raises(InterruptedError):
        run(*scan(), check=stop)


@pytest.mark.parametrize("kind", ["blind", "through", "slot", "free"])
def test_truth_independent_of_pose_and_numerically_consistent(kind):
    from dataclasses import replace

    obj = specimen(kind, 0)
    other = replace(obj, phase=0.0, dx=0.0, dy=0.0)
    assert obj.truth() == other.truth()
    x = (np.arange(1600) + 0.5) / 800 - 1
    y = (np.arange(1500) + 0.5) / 750 - 1
    h, _ = other.surface(x[None, :] * other.a, y[:, None] * other.b)
    assert h.mean() * 4 * other.a * other.b == pytest.approx(obj.truth(), rel=2e-4)


def test_shadow_fixture_contains_deep_blind_and_through_holes():
    cases = dict(occlusion_cases())
    assert cases["visibility_through_0"].depth == 55
    assert cases["visibility_blind_5"].depth == 19
    assert all(item.occlude for item in cases.values())
