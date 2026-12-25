"""Nearest measured surface with a bounded footprint. Unknown cells remain NaN."""

from dataclasses import dataclass
import numpy as np
from scipy.spatial import cKDTree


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
        return float(np.isnan(self.values[self.domain]).mean())

    @property
    def missing_bound_mm3(self):
        """Worst-case missing volume, excluding other measurement errors."""
        return float(
            np.isnan(self.values[self.domain]).sum() * self.pitch**2 * self.limit_mm
        )


def surface_samples(points, limit_mm=120.0, base_tol=0.05):
    p = np.asarray(points, float)
    if p.ndim != 2 or p.shape[1] != 3 or not len(p) or not np.isfinite(p).all():
        raise ValueError("Expected nonempty finite Nx3 table-frame cloud")
    if limit_mm <= 0 or base_tol < 0 or p[:, 2].max() > limit_mm + base_tol:
        raise ValueError("Check height limit and platform calibration")
    p = p[p[:, 2] >= -base_tol].copy()
    if not len(p):
        raise ValueError("All samples below baseline")
    p[p[:, 2] <= base_tol, 2] = 0.0
    return p


def heightmap(
    points,
    *,
    pitch=0.2,
    support=0.26,
    limit_mm=120.0,
    bounds=None,
    base_tol=0.05,
    radius=None,
    void_mask=None
):
    """bounds=(xmin,xmax,ymin,ymax). Provide explicit bounds to include unobserved perimeter.
    Through holes need table returns or an independent void mask. No morphological filling.
    """
    p = surface_samples(points, limit_mm, base_tol)
    if not np.isfinite([pitch, support, limit_mm]).all() or min(pitch, support) <= 0:
        raise ValueError("Invalid sampling parameters")
    if bounds is None:
        lo = p[:, :2].min(0) - pitch / 2
        hi = p[:, :2].max(0) + pitch / 2
        bounds = lo[0], hi[0], lo[1], hi[1]
    xmin, xmax, ymin, ymax = bounds
    if xmax <= xmin or ymax <= ymin or (xmax - xmin) * (ymax - ymin) / pitch**2 > 16e6:
        raise ValueError("Invalid or oversized integration bounds")
    x = np.arange(xmin + pitch / 2, xmax, pitch)
    y = np.arange(ymin + pitch / 2, ymax, pitch)
    if not len(x) or not len(y):
        raise ValueError("Empty grid")
    xy = np.stack(np.meshgrid(x, y), axis=-1)
    _, idx = cKDTree(p[:, :2]).query(xy, distance_upper_bound=support, workers=4)
    z = np.r_[p[:, 2], np.nan][idx]
    if void_mask is not None:
        mask = np.asarray(void_mask, bool)
        if mask.shape != z.shape:
            raise ValueError("Void mask shape mismatch")
        z[mask] = 0
    domain = np.ones(z.shape, dtype=bool)
    if radius is not None:
        domain = xy[:, :, 0] ** 2 + xy[:, :, 1] ** 2 <= radius**2
        if radius <= 0 or not domain.any():
            raise ValueError("Empty circular measurement domain")
        z[~domain] = np.nan
    return HeightMap(z, x, y, pitch, limit_mm, domain)
