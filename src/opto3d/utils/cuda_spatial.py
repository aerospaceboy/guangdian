"""Exact metric search for V3.5 scans. See native/spatial.cu.

Index only bounded, finite XYZ points. Empty neighborhoods, ties and hard
support radii have the same semantics as the existing scipy.spatial queries.
"""

from __future__ import annotations

from contextlib import contextmanager
import os

import numpy as np
from .cuda_driver import P, Unavailable, workspace

CELLS = 1024 * 1024
CHUNK = 400_000


def enabled(n):
    mode = os.getenv("OPTO3D_COMPUTE", "auto").lower()
    if mode == "cpu" or os.getenv("OPTO3D_DISABLE_CUDA") == "1":
        return False
    return 0 < n <= 4_000_000 and (n >= 100_000 or mode == "cuda")


def failure(trace, stage, exc):
    if trace is not None:
        trace.setdefault("fallback", {})[stage] = str(exc)
    if os.getenv("OPTO3D_COMPUTE", "auto").lower() == "cuda":
        raise exc


def success(trace, stage, w):
    if trace is not None:
        trace["device"] = w.api.name
        trace[stage] = "cuda"


class Grid:
    """Indices are stable for the lifetime of one workspace."""

    def __init__(self, w, points):
        data = np.ascontiguousarray(points, np.float64)
        n = len(data)
        if data.shape != (n, 3) or not 0 < n <= 4_000_000:
            raise Unavailable("Cloud outside accelerator limits")
        self.w, self.n = w, n
        raw = w.upload(data)
        bins = w.alloc(4 * (CELLS + 1), zero=True)
        flag = w.alloc(4, zero=True)
        w.call("count_cells", n, raw, n, bins, flag)
        if w.pull(flag, 1, np.uint32)[0]:
            raise Unavailable("Cloud too dense or outside the spatial index")
        sums = w.alloc(4 * 1024)
        w.call("prefix", CELLS, bins, sums, block=1024)
        w.call("prefix", 1024, sums, P(), block=1024)
        w.call("add_blocks", CELLS, bins, sums, block=1024)
        self.xyz, self.ids, self.bins = w.alloc(data.nbytes), w.alloc(4 * n), bins
        w.call("order_cells", n, raw, n, bins, self.xyz, self.ids)

    def pairs(self, other, radius, gap):
        result = self.w.alloc(self.n)
        self.w.call(
            "paired",
            self.n,
            self.xyz,
            self.n,
            self.ids,
            self.bins,
            other.xyz,
            other.bins,
            float(radius),
            result,
        )
        drop = self.w.alloc(self.n)
        self.w.call(
            "conflicts",
            self.n,
            self.xyz,
            self.n,
            self.ids,
            self.bins,
            result,
            float(radius),
            float(gap),
            drop,
        )
        mask = self.w.pull(drop, self.n, np.uint8)
        if (mask == 2).any():
            return None
        return mask.astype(bool)


def conflicts(data, radius, gap, trace=None):
    n = sum(map(len, data))
    if not enabled(n) or not 0 < radius <= 1.0:
        return None
    try:
        with workspace(56 * n + 10 * 1024**2) as w:
            left, right = (Grid(w, p) for p in data)
            result = (left.pairs(right, radius, gap), right.pairs(left, radius, gap))
        if any(x is None for x in result):
            if trace is not None:
                trace["echo_cpu_ties"] = True
            return None
        success(trace, "echo", w)
        return result
    except Unavailable as exc:
        failure(trace, "echo", exc)
        return None


def means(points, trace=None):
    n = len(points)
    if not enabled(n):
        return None
    try:
        with workspace(60 * n + 5 * 1024**2) as w:
            g = Grid(w, points)
            out = w.alloc(8 * n)
            w.call("mean_eight", n, g.xyz, n, g.ids, g.bins, out)
            result = w.pull(out, n, np.float64)
        success(trace, "neighbors", w)
        return result
    except Unavailable as exc:
        failure(trace, "neighbors", exc)
        return None


class Queries:
    """Reuse one grid across the three independent integration lattices."""

    def __init__(self, w, points):
        self.grid = Grid(w, points)
        self.w = w
        self.xy = w.alloc(CHUNK * 16)
        self.out = w.alloc(CHUNK * 4)
        self.dist = w.alloc(CHUNK * 8)

    def samples(self, grid, bound, support, angular):
        if not 0 < support <= bound <= 1:
            return None
        params = grid.packed()
        if params is None:
            return None
        self.w.copy(self.xy, params)
        rows, cols = grid.shape
        z = np.empty(rows * cols)
        for start in range(0, len(z), CHUNK):
            n = min(CHUNK, len(z) - start)
            self.w.call(
                "sample_grid",
                n,
                self.grid.xyz,
                self.grid.bins,
                self.xy,
                start,
                n,
                cols,
                rows,
                int(grid.area is not None),
                float(grid.radius2),
                float(bound),
                float(support),
                float(angular),
                self.dist,
            )
            z[start : start + n] = self.w.pull(self.dist, n, np.float64)
        return z.reshape(rows, cols)

    def nearest(self, xy, bound):
        points = np.ascontiguousarray(xy, dtype=np.float64)
        if points.shape[-1:] != (2,) or not 0 < bound <= 1.0:
            raise Unavailable("Unsupported sample grid")
        if not np.isfinite(points).all():
            raise ValueError("Non-finite sampling coordinates")
        shape = points.shape[:-1]
        xy = points.reshape(-1, 2)
        d = np.empty(len(xy), np.float64)
        ids = np.empty(len(xy), np.int32)
        g = self.grid
        for i in range(0, len(xy), CHUNK):
            sl = slice(i, i + CHUNK)
            n = len(xy[sl])
            self.w.copy(self.xy, xy[sl])
            self.w.call(
                "nearest_xy",
                n,
                g.xyz,
                g.ids,
                g.bins,
                self.xy,
                n,
                float(bound),
                self.out,
                self.dist,
            )
            ids[sl] = self.w.pull(self.out, n, np.int32)
            d[sl] = self.w.pull(self.dist, n, np.float64)
        d[d < 0] = np.inf
        ids[ids == -1] = g.n
        return d.reshape(shape), ids.reshape(shape)


@contextmanager
def sampler(points):
    with workspace(52 * len(points) + 18 * 1024**2) as w:
        yield Queries(w, points)
