"""Independent checks of channel agreement, true voids, polar quadrature and mesh closure."""

from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.reconstruction.agreement import compare_channels, agreement_notes
from opto3d.reconstruction.fusion import Profile, fuse
from opto3d.calibration.axis_calib import AxisCalibration
from opto3d.volume.heightmap import HeightMap
from opto3d.volume.mesh_volume import closed_surface, signed_volume
from opto3d.volume.slice_integral import slice_integral
from opto3d.scanning.analysis import evaluate


def flat():
    x, y = np.mgrid[-28.0:28.0:0.2, -28.0:28.0:0.2]
    h = np.where(x * x + y * y < 20**2, 55.0, 0.0)
    return np.column_stack((x.ravel(), y.ravel(), h.ravel()))


def test_channel_bias_precedes_fusion_and_disables_acceptance():
    a = flat()
    b = a.copy()
    b[b[:, 2] > 5, 2] += 0.38
    axis = AxisCalibration([0, 0, 1], [0, 0, 0], [0, 0, 1], 0)
    r = evaluate(
        [Profile(0, "B", b), Profile(0, "A", a)], axis, source="test fixture", step=0.5, radius=25
    )
    p = r.report
    assert p["assessment"] == "review"
    assert p["channel_agreement"]["channels"] == ["A", "B"]
    assert p["channel_agreement"]["bias_mm"] == pytest.approx(-0.38)
    assert any("中位高差" in w for w in p["warnings"])
    assert not p["correction"]["applied"]


def test_disagreement_is_area_balanced_and_distinguishes_occlusion():
    a = flat()
    patch = np.hypot(a[:, 0] - 6, a[:, 1] + 3) < 8
    # No matching return is not physical evidence of zero height.
    stats = compare_channels(np.repeat(a, 2, axis=0), a[~patch])
    assert agreement_notes(stats, 0.05) == []
    b = a.copy()
    b[patch, 2] = 0.0
    # A view of the actual support plane where A measures material must be reviewed.
    stats = compare_channels(np.vstack([a, np.tile(a[~patch], (3, 1))]), b)
    assert stats["over_half_mm_fraction"] > 0.05
    assert any("反光" in m for m in agreement_notes(stats, 0.05))
    a[:, 2] += 0.32
    assert any("基准面" in m for m in agreement_notes(compare_channels(a, a), 0.05))


def test_substantial_unshared_surfaces_require_review():
    a = flat()
    ab = compare_channels(a[a[:, 0] < -1], a[a[:, 0] > 1])
    assert ab["bias_mm"] is None and ab["common_body_cells"] == 0
    assert any("不足" in m for m in agreement_notes(ab, 0.05))


@pytest.mark.parametrize("dz", [0.05, 0.32, 2.5])
@pytest.mark.parametrize("radial", [0.11, 0.42, 1.75])
def test_area_of_last_annulus_and_fractional_top_layer(dz, radial):
    x, y = np.mgrid[-12:12:0.25, -12:12:0.25]
    z = 13.6239
    p = np.stack((x, y, np.full_like(x, z)), axis=-1).reshape(-1, 3)
    value = slice_integral(
        p, radius=10.067, support=0.26, angular_step=3.1, dz=dz, radial_step=radial
    )
    assert value == pytest.approx(np.pi * 10.067**2 * z, rel=1.0e-11)


@pytest.mark.parametrize("size,percent", [(12, 5), (45, 91), (17, 48), (90, 3)])
def test_fan_mesh_preserves_volume_and_watertight_orientations(size, percent):
    rng = np.random.default_rng(size)
    ids = np.arange(size, dtype=float)
    values = rng.uniform(1, 55, size=(size, size))
    values[rng.uniform(0, 100, (size, size)) > percent] = 0.0
    values[0:2, 0:2] = [[4.0, 0.0], [0.0, 29.0]]
    values[size // 2, size // 2] = np.nan
    grid = HeightMap(values, ids, ids, 1.0, 120.0, np.ones((size, size), bool))
    vertices, faces = closed_surface(grid)
    assert signed_volume(vertices, faces) == pytest.approx(grid.volume_mm3, rel=1.0e-12)
    assert signed_volume(vertices + 1e6, faces) == pytest.approx(grid.volume_mm3, rel=1.0e-9)
    assert signed_volume(vertices, faces[:, ::-1]) == pytest.approx(-grid.volume_mm3, rel=1.0e-12)
    edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    ordered, counts = np.unique(edges, axis=0, return_counts=True)
    assert counts.max() == 1
    assert set(map(tuple, ordered)) == set(map(tuple, ordered[:, ::-1]))


def test_fused_narrow_pocket_is_not_treated_as_a_ghost():
    a = flat()
    b = a.copy()
    pocket = (abs(a[:, 0]) < 2) & (abs(a[:, 1]) < 3)
    a[pocket, 2] = 50.0
    axis = AxisCalibration([0, 0, 1], [0, 0, 0], [0, 0, 1], 0)
    res = fuse([Profile(0, "A", a), Profile(0, "B", b)], axis)
    assert np.mean(res[:, 2] == 50.0) > 0
    assert np.sum(res[:, 2] == 50.0) > 0.95 * pocket.sum()


@pytest.mark.parametrize(
    "parameter",
    [
        {"radius": -1},
        {"radius": float("nan")},
        {"bounds": (0, 0, 4, 5)},
        {"dz": 0},
        {"radial_step": 0},
    ],
)
def test_invalid_slice_conditions(parameter):
    with pytest.raises(ValueError):
        slice_integral(flat(), **parameter)


@pytest.mark.parametrize("slope", [0.85, 1.55, 2.0, -2.35])
def test_shifted_sampling_on_a_sloped_face_is_not_drift(slope):
    y, x = np.mgrid[-15:15, -15:15]
    x = 0.8 * (x.ravel() + 0.5)
    y = 0.8 * (y.ravel() + 0.5)

    def cloud(offset, displacement):
        u = (x[:, None] + offset + np.array([-0.13, 0.13])).ravel()
        return np.column_stack([u, np.repeat(y, 2), 45.0 + slope * u + displacement])

    a = cloud(-0.17, 0)
    normal = compare_channels(a, cloud(0.17, 0))
    assert normal["paired_tangent_cells"] >= 700
    assert abs(normal["bias_mm"]) < 1e-8
    assert not agreement_notes(normal, 0.05)
    biased = compare_channels(a, cloud(0.17, 0.32))
    assert biased["bias_mm"] == pytest.approx(-0.32, abs=1.0e-8)
    assert any("中位高差" in w for w in agreement_notes(biased, 0.05))


def test_no_false_clean_report_when_both_channels_too_rough():
    body = flat()
    body[1::2, 2] += 8.0
    info = compare_channels(body, body)
    assert info["common_body_cells"] == 0
    assert any("不足" in w for w in agreement_notes(info, 0.05))
