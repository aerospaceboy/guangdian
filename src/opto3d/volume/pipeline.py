"""Offline reconstruction from labelled, synchronized camera-frame profiles."""

from dataclasses import dataclass
import numpy as np
from opto3d.reconstruction.fusion import fuse
from .heightmap import heightmap, SurfaceIndex
from .slice_integral import slice_integral
from .mesh_volume import mesh_volume


class NoPositiveVolume(ValueError):
    """No positive height accumulated on the integration grid."""


@dataclass
class Measurement:
    height_mm3: float
    slices_mm3: float
    mesh_mm3: float
    missing_fraction: float
    missing_bound_mm3: float
    spread_pct: float
    points: int


def measure(
    points,
    *,
    pitch=0.2,
    support=0.26,
    limit_mm=120.0,
    bounds=None,
    radius=None,
    base_tol=0.05,
    step_deg=None,
    on_grid=None,
    checkpoint=None,
    compute=None,
):
    opts = dict(radius=radius, support=support, limit_mm=limit_mm, base_tol=base_tol)
    index = SurfaceIndex(points, limit_mm, base_tol, step_deg)
    with index.acceleration(compute):
        grid = heightmap(index, pitch=pitch, bounds=bounds, **opts)
        h = grid.volume_mm3
        if h <= 0:
            raise NoPositiveVolume("No positive volume")
        if on_grid:
            on_grid(grid)
        if checkpoint:
            checkpoint("slice")
        s = slice_integral(index, bounds=bounds, **opts)
        if checkpoint:
            checkpoint("mesh")
        m = mesh_volume(index, pitch=pitch * 0.9, bounds=bounds, compute=compute, **opts)
    return Measurement(
        h,
        s,
        m,
        grid.missing_fraction,
        grid.missing_bound_mm3,
        float(100 * np.ptp([h, s, m]) / h),
        len(points),
    )


def measure_profiles(profiles, axis, **options):
    return measure(fuse(profiles, axis), **options)
