"""Physical support checks and edge metrology with no model identity in the fit."""

from types import SimpleNamespace
import numpy as np
import pytest
from scipy.special import ndtr

from optolab import endpoints, polar, precision
from opto3d.laser import extract_laser_centerline, LaserExtractionConfig, metric
from opto3d.volume.heightmap import HeightMap
from opto3d.calibration.axis_calib import AxisCalibration
from opto3d.reconstruction.fusion import Profile


def photo(curvature, *, sat=False, hard=False, rotation=0):
    y, x = np.mgrid[:190, :255]
    middle = 80.0 + curvature * (x - 125) ** 2
    plateau = (x >= 35.25) & (x <= 213.4) if hard else ndtr((x - 35.25) / 2) * ndtr((213.4 - x) / 2)
    light = (400 if sat else 185) * plateau * np.exp(-0.5 * ((y - middle) / 2.2) ** 2)
    dark = np.full((*x.shape, 3), 20, "u1")
    a = dark.copy()
    a[:, :, 2] += np.clip(np.rint(light), 0, 235).astype("u1")
    return np.rot90(a, rotation).copy(), np.rot90(dark, rotation).copy()


def fit(*args, **kwargs):
    cfg = LaserExtractionConfig(
        scan_axis="all_ridge",
        channel_mode="red_dominance",
        red_dominance_alpha=0.9,
        steger_sigma=3.0,
    )
    a, d = photo(*args, **kwargs)
    got = extract_laser_centerline(a, d, cfg)
    old = metric.refine_profile_pixels(a, d, got, cfg)
    original = old.copy()
    raw = got.points_xy.copy()
    shifts = []
    new = endpoints.refine(a, d, got, cfg, baseline=old, trace=shifts)
    np.testing.assert_array_equal(old, original)
    np.testing.assert_array_equal(got.points_xy, raw)
    return old, new, shifts


@pytest.mark.parametrize("curve", [0.002, 0.003, 0.004, 0.005])
@pytest.mark.parametrize("rot", [0, 1, 2, 3])
def test_resolved_curved_end_accuracy(curve, rot):
    old, new, shifts = fit(curve, rotation=rot)

    def peak_error(p):
        x = p[:, rot % 2]
        if rot in (1, 2):
            x = 254 - x
        return max(abs(x.min() - 35.25), abs(x.max() - 213.4))

    assert shifts and peak_error(new) < 0.15
    assert peak_error(new) < peak_error(old)


@pytest.mark.parametrize(
    "curve,kw", [(0.0, {}), (0.001, {}), (0.004, {"sat": True}), (0.003, {"hard": True})]
)
def test_straight_unresolved_or_clipped_edges_unchanged(curve, kw):
    old, new, shifts = fit(curve, **kw)
    assert not shifts
    np.testing.assert_array_equal(new, old)


def make_radial():
    # Analytic disk of radius 5.0 mm and height 3.0 mm. Neither its radius
    # nor its volume is passed to the polar estimator.
    x = np.arange(-10, 10, 0.1) + 0.05
    part = np.c_[x, np.zeros_like(x), 3.0 * (abs(x) < 5)]
    y, x = np.meshgrid(x, x)
    z = np.where(x * x + y * y < 25, 3.0, 0.0)
    g = HeightMap(z, y[0], x[:, 0], 0.1, 120, np.ones_like(z, bool))
    data = [((channel, 0.5 * i), part) for channel in range(2) for i in range(720)]
    return g, data


def apply(data, g):
    return polar._integrate(data, g, radius=9.0, base_tol=0.05, support=0.26, check=lambda: None)


def test_polar_integration_in_mm_and_cm():
    g, data = make_radial()
    result = apply(data, g)
    assert result.value_cm3 == pytest.approx(np.pi * 25 * 3 / 1000.0, abs=1.0e-11)
    assert result.channel_difference_pct == 0 and result.boundary_gap_pct == 0.0


@pytest.mark.parametrize(
    "fault,needle",
    [
        ("sparse", "点数"),
        ("radius", "直径"),
        ("plate", "盘面"),
        ("long", "过长"),
        ("order", "等间隔"),
        ("offset", "偏离"),
        ("gap", "间隙"),
        ("different", "差异"),
        ("unknown", "证据"),
    ],
)
def test_gates_never_interpolate_blind_data(fault, needle):
    g, data = make_radial()
    points = data[0][1].copy()
    if fault == "sparse":
        data[0] = (data[0][0], points[:5])
    if fault == "radius":
        data[0] = (data[0][0], points[60:])
    if fault == "plate":
        points[0, 2] = 2.0
        data[0] = (data[0][0], points)
    if fault == "long":
        data[0] = (data[0][0], points[abs(points[:, 0]) > 4])
    if fault == "order":
        data[1] = data[0]
    if fault == "offset":
        points[:, 1] = 0.4
        data[0] = (data[0][0], points)
    if fault == "gap":
        data = [(k, p[abs(p[:, 0] - 2.0) > 0.7]) for k, p in data]
    if fault == "different":
        data = [(k, p * ([1, 1, 1.2] if k[0] else [1, 1, 1])) for k, p in data]
    if fault == "unknown":
        data[0] = (data[0][0], points[abs(points[:, 0] - 7) > 0.8])
        g.values[:] = np.nan
    result = apply(data, g)
    assert result.value_cm3 is None and needle in result.status


def test_ordered_points_do_not_recover_filtered_echo():
    axis = AxisCalibration([0, 0, 1], [0, 0, 0], [0, 0, 1], 0)
    a = np.array([[0, 0, 1.0], [0, 0, 9.0], [1, 0, 1.0]])
    b = np.array([[0, 0, 1.0], [1, 0, 1.0]])
    profiles = [Profile(0, "A", a), Profile(0, "B", b)]
    kept = np.vstack((b, b))
    result = polar.ordered_profiles(profiles, axis, 10.0, kept, lambda: None)
    np.testing.assert_array_equal(result[0][1], b)
    with pytest.raises(ValueError):
        polar.ordered_profiles(profiles, axis, 10.0, kept[:2], lambda: None)


def test_missing_and_cancelled_measurement_fail_closed():
    result = SimpleNamespace(report={"warnings": [], "missing_fraction": 0.001, "step_deg": 0.5})
    q = polar.radial_trial([], None, result)
    assert q.value_cm3 is None
    with pytest.raises(ValueError):
        precision.analyse([], None, step=0.5, synthetic=True)

    def cancel():
        raise InterruptedError("stop")

    with pytest.raises(InterruptedError):
        precision.analyse([(None, None, 0)], None, step=0.5, check=cancel, synthetic=True)
