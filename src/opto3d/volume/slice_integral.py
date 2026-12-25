"""Independent polar sampling of raw returns and horizontal section integration."""

import numpy as np
from scipy.spatial import cKDTree
from .heightmap import surface_samples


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
    base_tol=0.05
):
    """Midpoint layer cake rule with annular-sector area weights (mm^3)."""
    p = surface_samples(points, limit_mm, base_tol)
    if not 0 < angular_step <= 360 or min(radial_step, dz, support) <= 0:
        raise ValueError("Invalid section resolution")
    rmax = np.linalg.norm(p[:, :2], axis=1).max()
    extent = rmax + support if radius is None else min(rmax + support, radius)
    r = np.arange(radial_step * 0.5, extent, radial_step)
    angles = np.linspace(0, 2 * np.pi, round(360 / angular_step), endpoint=False)
    directions = np.stack([np.cos(angles), np.sin(angles)], axis=1)
    tree = cKDTree(p[:, :2])
    hist = np.zeros(int(np.ceil((limit_mm + base_tol) / dz)) + 2)
    sector_area = r * radial_step * 2 * np.pi / len(angles)
    for i in range(0, len(angles), 128):
        xy = directions[i : i + 128, None, :] * r[None, :, None]
        dist, index = tree.query(xy, workers=4, distance_upper_bound=support)
        valid = np.isfinite(dist)
        if bounds is not None:
            left, right, bottom, top = bounds
            valid &= (
                (xy[:, :, 0] >= left)
                & (xy[:, :, 0] < right)
                & (xy[:, :, 1] >= bottom)
                & (xy[:, :, 1] < top)
            )
        levels = np.floor(p[index[valid], 2] / dz + 0.5).astype(int)
        hist += np.bincount(
            levels,
            weights=np.broadcast_to(sector_area, valid.shape)[valid],
            minlength=len(hist),
        )
    # Cross sectional area at each (k+1/2)*dz. No radial convexity assumption.
    areas = np.cumsum(hist[:0:-1])[::-1]
    return float(areas.sum() * dz)
