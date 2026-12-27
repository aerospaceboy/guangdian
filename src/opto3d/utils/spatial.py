"""Shared, bounded CPU policy for point-cloud queries."""

import os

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
