"""Shared, bounded CPU policy for point-cloud queries."""

import os
from dataclasses import dataclass

import numpy as np

from scipy.spatial import cKDTree

# Keep small requests serial. Leave room for the acquisition and UI threads.
MAX_WORKERS = min(14, max(1, (os.cpu_count() or 1) - 2))


def workers(n):
    return min(MAX_WORKERS, max(1, n // 10000))


def index(points, *, dimensions=3):
    # Sliding midpoint splits work well on dense, locally planar stripes.
    if len(points) < 50_000:
        return cKDTree(points)
    return cKDTree(
        points, balanced_tree=False, compact_nodes=False, leafsize=24 if dimensions == 2 else 16
    )


@dataclass(frozen=True)
class SampleGrid:
    """A tile of Cartesian centres or independently stratified annular sectors.

    Keep only the generators resident. CPU and CUDA use these exact arrays.
    Explicit coordinates are needed only for ties and reference queries.
    """

    columns: np.ndarray
    rows: np.ndarray
    radius2: float = np.inf
    area: np.ndarray | None = None
    directions: np.ndarray | None = None

    @property
    def shape(self):
        return (len(self.rows), len(self.columns))

    def packed(self):
        h, w = self.shape
        if not (0 < h * w <= 16_000_000 and h + w <= 65536 and self.radius2 > 0):
            return None
        if self.columns.shape != (w,) or self.rows.shape != (h,):
            return None
        parts = [self.columns, self.rows]
        if self.area is not None:
            if (
                self.area.shape != (w,)
                or self.directions is None
                or self.directions.shape != (h, 2)
            ):
                return None
            if (self.columns < 0).any() or (self.area < 0).any() or (self.rows < 0).any():
                return None
            parts.extend([self.area, self.directions.ravel()])
        params = np.concatenate(parts, dtype=np.float64)
        return params if np.isfinite(params).all() else None

    def coordinates(self, iy, ix):
        if self.area is None:
            return np.column_stack((self.columns[ix], self.rows[iy]))
        r = np.sqrt(self.columns[ix] + self.rows[iy] * self.area[ix])
        return self.directions[iy] * r[:, None]
