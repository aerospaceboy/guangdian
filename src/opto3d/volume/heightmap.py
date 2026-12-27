"""Nearest measured surface with a bounded footprint. Unknown cells remain NaN."""

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from functools import cached_property
import numpy as np
from opto3d.utils.spatial import index, workers, SampleGrid
from opto3d.utils import cuda_spatial, metric_kernel


@dataclass
class HeightMap:
    values: np.ndarray
    x: np.ndarray
    y: np.ndarray
    pitch: float
    limit_mm: float
    domain: np.ndarray

    @property
    def volume_mm3(self):
        return float(np.nansum(self.values) * self.pitch**2)

    @property
    def missing_fraction(self):
        return float(self._missing / np.count_nonzero(self.domain))

    @property
    def _missing(self):
        return np.count_nonzero(np.isnan(self.values) & self.domain)

    @property
    def missing_bound_mm3(self):
        """Worst-case missing volume, excluding other measurement errors."""
        return float(self._missing * self.pitch**2 * self.limit_mm)


def surface_samples(points, limit_mm=120.0, base_tol=0.05):
    p = np.asarray(points, float)
    if p.ndim != 2 or p.shape[1] != 3 or not len(p) or not np.isfinite(p).all():
        raise ValueError("Expected nonempty finite Nx3 table-frame cloud")
    if (
        not np.isfinite([limit_mm, base_tol]).all()
        or limit_mm <= 0
        or base_tol < 0
        or base_tol >= limit_mm
        or p[:, 2].max() > limit_mm + base_tol
    ):
        raise ValueError("Check height limit and platform calibration")
    p = p[p[:, 2] >= -base_tol]
    if not len(p):
        raise ValueError("All samples below baseline")
    p[p[:, 2] <= base_tol, 2] = 0.0
    return p


class SurfaceIndex:
    """Build the immutable XY lookup once, without sharing either integration grid."""

    def __init__(self, points, limit_mm, base_tol, step_deg=None):
        prepared = metric_kernel.surface_samples(points, limit_mm, base_tol)
        if prepared is None:
            self.points = surface_samples(points, limit_mm, base_tol)
            self.z = np.r_[self.points[:, 2], np.nan]
            r2 = np.square(self.points[:, :2]).sum(1)
            self.radius = np.sqrt(r2.max())
            self.raised_radius = np.sqrt(r2[self.z[:-1] > 0].max(initial=0))
        else:
            self.points, self.z, (self.radius, self.raised_radius) = prepared
        self._queries = self._cpu = self._trace = None
        self.limit_mm, self.base_tol = limit_mm, base_tol
        self.sin_half_step = 0.0
        if step_deg is not None:
            if not 0 < step_deg <= 1.001:
                raise ValueError("Invalid acquisition step")
            # Search may grow across the gap between two angular samples.
            # It must not grow along a stripe across an unobserved pit.
            self.sin_half_step = np.sin(np.deg2rad(step_deg) / 2)
        self.max_distance = np.hypot(0.16, 90 * self.sin_half_step)

    def positive_reach(self, support):
        """Conservative limit for positive contributions, never for missing-data tests."""
        return self.raised_radius + max(support, self.max_distance)

    @cached_property
    def tree(self):
        return index(self.points[:, :2], dimensions=2)

    @contextmanager
    def acceleration(self, trace=None):
        with ExitStack() as stack:
            try:
                if cuda_spatial.enabled(len(self.points)):
                    self._queries = stack.enter_context(cuda_spatial.sampler(self.points))
                    self._trace = trace
            except cuda_spatial.Unavailable as exc:
                cuda_spatial.failure(trace, "surface", exc)
            if self._queries is None:
                self._cpu = stack.enter_context(metric_kernel.sampler(self.points))
                self._trace = trace
            try:
                yield
            finally:
                self._queries = self._cpu = self._trace = None

    def _nearest(self, xy, bound):
        engine = self._queries or (self._cpu if 0 < bound <= 1.0 else None)
        if engine is not None:
            try:
                d, ids = engine.nearest(xy, bound)
                ties = ids == -2
                if ties.any():
                    # Equal XY distances can refer to different heights at
                    # a step. Reproduce scipy's own tie decision exactly.
                    d[ties], ids[ties] = self.tree.query(xy[ties], distance_upper_bound=bound)
                    if self._trace is not None:
                        self._trace["surface_cpu_ties"] = self._trace.get(
                            "surface_cpu_ties", 0
                        ) + int(ties.sum())
                if self._queries is not None:
                    cuda_spatial.success(self._trace, "surface", self._queries.w)
                elif self._trace is not None:
                    self._trace["cpu_surface_index"] = "grid"
                return d, ids
            except cuda_spatial.Unavailable as exc:
                cuda_spatial.failure(self._trace, "surface", exc)
                if self._trace is not None:
                    self._trace["surface"] = "cpu"
                self._queries = None
        return self.tree.query(xy, distance_upper_bound=bound, workers=workers(xy.size // 2))

    def sample_grid(self, grid, support):
        """Try implicit lookup. On a tie, replay just those cells by the reference rule."""
        engine = self._queries or self._cpu
        if engine is None:
            return None
        bound = max(support, self.max_distance) if self.sin_half_step else support
        try:
            z = engine.samples(grid, bound, support, self.sin_half_step)
        except cuda_spatial.Unavailable as exc:
            cuda_spatial.failure(self._trace, "surface", exc)
            self._queries = None
            if self._trace is not None:
                self._trace["surface"] = "cpu"
            return None
        if z is None:
            return None
        if self._queries is not None:
            cuda_spatial.success(self._trace, "surface", self._queries.w)
        elif self._trace is not None:
            self._trace["cpu_surface_index"] = "grid"
        if self._trace is not None:
            self._trace["surface_grid"] = "implicit"
        tied = z == -2
        z[z < 0] = np.nan
        if tied.any():
            xy = grid.coordinates(*np.nonzero(tied))
            z[tied] = self.sample(xy, support)
        return z

    @classmethod
    def prepare(cls, points, limit_mm, base_tol):
        if isinstance(points, cls):
            if (points.limit_mm, points.base_tol) != (limit_mm, base_tol):
                raise ValueError("Inconsistent surface thresholds")
            return points
        return cls(points, limit_mm, base_tol)

    def sample(self, xy, support):
        # The out-of-range index returned by query addresses our trailing NaN.
        if not self.sin_half_step or support >= self.max_distance:
            _, idx = self._nearest(xy, support)
            return self.z[idx]
        distances, idx = self._nearest(xy, self.max_distance)
        values = self.z[idx]
        extended = (distances >= support) & np.isfinite(distances)
        if extended.any():
            r = np.linalg.norm(xy[extended], axis=1)
            observed = np.linalg.norm(self.points[idx[extended], :2], axis=1)
            covered = (np.abs(observed - r) <= support) & (
                distances[extended] ** 2 < 0.16**2 + (r * self.sin_half_step) ** 2
            )
            values[extended] = np.where(covered, values[extended], np.nan)
        return values


def heightmap(
    points,
    *,
    pitch=0.2,
    support=0.26,
    limit_mm=120.0,
    bounds=None,
    base_tol=0.05,
    radius=None,
    void_mask=None,
    _mesh_only=False,
):
    """bounds=(xmin,xmax,ymin,ymax). Provide explicit bounds to include unobserved perimeter.
    Through holes need table returns or an independent void mask. No morphological filling.
    """
    surface = SurfaceIndex.prepare(points, limit_mm, base_tol)
    p = surface.points
    if not np.isfinite([pitch, support, limit_mm]).all() or min(pitch, support) <= 0:
        raise ValueError("Invalid sampling parameters")
    if bounds is None:
        lo = p[:, :2].min(0) - pitch / 2
        hi = p[:, :2].max(0) + pitch / 2
        bounds = lo[0], hi[0], lo[1], hi[1]
    xmin, xmax, ymin, ymax = bounds
    if (
        not np.isfinite(bounds).all()
        or xmax <= xmin
        or ymax <= ymin
        or np.ceil((xmax - xmin) / pitch) * np.ceil((ymax - ymin) / pitch) > 16e6
    ):
        raise ValueError("Invalid or oversized integration bounds")
    x = np.arange(xmin + pitch / 2, xmax, pitch)
    y = np.arange(ymin + pitch / 2, ymax, pitch)
    if not len(x) or not len(y):
        raise ValueError("Empty grid")
    domain = np.ones((len(y), len(x)), dtype=bool)
    if radius is not None:
        domain = x[None, :] ** 2 + y[:, None] ** 2 <= radius**2
        if not np.isfinite(radius) or radius <= 0 or not domain.any():
            raise ValueError("Empty circular measurement domain")
    # Zero returns and unknowns both have no faces in the closed mesh.
    # Outside the furthest raised return plus the full support radius it
    # is impossible to find a positive neighbour. Always query the complete
    # primary grid so that measured zeros remain distinct from unknowns.
    active = domain
    mask2 = np.inf if radius is None else radius**2
    if _mesh_only:
        reach = surface.positive_reach(support) + pitch
        if radius is None or reach < radius:
            mask2 = reach**2
            active = domain & (x[None, :] ** 2 + y[:, None] ** 2 <= mask2)
    z = np.full(domain.shape, np.nan)
    rows = max(1, 400_000 // len(x))
    for first in range(0, len(y), rows):
        block = slice(first, first + rows)
        tile = surface.sample_grid(SampleGrid(x, y[block], mask2), support)
        if tile is not None:
            z[block] = tile
            continue
        iy, ix = np.nonzero(active[block])
        if not len(ix):
            continue
        z[block][iy, ix] = surface.sample(np.column_stack((x[ix], y[first + iy])), support)
    if void_mask is not None:
        mask = np.asarray(void_mask, bool)
        if mask.shape != z.shape:
            raise ValueError("Void mask shape mismatch")
        z[mask & domain] = 0
    return HeightMap(z, x, y, pitch, limit_mm, domain)
