"""Independent references for the fast CPU path, including hard visibility edges."""

from pathlib import Path
import sys
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.reconstruction import agreement, fusion
from opto3d.utils import metric_kernel as kernel
from opto3d.volume.heightmap import HeightMap
from opto3d.volume.mesh_volume import closed_surface, signed_volume


@pytest.fixture
def native():
    if not kernel.available():
        pytest.skip("Optional metrics library unavailable. Run scripts/build_optics.py")


@pytest.mark.parametrize("shape", [(1, 1), (3, 5), (55, 50), (172, 200)])
@pytest.mark.parametrize("pitch", [0.18, 0.37])
def test_streamed_tetrahedra_match_explicit_mesh(native, shape, pitch):
    rng = np.random.default_rng(314)
    z = rng.uniform(0.001, 119.0, shape)
    if z.size > 1:
        z[rng.random(shape) < 0.27] = 0.0
        z[rng.random(shape) < 0.16] = np.nan
        z[:3, :3] = [[12, 0, 0], [0, 28, np.nan], [np.nan, 0, 72]]
    x = np.arange(shape[1]) * pitch + 1320.9
    y = np.arange(shape[0]) * pitch - 123.5
    grid = HeightMap(z, x, y, pitch, 120.0, np.ones(shape, bool))
    expected = signed_volume(*closed_surface(grid))
    actual = kernel.tetrahedra(grid)
    assert actual == pytest.approx(expected, rel=3e-12, abs=1e-9)
    # NumPy classifies a reversed singleton as contiguous.
    bad = z[:, ::-1] if z.shape[1] > 1 else z.astype(np.float32)
    assert kernel.tetrahedra(HeightMap(bad, x, y, pitch, 120, grid.domain)) is None


def test_bin_moments_tangent_and_half_turns_equal_numpy(native, monkeypatch):
    rng = np.random.default_rng(123)
    p = rng.uniform(-18, 18, (135000, 3))
    p[:, 2] = 40 + 0.15 * p[:, 0] + p[:, 1] * 0.2
    p[::30, 2] += 1.7
    p[::67, 1] = -0.8
    p[::55, 0] = 0
    half = np.arange(len(p)) >= len(p) // 2
    width, cell = agreement.lattice(p, p)
    actual = kernel.moments(p, width, cell)
    assert actual is not None
    ref = agreement.moments(p, width, cell)
    for x, y in zip(actual[:4], ref):
        np.testing.assert_array_equal(x, y)
    with_kernel = {}
    a = agreement._bins(p, width, cell, half, with_kernel, "A")
    monkeypatch.setattr(kernel, "available", lambda: False)
    pure = {}
    b = agreement._bins(p, width, cell, half, pure, "A")
    for x, y in zip(a, b):
        np.testing.assert_array_equal(x, y)
    assert with_kernel == pure


def test_fallback_does_not_index_unbounded_or_malformed_input(native):
    p = np.zeros((100_100, 3))
    assert kernel.moments(p, 0, 0.8) is None
    assert kernel.moments(p, 180, 0.0) is None
    assert kernel.moments(p[::2], 180, 0.8) is None
    assert kernel.moments(p, 50000, 0.8) is None
    for bad in (np.inf, np.nan, -1e12, 1e12):
        p[-1, 0] = bad
        assert kernel.moments(p, 180, 0.8) is None


def _echo_pair(seed):
    rng = np.random.default_rng(seed)
    a = rng.uniform(-54, 54, (66000, 3))
    a[:, 2] = np.sin(a[:, 0] * 0.8) + 30
    b = a + rng.normal(0, 0.025, a.shape)
    ghosts = a[::125].copy()
    ghosts[:, 2] += 9
    return np.vstack((a, ghosts)), b


@pytest.mark.parametrize("radius", [0.15, 0.22, 0.25, 0.38])
def test_cpu_spatial_masks_keep_original_order(native, monkeypatch, radius):
    from opto3d.calibration.axis_calib import AxisCalibration

    a, b = _echo_pair(14)
    axis = AxisCalibration([0, 0, 1], [0, 0, 0], [0, 0, 1], 0)
    profiles = [fusion.Profile(0.0, "a", a), fusion.Profile(0.0, "b", b)]
    monkeypatch.setenv("OPTO3D_COMPUTE", "cpu")
    masks = kernel.conflicts([a, b], radius, 1.0)
    assert masks is not None and np.any(masks[0])
    assert not np.any(masks[1])
    monkeypatch.setattr(kernel, "available", lambda: False)
    expected = fusion.fuse(profiles, axis, xy_radius=radius)
    got = fusion.denoise(np.vstack([a[~masks[0]], b[~masks[1]]]))
    np.testing.assert_array_equal(got, expected)


def test_ties_and_excessive_density_defer_to_scipy(native):
    a, b = _echo_pair(22)
    a = np.vstack((a, [100.0, 0.0, 20.0], [100.0, 0.0, 35.0], [100.0, 0.0, 45.0]))
    b = np.vstack((b, [100.0, 0.0, 20.0], [100.0, 0.0, 35.0]))
    assert kernel.conflicts([a, b], 0.22, 1.0) is None
    assert kernel.conflicts([np.zeros((90000, 3)), b], 0.22, 1.0) is None


def test_native_neighbours_have_a_bounded_exact_fallback(native):
    from opto3d.utils.spatial import index

    p = np.vstack(_echo_pair(44))
    p = np.vstack((p, p[:40], [[115, -115, 95], [-125.5, 115, 55]]))
    trace = {}
    m = kernel.means(p, trace)
    assert trace["cpu_neighbors_index"] == "grid"
    assert np.all(m[-2:] < 0)
    exact = index(p).query(p, k=9, workers=3)[0][:, 1:].mean(1)
    np.testing.assert_allclose(m[m >= 0], exact[m >= 0], rtol=1e-15, atol=0)
    assert kernel.means(np.zeros((120000, 3))) is None


@pytest.mark.parametrize("step", [None, 0.25, 0.5, 1.0])
def test_cpu_sampler_matches_reference_on_ties_and_adaptive_support(native, monkeypatch, step):
    from opto3d.volume.heightmap import SurfaceIndex

    p = np.vstack(_echo_pair(62))
    p = np.vstack([p, [80.125, 0, 12], [79.875, 0, 0], [90, 0, 4], [90, 0, 16]])
    monkeypatch.setenv("OPTO3D_COMPUTE", "cpu")
    rng = np.random.default_rng(277)
    xy = rng.uniform(-56, 56, (127, 1001, 2))
    xy[0, :6] = [[80, 0], [90, 0], [140, 45], [80.375, 0], [126.99, 126.99], [-126.99, 0]]
    reference = SurfaceIndex(p, 120, 0.05, step)
    expected = reference.sample(xy, 0.25)
    trace = {}
    accelerated = SurfaceIndex(p, 120, 0.05, step)
    with accelerated.acceleration(trace):
        actual = accelerated.sample(xy, 0.25)
        assert trace["cpu_surface_index"] == "grid" and trace["surface_cpu_ties"] >= 2
        assert np.isnan(accelerated.sample(np.array([[100, 100]]), 1.5)[0])
        with pytest.raises(ValueError):
            accelerated.sample(np.array([[0.0, np.nan]]), 0.25)
    np.testing.assert_array_equal(actual, expected)
    assert accelerated._cpu is None
