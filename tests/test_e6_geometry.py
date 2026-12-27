"""Exact numerical contracts for implicit grids and reconstruction shortcuts."""

from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.reconstruction import fusion
from opto3d.utils import metric_kernel, cuda_driver, cuda_spatial
from opto3d.utils.spatial import SampleGrid
from opto3d.volume.heightmap import SurfaceIndex, heightmap, surface_samples
from opto3d.volume.mesh_volume import mesh_volume, closed_surface, signed_volume
from opto3d.volume.pipeline import measure
from opto3d.volume.slice_integral import slice_integral, _radial_samples


def enable(monkeypatch, device):
    monkeypatch.setenv("OPTO3D_COMPUTE", device)
    if device == "cuda":
        if not cuda_spatial.enabled(110000):
            pytest.skip("CUDA disabled")
        try:
            cuda_driver.get_driver()
        except cuda_driver.Unavailable as exc:
            pytest.skip(str(exc))
    elif not metric_kernel.available() or not metric_kernel._integrals():
        pytest.skip("Build E6 native kernels first")


def test_cuda_sparse_edges_request_bounded_tree_fallback(monkeypatch):
    enable(monkeypatch, "cuda")
    coords = [-124.0, 123.99999999]
    points = np.array(
        [[x, y, 1.0] for x in coords for y in coords] + [[0.0, 123.99, 0.0], [0.0, -124.0, 7.0]]
    )
    m = cuda_spatial.means(points, {})
    np.testing.assert_array_equal(m, -np.ones(len(points)))
    # The device is still usable after the four corner searches.
    assert np.all(cuda_spatial.means(np.zeros((15, 3))) == 0)


@pytest.mark.parametrize("device", ["cpu", "cuda"])
@pytest.mark.parametrize("step", [None, 0.25, 0.5, 1.0])
def test_cartesian_polar_and_adaptive_ties_match_explicit_scipy(monkeypatch, device, step):
    enable(monkeypatch, device)
    rng = np.random.default_rng(349)
    p = rng.uniform(-41, 41, (115000, 3))
    p[:, 2] = 44 + np.sin(p[:, 0])
    p[np.hypot(p[:, 0] - 1, p[:, 1] + 2) < 5, 2] = 0
    p = p[np.hypot(p[:, 0] + 11, p[:, 1] - 5) > 2]
    p = np.vstack([p, [[80.3125, 0, 30], [80, 0.3125, 30], [70, 0, 24], [70, 0, 3]]])
    s = SurfaceIndex(p, 120, 0.05, step)
    t = SurfaceIndex(p, 120, 0.05, step)
    x, y = np.array([80.0, 70.0, 1.0, -11.0, 200.0]), np.array([0.0, -2.0, 5.0])
    lo, area, u = _radial_samples(55, 0.12, 1033)
    phi = (np.arange(len(u)) + 0.5) * 2 * np.pi / len(u)
    polar = SampleGrid(lo, u, area=area, directions=np.c_[np.cos(phi), np.sin(phi)])
    raster = SampleGrid(np.arange(-42, 42, 0.125), np.arange(-50, 50, 0.125), 37**2)
    trace = {}
    with t.acceleration(trace):
        for grid in (SampleGrid(x, y), polar, raster):
            iy, ix = np.indices(grid.shape)
            xy = grid.coordinates(iy.ravel(), ix.ravel())
            z = s.sample(xy, 0.26).reshape(grid.shape)
            z[(xy**2).sum(1).reshape(grid.shape) > grid.radius2] = np.nan
            actual = t.sample_grid(grid, 0.26)
            np.testing.assert_array_equal(actual, z)
        assert trace["surface_grid"] == "implicit"
        assert trace["surface_cpu_ties"] >= 1
        if step in (0.5, 1.0):
            assert trace["surface_cpu_ties"] >= 2


@pytest.mark.parametrize("device", ["cpu", "cuda"])
def test_full_plate_is_still_observed_and_dark_hole_remains_unknown(monkeypatch, device):
    enable(monkeypatch, device)
    x, y = np.meshgrid(np.arange(-32, 32, 0.16), np.arange(-32, 32, 0.16))
    z = np.where(np.hypot(x - 1, y + 1) < 12, 30.0, 0.0)
    z[np.hypot(x - 4, y + 6) < 2] = 0
    z[(abs(x + 3) < 3) & (abs(y + 1) < 2)] = 22
    inside = np.hypot(x + 4, y - 6) > 1.5
    points = np.c_[x[inside], y[inside], z[inside]]
    kw = dict(radius=30.0, bounds=(-30, 30, -30, 30), step_deg=0.5, pitch=0.24)
    trace = {}
    output = []
    actual = measure(points, **kw, on_grid=output.append, compute=trace)
    assert trace["surface_grid"] == "implicit"
    monkeypatch.setenv("OPTO3D_COMPUTE", "cpu")
    monkeypatch.setenv("OPTO3D_DISABLE_METRICS", "1")
    ref = []
    exact = measure(points, **kw, on_grid=ref.append)
    grid = output[0]
    np.testing.assert_array_equal(grid.values, ref[0].values)
    assert actual.height_mm3 == exact.height_mm3 and actual.slices_mm3 == exact.slices_mm3
    assert actual.mesh_mm3 == pytest.approx(exact.mesh_mm3, rel=1.0e-12)

    def at(x, y):
        return grid.values[np.argmin(abs(grid.y - y)), np.argmin(abs(grid.x - x))]

    assert at(4, -6) == 0 and at(-3, -1) == 22 and at(27, 1) == 0
    assert np.isnan(at(-4, 6)) and actual.missing_fraction > 0


def test_annuli_and_mesh_pruning_equal_unpruned_reference(monkeypatch):
    x, y = np.meshgrid(np.arange(-29.0, 29.0, 0.18), np.arange(-29.0, 29.0, 0.18))
    p = np.c_[x.ravel(), y.ravel(), np.where(x * x + y * y < 70, 18.0, 0.0).ravel()]
    p = np.vstack([p, [14.9999, 0, 2], [15.015, 0, 7]])
    # Include a partial last annulus, an explicit crop and loose angular support.
    s = SurfaceIndex(p, 120, 0.05, 1.0)
    for bounds in [(-32, 32, -32, 32), (-6, 9, -12, 7)]:
        opt = dict(radius=27.78, bounds=bounds)
        val = slice_integral(s, **opt, radial_step=0.13, angular_step=0.11)
        with monkeypatch.context() as c:
            c.setattr(SurfaceIndex, "positive_reach", lambda *a: np.inf)
            c.setattr(metric_kernel, "available", lambda: False)
            assert val == slice_integral(s, **opt, radial_step=0.13, angular_step=0.11)
        assert mesh_volume(s, pitch=0.29, **opt) == pytest.approx(
            signed_volume(*closed_surface(heightmap(s, pitch=0.29, **opt))), rel=2.0e-12
        )


@pytest.mark.parametrize("n", [201, 202])
@pytest.mark.parametrize("sigma", [0.0, 1.0, 4.0, 10.0])
def test_statistical_shortcut_is_exact_even_at_majority_boundary(monkeypatch, n, sigma):
    rng = np.random.default_rng(111)
    points = rng.normal(size=(n, 3))
    monkeypatch.setattr(cuda_spatial, "means", lambda *a: distances.copy())
    for inside in [0, n // 2, n // 2 + 1, n - 2, n]:
        distances = rng.uniform(0.1, 0.16, n)
        distances[inside:] = rng.uniform(0.45, 0.98, n - inside)
        median = np.median(distances)
        limit = max(0.6, median + sigma * 1.4826 * np.median(abs(distances - median)))
        np.testing.assert_array_equal(
            fusion.denoise(points, sigma=sigma), points[distances <= limit]
        )


def test_profile_normalization_is_private_and_validates_before_clipping(monkeypatch):
    enable(monkeypatch, "cpu")
    p = np.array([[1.0, 2.0, -0.06], [2, 3, -0.05], [5, 6, 0.05], [2, 4, 120.05]])
    saved = p.copy()
    s = SurfaceIndex(p, 120, 0.05)
    np.testing.assert_array_equal(s.points, surface_samples(p, 120, 0.05))
    np.testing.assert_array_equal(p, saved)
    for invalid in (120.051, np.inf, np.nan):
        p[-1, 2] = invalid
        with pytest.raises(ValueError):
            SurfaceIndex(p, 120, 0.05)
    assert metric_kernel.clip_profile(saved[::-1], 50) is None
    q = np.array([[0, 3, 2], [0, 3.0000001, 1], [np.nan, 2, 1], [1, 0, np.inf], [0, 0, 3]], float)
    np.testing.assert_array_equal(metric_kernel.clip_profile(q, 3), [[0, 3, 2], [0, 0, 3]])
    for bad in (
        SampleGrid(np.arange(2), np.arange(4), area=np.ones(2)),
        SampleGrid(np.arange(2), np.arange(4), area=np.ones(3), directions=np.ones((4, 2))),
        SampleGrid(np.array([np.nan]), np.arange(3)),
    ):
        assert bad.packed() is None


def test_parallel_classification_matches_serial_and_rejects_partial_bins(monkeypatch):
    enable(monkeypatch, "cpu")
    rng = np.random.default_rng(142)
    a = rng.uniform(-78, 78, (177001, 3))
    a[:, 2] = 35 + 0.1 * a[:, 0]
    b = a + rng.normal(0, 0.02, a.shape)
    a = np.vstack([a, a[::1000] + [0, 0, 5.7]])
    monkeypatch.setattr(metric_kernel, "MAX_WORKERS", 6)
    parallel = metric_kernel.conflicts((a, b), 0.22, 1.0)
    assert parallel is not None and np.count_nonzero(parallel[0]) > 50
    # A second invalid index cannot leak the first one or produce a partial mask.
    assert metric_kernel.conflicts((a, np.zeros_like(b)), 0.22, 1.0) is None
    monkeypatch.setattr(metric_kernel, "MAX_WORKERS", 1)
    serial = metric_kernel.conflicts((a, b), 0.22, 1.0)
    for new, ref in zip(parallel, serial):
        np.testing.assert_array_equal(new, ref)
