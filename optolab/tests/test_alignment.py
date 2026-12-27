from dataclasses import replace

import numpy as np
import pytest

from optolab.alignment import Sheet, Pose, compare, register
from optolab.reports import difference_image


def sample(dx=0.0, dy=0.0, angle=0.0, pitch=0.2, kind="key", hole=False, noise=0.0):
    x = np.arange(-68 + pitch / 2, 68, pitch)
    xx, yy = np.meshgrid(x, x)
    c, s = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))
    u, v = c * (xx - dx) + s * (yy - dy), -s * (xx - dx) + c * (yy - dy)
    mask = (abs(u) < 29) & (abs(v) < 21)
    if kind == "round":
        mask = u * u + v * v < 25**2
    if kind == "square":
        mask = (abs(u) < 25) & (abs(v) < 25)
    z = np.where(mask, 43.0, 0.0)
    if kind == "key":
        z[(abs(u - 12) < 4) & (abs(v + 4) < 6)] = 32
        z[(u + 14) ** 2 + (v - 4) ** 2 < 6**2] = 0
    if kind == "wave":
        z[mask] = 44 + 7 * np.sin(u[mask] / 7) + 4 * np.sin(v[mask] / 4) * np.cos(u[mask] / 6)
    if noise:
        active = z > 0
        z[active] += np.random.default_rng(100).normal(0, noise, active.sum())
    domain = xx**2 + yy**2 < 65**2
    z[~domain] = np.nan
    if hole:
        z[(u - 4) ** 2 + (v - 6) ** 2 < 3**2] = np.nan
    return Sheet(x, x, z, domain, pitch)


@pytest.mark.parametrize("angle", [-177.0, -91.75, -47.5, -3.6, 0, 12.5, 37.0, 83.0, 92.5, 154.5])
def test_full_circle_alignment_does_not_know_location_or_angle(angle):
    a = sample(noise=0.012)
    b = sample(4.8, -6.6, angle, pitch=0.22, noise=0.01)
    old = b.z.copy()
    q = register(a, b)
    assert q.pose is not None
    assert abs(q.pose.dx - 4.8) < 0.2 and abs(q.pose.dy + 6.6) < 0.2
    assert abs(q.pose.angle - angle) < 0.20
    d = compare(a, b, q.pose)
    assert d.iou > 0.975 and d.p95 < 0.08
    np.testing.assert_array_equal(b.z, old)


@pytest.mark.parametrize("kind", ["round", "square"])
def test_nonunique_angle_rejected_with_translation_alternative(kind):
    a = sample(kind=kind)
    b = sample(-4.2, 3.8, kind=kind)
    assert register(a, b).pose is None
    q = register(a, b, translation_only=True)
    assert q.pose.angle == 0.0
    assert abs(q.pose.dx + 4.2) < 0.1 and abs(q.pose.dy - 3.8) < 0.1


def test_missing_versus_plate_and_distances():
    a = sample(hole=True)
    b = sample(4.0, 2.0)
    q = compare(a, b, Pose(4, 2, 0))
    stats = q.metrics(0.2)
    assert 26 < stats["newly_observed_mm2"] < 30 and stats["newly_missing_mm2"] == 0
    assert np.isnan(q.delta[q.gained]).all()
    assert q.p95 == 0
    i = np.abs(a.x + 14).argmin()
    j = np.abs(a.y - 4).argmin()
    assert a.z[j, i] == 0 and q.aligned[j, i] == 0
    assert not (q.gained[j, i] or q.lost[j, i])
    assert np.array_equal(difference_image(q, 0.2)[::-1][q.gained][0], [155, 212, 5])
    reverse = compare(b, a, Pose(-4, -2))
    assert stats["newly_observed_mm2"] == reverse.metrics(0.2)["newly_missing_mm2"]
    assert reverse.gained.sum() == 0
    with pytest.raises(ValueError):
        q.metrics(0)


def test_signed_delta_change_and_zero_is_never_missing():
    a = sample()
    z = a.z.copy()
    z[300:307, 320:324] += 0.3
    z[352:356, 328:334] = 0
    z[361:366, 345:350] = np.nan
    b = replace(a, z=z)
    q = compare(a, b, Pose())
    assert q.metrics(0.2)["changed_mm2"] == pytest.approx((7 * 4 + 4 * 6) * 0.04)
    assert q.metrics(0.35)["changed_mm2"] == pytest.approx(24 * 0.04)
    assert q.metrics(0.2)["newly_missing_mm2"] == pytest.approx(25 * 0.04)
    assert np.allclose(q.delta[300:307, 320:324], 0.3)


@pytest.mark.parametrize("x", [-300, 300])
def test_no_edge_wrap_into_opposite_region(x):
    with pytest.raises(ValueError, match="可比"):
        compare(sample(), sample(), Pose(x, 0, 0))


def test_registration_cannot_invent_unobserved_features():
    g = sample()
    z = np.zeros_like(g.z)
    with pytest.raises(ValueError):
        register(g, replace(g, z=z))
    with pytest.raises(ValueError):
        register(g, replace(g, z=g.z * 1.3))
    with pytest.raises(ValueError):
        register(g, sample(44, 0))
    with pytest.raises(ValueError):
        Pose(np.inf, 0)
    with pytest.raises(ValueError):
        Pose(1, 0, np.nan)


def test_cancellation_and_angle_convention():
    def halt():
        raise InterruptedError("cancel")

    a = sample()
    with pytest.raises(InterruptedError):
        register(a, a, check=halt)
    with pytest.raises(InterruptedError):
        compare(a, a, Pose(), check=halt)
    np.testing.assert_allclose(
        Pose(1, 2, 90).transform([[3.0, 0.0], [0.0, -1.0]]), [[1, 5], [2, 2]]
    )
