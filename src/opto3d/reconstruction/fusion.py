"""Rewind synchronized metric profiles into one stationary object frame."""

from dataclasses import dataclass
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.spatial import cKDTree


@dataclass
class Profile:
    angle_deg: float
    laser_id: str
    points_mm: np.ndarray


def rewind(points, angle_deg, axis):
    """Apply R(n,-theta)(P-c) in camera coordinates."""
    if not np.isfinite(angle_deg):
        raise ValueError("Non-finite turntable angle")
    p = np.asarray(points, float)
    if p.ndim != 2 or p.shape[1] != 3:
        raise ValueError("Expected N by 3 profile")
    return (p - axis.c) @ Rotation.from_rotvec(
        -np.deg2rad(angle_deg) * axis.n
    ).as_matrix().T


def denoise(points, k=8, sigma=4.0, min_radius=0.6):
    """Robust mean-neighbor-distance gate with an absolute floor for sparse sidewalls."""
    if len(points) <= k:
        return points
    tree = cKDTree(points)
    avg = tree.query(points, k=k + 1, workers=4)[0][:, 1:].mean(axis=1)
    med = np.median(avg)
    limit = max(min_radius, med + sigma * 1.4826 * np.median(np.abs(avg - med)))
    return points[avg <= limit]


def fuse(profiles, axis, *, filter_outliers=True, xy_radius=0.22, echo_gap=1.0):
    """Return platform coordinates (Z=0 on platen).

    Suppress an isolated secondary echo only where the same laser has a second
    return corroborated by the other channel. Do not require both views everywhere.
    """
    channels = {}
    basis = axis.basis()
    for frame in profiles:
        p = rewind(frame.points_mm, frame.angle_deg, axis) @ basis.T
        channels.setdefault(frame.laser_id, []).append(p[np.isfinite(p).all(axis=1)])
    data = [
        np.vstack(group) for group in channels.values() if any(len(p) for p in group)
    ]
    if not data:
        raise ValueError("No finite profile points")
    if not filter_outliers:
        return np.vstack(data)
    if len(data) == 2:
        kept = []
        for a, b in (data, data[::-1]):
            # Match in 3D first; nearby points on opposite sides of a step survive.
            close = (
                cKDTree(b).query(a, distance_upper_bound=xy_radius, workers=4)[0]
                < np.inf
            )
            good = a[close]
            other = a[~close]
            if len(good) and len(other):
                dist, idx = cKDTree(good[:, :2]).query(other[:, :2], workers=4)
                conflict = (dist < xy_radius) & (
                    np.abs(good[idx, 2] - other[:, 2]) > echo_gap
                )
                # Never remove a coherent cluster (e.g. a partially shadowed groove floor).
                if conflict.any():
                    support = cKDTree(a).query_ball_point(
                        other[conflict], 0.4, return_length=True, workers=4
                    )
                    conflict[conflict] = support < 4
                other = other[~conflict]
            kept.extend([good, other])
        data = kept
    return denoise(np.vstack(data))
