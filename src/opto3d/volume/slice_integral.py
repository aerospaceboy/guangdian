"""Layer-cake integration on independently stratified annular sectors."""

from math import gcd
import numpy as np
from opto3d.utils import metric_kernel
from opto3d.utils.spatial import SampleGrid
from .heightmap import SurfaceIndex


def _radial_samples(extent, radial_step, n_angles):
    """One area-uniform sample per sector. Exact area even in the last partial ring.

    A shared midpoint radius in all azimuths aliases a circular edge into an
    all-or-nothing annulus. The coprime stride visits every subinterval once
    per ring. No random state and no assumption about the shape of a section.
    """
    lo = np.arange(0.0, extent, radial_step)
    hi = np.minimum(lo + radial_step, extent)
    area = hi**2 - lo**2
    stride = max(1, round(n_angles * ((5.0**0.5 - 1) / 2)))
    while gcd(stride, n_angles) != 1:
        stride += 1
    rank = (np.arange(n_angles, dtype=np.int64) * stride) % n_angles
    return lo**2, area, (rank + 0.5) / n_angles


def slice_integral(
    points,
    *,
    radial_step=0.15,
    angular_step=0.25,
    dz=0.05,
    support=0.26,
    limit_mm=120.0,
    radius=None,
    bounds=None,
    base_tol=0.05,
):
    """Integrate horizontal cross sections, using linear fractions for the top layer."""
    surface = SurfaceIndex.prepare(points, limit_mm, base_tol)
    if (
        not np.isfinite([angular_step, radial_step, dz, support]).all()
        or not 0 < angular_step <= 360
        or min(radial_step, dz, support) <= 0
    ):
        raise ValueError("Invalid section resolution")
    if radius is not None and not (0 < radius < np.inf):
        raise ValueError("Invalid section radius")
    if bounds is not None:
        left, right, bottom, top = bounds
        if not np.isfinite(bounds).all() or not (left < right and bottom < top):
            raise ValueError("Invalid slice bounds")
    extent = surface.radius + support
    if radius is not None:
        extent = min(extent, radius)
    if (
        not 0 < extent < np.inf
        or np.ceil(360 / angular_step) * np.ceil(extent / radial_step) > 32e6
        or (limit_mm + base_tol) / dz > 1e6
    ):
        raise ValueError("Invalid or oversized slice grid")
    n = int(np.ceil(360 / angular_step))
    lo2, area, u = _radial_samples(extent, radial_step, n)
    phi = (np.arange(n) + 0.5) * (2 * np.pi / n)
    directions = np.column_stack((np.cos(phi), np.sin(phi)))
    hist = np.zeros(int(np.ceil((limit_mm + base_tol) / dz)) + 2)
    sector_area = area * (np.pi / n)
    chunk = max(1, 360_000 // len(lo2))
    # Preserve the full-area quadrature and original reduction boundaries.
    # Only omit whole outer rings that cannot reach any positive sample.
    reach = surface.positive_reach(support)
    if reach < extent:
        count = int(np.ceil(reach / radial_step)) + 1
        lo2, area, sector_area = lo2[:count], area[:count], sector_area[:count]
    inside = bounds is None or np.sqrt(lo2[-1] + area[-1]) < min(-left, right, -bottom, top)
    for first in range(0, n, chunk):
        ix = slice(first, first + chunk)
        z = None
        if inside:
            z = surface.sample_grid(
                SampleGrid(lo2, u[ix], area=area, directions=directions[ix]), support
            )
        if z is None:
            r = np.sqrt(lo2 + u[ix, None] * area)
            xy = directions[ix, None, :] * r[..., None]
            z = surface.sample(xy, support)
        parts = metric_kernel.layers(z, sector_area, dz, len(hist)) if inside else None
        if parts is not None:
            hist += parts[0]
            hist += parts[1]
            continue
        valid = np.isfinite(z) & (z > 0)
        if not inside:
            valid &= (
                (xy[..., 0] >= left)
                & (xy[..., 0] < right)
                & (xy[..., 1] >= bottom)
                & (xy[..., 1] < top)
            )
        layers = z[valid] / dz
        complete = layers.astype(np.intp)
        frac = layers - complete
        weight = np.broadcast_to(sector_area, valid.shape)[valid]
        hist += np.bincount(complete, weights=weight * (1 - frac), minlength=len(hist))
        hist += np.bincount(complete + 1, weights=weight * frac, minlength=len(hist))
    sections = np.cumsum(hist[:0:-1])[::-1]
    return float(sections.sum() * dz)
