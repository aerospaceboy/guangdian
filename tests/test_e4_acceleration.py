"""Real GPU/CPU equivalence when available, explicit CPU-only fallback everywhere."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d import compute_label
from opto3d.laser import _native, extractor as laser
from opto3d.utils import cuda_driver, cuda_spatial as gpu
from opto3d.utils.spatial import index
from opto3d.reconstruction.fusion import Profile, denoise, fuse
from opto3d.calibration.axis_calib import AxisCalibration
from opto3d.volume.heightmap import SurfaceIndex
from opto3d.volume.pipeline import measure


def cloud(seed, n=120_000):
    rng = np.random.default_rng(seed)
    p = rng.uniform(-30.0, 30.0, (n, 3))
    x, y = p[:, :2].T
    p[:, 2] = 45 + 0.15 * x + 0.3 * y
    p[x * x + (y - 5) ** 2 < 25, 2] = 0
    p[(np.abs(x + 13) < 4) & (np.abs(y - 3) < 6), 2] -= 5
    return p


@pytest.fixture
def cuda(monkeypatch):
    if not gpu.enabled(140_000):
        pytest.skip("GPU explicitly disabled for this pass")
    try:
        driver = cuda_driver.get_driver()
    except cuda_driver.Unavailable as error:
        pytest.skip(f"Optional CUDA kernel unavailable: {error}")
    monkeypatch.setenv("OPTO3D_COMPUTE", "cuda")
    return driver


def test_cpu_selection_never_initializes_cuda(monkeypatch):
    monkeypatch.setenv("OPTO3D_COMPUTE", "cpu")
    monkeypatch.setattr(cuda_driver, "get_driver", lambda: pytest.fail("unexpected probe"))
    p = cloud(1)
    assert gpu.means(p) is None
    assert gpu.conflicts([p, p], 0.22, 1.0) is None
    s = SurfaceIndex(p, 120, 0.05)
    with s.acceleration():
        assert s.sample(np.array([[0, 5]], float), 0.26)[0] == 0
    assert compute_label({}) == "CPU"


def test_no_gpu_and_insufficient_memory_fall_back(monkeypatch):
    monkeypatch.setenv("OPTO3D_COMPUTE", "auto")
    monkeypatch.delenv("OPTO3D_DISABLE_CUDA", raising=False)

    def fail(*a):
        raise cuda_driver.Unavailable("simulated insufficient CUDA memory")

    monkeypatch.setattr(gpu, "workspace", fail)
    p = cloud(31)
    trace = {}
    assert gpu.means(p, trace) is None
    assert gpu.conflicts([p, p], 0.22, 1.0, trace) is None
    s = SurfaceIndex(p, 120, 0.05)
    with s.acceleration(trace):
        assert s.sample(np.array([[0.0, 5.0], [40.0, 50.0]]), 0.26)[0] == 0
    assert set(trace["fallback"]) == {"neighbors", "surface", "echo"}
    assert compute_label({"compute": trace}) == "CPU"


def test_cuda_pairs_with_exact_radius_and_duplicates(cuda):
    rng = np.random.default_rng(81)
    p = cloud(3, 6000)
    p[:, 0] -= 50
    a = np.vstack([p, [[0.25, 0, 0], [0.25, 0, 1.75], [1, 1, 2], [2, 2, 2], [2, 2, 3.1]]])
    b = np.vstack([p + rng.normal(0, 0.022, p.shape), [[0, 0, 0], [1, 1, 2], [2, 2, 2]]])
    trace = {}
    masks = gpu.conflicts([a, b], 0.25, 1.0, trace)
    assert trace["echo"] == "cuda"
    for points, other, m in ((a, b, masks[0]), (b, a, masks[1])):
        ok = np.isfinite(index(other).query(points, distance_upper_bound=0.25)[0])
        isolated = index(points).query_ball_point(points, 0.4, return_length=True) < 4
        good = points[ok]
        d, ids = index(good[:, :2], dimensions=2).query(points[:, :2])
        expected = (~ok) & isolated & (d < 0.25) & (abs(points[:, 2] - good[ids, 2]) > 1.0)
        assert np.array_equal(m, expected)
    assert masks[0][-1]
    a = np.array([[0.125, 0, 3], [-0.125, 0, 6], [0, 0, 3.5]])
    trace = {}
    assert gpu.conflicts((a, a[:2]), 0.2, 1.0, trace) is None
    assert trace["echo_cpu_ties"]


@pytest.mark.parametrize("step", [None, 0.25, 0.5, 1.0])
def test_queries_include_ties_and_unmeasured_cells(cuda, step):
    rng = np.random.default_rng(71)
    p = cloud(30)
    extra = [[80.125, 0, 20], [79.875, 0, 0], [100, 3, 12], [100, 3, 45], [-124.0, 0, 10]]
    p = np.vstack([p, extra])
    xy = rng.uniform(-32, 32, (400_007, 2))
    xy[:7] = [[80, 0], [100, 3], [60, 60], [-124, 0], [0, 5], [80.375, 0], [125, 1]]
    s = SurfaceIndex(p, 120, 0.05, step)
    expected = s.sample(xy, 0.25)
    trace = {}
    g = SurfaceIndex(p, 120, 0.05, step)
    with g.acceleration(trace):
        actual = g.sample(xy, 0.25)
        tiled = g.sample(xy[:3000].reshape(3, 1000, 2), 0.25)
    assert np.array_equal(actual, expected, equal_nan=True)
    assert np.array_equal(tiled.ravel(), expected[:3000], equal_nan=True)
    assert trace["surface_cpu_ties"] >= 2 and trace["surface"] == "cuda"
    assert g._queries is None and np.isnan(actual[2]) and actual[4] == 0.0


def test_robust_cutoff_cpu_tail_and_parallel_contexts(cuda, monkeypatch):
    p = cloud(772, 100_000)
    p = np.vstack([p, p[:20], [[80, 80, 30], [110, -80, 70]]])
    ref = index(p).query(p, k=9, workers=3)[0][:, 1:].mean(1)

    def run():
        t = {}
        m = gpu.means(p, t)
        assert t["neighbors"] == "cuda"
        valid = m >= 0
        assert not valid[-2:].any()
        assert np.count_nonzero(valid) > 99_990
        np.testing.assert_allclose(m[valid], ref[valid], rtol=1e-15, atol=0)

    with ThreadPoolExecutor(2) as pool:
        results = [pool.submit(run) for _ in range(2)]
        for task in results:
            task.result()
    t = {}
    actual = denoise(p, compute=t)
    monkeypatch.setenv("OPTO3D_COMPUTE", "cpu")
    assert t["neighbors_cpu_tail"] == 2
    assert np.array_equal(actual, denoise(p))


def test_gpu_rejects_invalid_or_quadratic_bins(cuda):
    for p in (
        np.zeros((9000, 3)),
        np.array([[0.0, np.nan, 0.0]]),
        np.array([[124.0, 0.0, 0.0]]),
    ):
        with pytest.raises(cuda_driver.Unavailable):
            gpu.means(p)
    assert gpu.means(cloud(8, 8000)) is not None


def test_fused_cloud_and_three_volumes_exact(cuda, monkeypatch):
    axis = AxisCalibration([0, 0, 1], [0, 0, 0], [0, 0, 1], 0)
    profiles = []
    for channel, seed in zip("AB", (92, 36)):
        a = cloud(seed)
        a = np.vstack([a, a[::1000] + [0.0, 0.0, 12.0]])
        profiles.append(Profile(0, channel, a))

    def result(trace):
        points = fuse(profiles, axis, compute=trace)
        grids = []
        value = measure(
            points, step_deg=0.5, bounds=(-32, 32, -32, 32), on_grid=grids.append, compute=trace
        )
        return points, value, grids[0].values

    trace = {}
    points, volumes, grid = result(trace)
    assert compute_label({"compute": trace}) == "CUDA + CPU"
    monkeypatch.setenv("OPTO3D_COMPUTE", "cpu")
    p, v, g = result({})
    assert np.array_equal(points, p) and np.array_equal(grid, g, equal_nan=True)
    assert volumes == v


@pytest.mark.parametrize(
    "seed,alpha,shape",
    [
        (19, 0.9, (1080, 1440)),
        (37, 0.375, (523, 768)),
        (9, 0.0, (512, 512)),
        (4, 1.0, (625, 576)),
    ],
)
def test_fused_sensor_matches_opencv_at_every_seam(seed, alpha, shape):
    rng = np.random.default_rng(seed)
    dark, a, b = rng.integers(0, 256, (3, *shape, 3), dtype=np.uint8)
    cfg = laser.LaserExtractionConfig(red_dominance_alpha=alpha)
    prepared = _native.prepare((a, b), dark, cfg)
    if prepared is None:
        pytest.skip("AVX2/FMA accelerator absent or unlike this OpenCV build")
    base = laser._differences((a, b), dark, cfg)
    for original, actual, hist in zip(base, *prepared):
        np.testing.assert_array_equal(original, actual)
        np.testing.assert_array_equal(
            hist, np.bincount(original.astype("u1").ravel(), minlength=256)
        )
        assert laser._otsu_level(original) == laser._otsu_level(actual, hist)
    assert _native.prepare((a[:, ::-1],), dark, cfg) is None
    assert _native.prepare((a,), dark[:-1], cfg) is None


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4, 5])
def test_threshold_runs_are_eight_connected(seed, monkeypatch):
    rng = np.random.default_rng(seed)
    data = rng.choice(
        np.array([0.0, 23.9, 24.0, 200.0], np.float32),
        size=(363, 721),
        p=[0.75, 0.15, 0.05, 0.05],
    )
    data[41, 40:50] = 24
    data[42, 50:60] = 24
    data[100, 0:5] = data[102, 0:12] = data[104, -14:] = 24
    cfg = laser.LaserExtractionConfig(
        use_otsu=False, min_abs_threshold=24.0, min_component_area=15
    )
    if seed == 5:
        data[:, ::2] = 200
        data[:, 1::2] = 0  # Too many runs: exercise dense fallback.
    if seed == 4:
        data = data[:, ::-1]
    actual, level = laser._build_adaptive_mask(data, cfg)
    monkeypatch.setattr(_native, "library", lambda: None)
    expected, ref = laser._build_adaptive_mask(data, cfg)
    assert level == ref
    np.testing.assert_array_equal(actual, expected)


@pytest.mark.parametrize("w", [32, 33, 63, 64, 67, 175, 236, 1440])
def test_sparse_derivatives_every_scalar_tail_border_and_band(w):
    rng = np.random.default_rng(1309 + w)
    image = rng.uniform(0, 250, (195, w)).astype(np.float32)
    mask = (rng.uniform(size=image.shape) < 0.05).astype(np.uint8)
    mask[::64, :] = 1
    mask[63::64, 0] = 1
    mask[64:128, : w // 3] = 0
    mask[128:192, -w // 4 :] = 0
    mask[-1, -1] = 255
    expected = [np.concatenate(v) for v in zip(*laser._ridge_bands(image, mask, 3.0))]
    actual = _native.ridges(image, mask, 3.0)
    if actual is None:
        pytest.skip("No compatible AVX2/FMA derivative kernel")
    for a, b in zip(actual, expected):
        np.testing.assert_array_equal(a, b)
    assert _native.ridges(image, mask, 2.99) is None
    assert _native.ridges(image[:, ::-1], mask[:, ::-1], 3.0) is None


def test_dual_sparse_views_do_not_mix_frames(monkeypatch):
    from opto3d.station.scene import Simulator

    scene = Simulator()
    cfg = laser.LaserExtractionConfig(
        scan_axis="all_ridge", steger_sigma=3.0, red_dominance_alpha=0.9
    )

    def sample(i):
        dark, a, b = scene.triplet(
            3.5 + i * 41.125, ("A_cone", "B_pockets", "C_freeform")[i % 3]
        )
        return laser.extract_dual_centerlines(a, b, dark, cfg)

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(sample, range(6)))
    monkeypatch.setattr(_native, "library", lambda: None)
    for i, views in enumerate(results):
        for expected, actual in zip(sample(i), views):
            for attr in ("diff_map", "mask", "points_xy", "intensities", "threshold_used"):
                np.testing.assert_array_equal(getattr(actual, attr), getattr(expected, attr))
