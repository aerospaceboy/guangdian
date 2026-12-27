"""Optional E5 CPU kernels. Returning None requests the NumPy/SciPy reference."""

import ctypes as ct
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import lru_cache
import os
import numpy as np

from .spatial import MAX_WORKERS

_PTR = ct.c_void_p
_DBL = ct.c_double
_U32 = ct.c_uint32
_INT = ct.c_int
_SIZE = ct.c_size_t


@lru_cache(maxsize=1)
def _library():
    from opto3d.laser._native import library

    pixel = library()
    if pixel is None:
        return None
    lib, _ = pixel
    try:
        lib.opt_metric_abi.argtypes = []
        lib.opt_metric_abi.restype = _INT
        if lib.opt_metric_abi() != 2:
            return None
        lib.opt_moments.argtypes = [_PTR, _SIZE, _INT, _DBL, _PTR, _PTR, _PTR]
        lib.opt_moments.restype = _INT
        lib.opt_scatter.argtypes = [_PTR, _SIZE, _PTR, _INT] + [_PTR] * 9
        lib.opt_scatter.restype = _INT
        lib.opt_conflicts.argtypes = [_PTR, _U32, _PTR, _U32, _DBL, _DBL, _PTR, _PTR]
        lib.opt_conflicts.restype = _INT
        lib.opt_fan_volume.argtypes = [_PTR, _INT, _INT, _DBL, _PTR, _PTR]
        lib.opt_fan_volume.restype = _DBL
        lib.opt_grid_new.argtypes = [_PTR, _U32]
        lib.opt_grid_new.restype = _PTR
        lib.opt_grid_free.argtypes = [_PTR]
        lib.opt_grid_free.restype = None
        lib.opt_grid_means.argtypes = [_PTR, _U32, _U32, _PTR]
        lib.opt_grid_means.restype = None
        lib.opt_grid_nearest.argtypes = [_PTR, _U32, _U32, _PTR, _DBL, _PTR, _PTR]
        lib.opt_grid_nearest.restype = None
    except AttributeError:
        return None
    return lib


def available():
    return (
        os.environ.get("OPTO3D_DISABLE_METRICS") != "1"
        and os.environ.get("OPTO3D_DISABLE_NATIVE") != "1"
        and _library() is not None
    )


def _array(a, shape, dtype=np.float64):
    return (
        isinstance(a, np.ndarray)
        and a.shape == shape
        and a.dtype == dtype
        and a.flags.c_contiguous
        and a.flags.aligned
    )


def _points(p):
    return _array(p, (len(p), 3)) and 0 < len(p) <= 4_000_000


def conflicts(data, radius, gap):
    a, b = data
    if not (
        50_000 <= len(a) + len(b) <= 4_000_000
        and 0 < radius <= 0.5
        and _points(a)
        and _points(b)
        and available()
    ):
        return None
    da = np.empty(len(a), bool)
    db = np.empty(len(b), bool)
    if not _library().opt_conflicts(
        a.ctypes.data, len(a), b.ctypes.data, len(b), radius, gap, da.ctypes.data, db.ctypes.data
    ):
        return None
    return da, db


def moments(p, width, cell):
    if not (
        isinstance(width, (int, np.integer))
        and 4 <= width <= 1024
        and 0 < cell < np.inf
        and _points(p)
        and available()
    ):
        return None
    width = int(width)
    n = np.zeros(width * width, np.int64)
    sums = np.zeros((4, len(n)), np.float64)
    ids = np.empty(len(p), np.int32)
    if not _library().opt_moments(
        p.ctypes.data, len(p), width, cell, ids.ctypes.data, n.ctypes.data, sums.ctypes.data
    ):
        return None
    sums /= np.maximum(n, 1)
    x, y, mean, var = sums
    var -= mean**2
    return ids, n, mean, var, x, y


def scatter(p, ids, x, y, mean, sx, sy, half):
    """Accumulate residuals once in observation order for total and both half turns."""
    m = len(mean)
    planes = (x, y, mean, sx, sy)
    if not (
        0 < m <= 1024**2
        and _points(p)
        and _array(ids, (len(p),), np.int32)
        and all(_array(v, (m,)) for v in planes)
        and (half is None or _array(half, (len(p),), np.bool_))
        and available()
    ):
        return None
    square = np.zeros(m)
    n = stats = None
    if half is not None:
        n = np.zeros((2, m), np.int64)
        stats = np.zeros((2, 2, m))
    arrays = (*planes, half, square, n, stats)
    if not _library().opt_scatter(
        p.ctypes.data,
        len(p),
        ids.ctypes.data,
        m,
        *(v.ctypes.data if v is not None else None for v in arrays),
    ):
        return None
    return square, n, stats


def tetrahedra(grid):
    values = grid.values
    rows, cols = values.shape
    if not (
        0 < rows * cols <= 16_000_000
        and _array(values, (rows, cols))
        and _array(grid.x, (cols,))
        and _array(grid.y, (rows,))
        and available()
    ):
        return None
    result = _library().opt_fan_volume(
        values.ctypes.data, cols, rows, grid.pitch, grid.x.ctypes.data, grid.y.ctypes.data
    )
    return result if result > 0 and np.isfinite(result) else None


class _Queries:
    """Keep one index and one bounded worker pool for all three lattices."""

    def __init__(self, handle, pool):
        self.handle = handle
        self.pool = pool

    def run(self, fn, n, *args):
        if not self.handle:
            raise RuntimeError("Released spatial index")

        def batch(start, stop):
            # Keep the NumPy owners alive even if the calling thread is interrupted.
            fn(
                self.handle,
                start,
                stop,
                *(v.ctypes.data if isinstance(v, np.ndarray) else v for v in args),
            )

        if n < 30_000:
            batch(0, n)
            return
        stop = max(10_000, (n + 39) // 40)
        jobs = [self.pool.submit(batch, i, min(n, i + stop)) for i in range(0, n, stop)]
        for job in jobs:
            job.result()

    def nearest(self, xy, bound):
        q = np.require(xy, dtype=np.float64, requirements=["C", "A"])
        if q.shape[-1:] != (2,) or not np.isfinite(q).all() or not 0 < bound <= 1.0:
            raise ValueError("Invalid CPU surface query")
        if q.size // 2 > 32_000_000:
            raise ValueError("Oversized CPU surface query")
        dist = np.empty(q.shape[:-1])
        ids = np.empty(q.shape[:-1], np.int32)
        self.run(_library().opt_grid_nearest, ids.size, q, float(bound), dist, ids)
        return dist, ids


@contextmanager
def sampler(points):
    if not _points(points) or len(points) < 100_000 or not available():
        yield None
        return
    lib = _library()
    handle = lib.opt_grid_new(points.ctypes.data, len(points))
    if not handle:
        yield None
        return
    queries = None
    try:
        with ThreadPoolExecutor(
            max_workers=min(MAX_WORKERS, 10), thread_name_prefix="metric"
        ) as pool:
            queries = _Queries(handle, pool)
            yield queries
    finally:
        if queries is not None:
            queries.handle = None
        lib.opt_grid_free(handle)


def means(points, trace=None):
    with sampler(points) as q:
        if q is None:
            return None
        out = np.empty(len(points))
        q.run(_library().opt_grid_means, len(points), out)
        if trace is not None:
            trace["cpu_neighbors_index"] = "grid"
        return out
