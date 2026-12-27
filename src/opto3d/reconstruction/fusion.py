"""Rewind synchronized metric profiles into one stationary object frame."""

from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np
from scipy.spatial.transform import Rotation
from opto3d.utils.spatial import index, workers
from opto3d.utils import cuda_spatial, metric_kernel
from .agreement import compare_channels, moments, lattice
from . import multipath


@dataclass
class Profile:
    angle_deg: float
    laser_id: str
    points_mm: np.ndarray
    # Only the small counts survive the image pipeline. Metric-only imports
    # carry no pixel evidence and must not be presented as zero saturation.
    signal_counts: tuple[int, int] | None = field(default=None, kw_only=True)


def rewind(points, angle_deg, axis):
    """Apply R(n,-theta)(P-c) in camera coordinates."""
    if not np.isfinite(angle_deg):
        raise ValueError("Non-finite turntable angle")
    p = np.asarray(points, float)
    if p.ndim != 2 or p.shape[1] != 3:
        raise ValueError("Expected N by 3 profile")
    return (p - axis.c) @ Rotation.from_rotvec(
        -np.deg2rad(angle_deg) * getattr(axis, "rotation_sign", 1) * axis.n
    ).as_matrix().T


def denoise(points, k=8, sigma=4.0, min_radius=0.6, *, compute=None):
    """Robust mean-neighbor-distance gate with an absolute floor for sparse sidewalls."""
    if len(points) <= k:
        return points
    avg = cuda_spatial.means(points, compute) if k == 8 else None
    if k == 8 and avg is None:
        avg = metric_kernel.means(points, compute)
    # Points whose eighth neighbour was not proved inside the search
    # square are resolved by the original tree, not treated as outliers.
    unresolved = None if avg is None else np.flatnonzero(avg < 0)
    if unresolved is None or len(unresolved):
        tree = index(points)
        if avg is None:
            avg = np.empty(len(points))
        if compute is not None and unresolved is not None:
            compute["neighbors_cpu_tail"] = len(unresolved)
        block = 224000
        for start in range(0, len(points) if unresolved is None else len(unresolved), block):
            sl = slice(start, start + block)
            if unresolved is not None:
                sl = unresolved[sl]
            query = points[sl]
            avg[sl] = tree.query(query, k=k + 1, workers=workers(len(query)))[0][:, 1:].mean(
                axis=1
            )
        del tree
    # Prove the floor dominates before skipping the two order statistics.
    # A strict majority in [lo,hi] bounds the median by hi and the MAD
    # by hi-lo, including the even-length case. Otherwise use exact medians.
    largest = avg.max()
    if largest <= min_radius:
        return points
    lo, hi = min_radius / 6, min_radius * (4 / 15)
    floor_suffices = (
        sigma >= 0
        and min_radius > 0
        and hi + sigma * 1.4826 * (hi - lo) < min_radius
        and np.count_nonzero((avg >= lo) & (avg <= hi)) > len(avg) // 2
    )
    limit = min_radius
    if not floor_suffices:
        med = np.median(avg)
        limit = max(min_radius, med + sigma * 1.4826 * np.median(np.abs(avg - med)))
    return points if largest <= limit else points[avg <= limit]


def fuse(
    profiles,
    axis,
    *,
    filter_outliers=True,
    xy_radius=0.22,
    echo_gap=1.0,
    checkpoint=None,
    radius=None,
    require_both=False,
    on_agreement=None,
    compute=None,
    review=None,
    on_disputed=None,
):
    """Return platform coordinates (Z=0 on platen).

    Suppress an isolated secondary echo only where the same laser has a second
    return corroborated by the other channel. Do not require both views everywhere.
    """
    channels, groups = {}, {}
    basis = axis.basis()
    for frame in profiles:
        p = rewind(frame.points_mm, frame.angle_deg, axis) @ basis.T
        accepted = metric_kernel.clip_profile(p, radius)
        if accepted is None:
            valid = np.isfinite(p).all(axis=1)
            if radius is not None:
                valid &= np.square(p[:, 0]) + np.square(p[:, 1]) <= radius**2
            accepted = p if valid.all() else p[valid]
        channels.setdefault(frame.laser_id, []).append(accepted)
        groups.setdefault(frame.laser_id, []).append(frame.angle_deg % 360.0)
    names = sorted(key for key, group in channels.items() if any(len(p) for p in group))
    data = [np.vstack(channels[key]) for key in names]
    halves = [None, None]
    ends = [None, None]
    if len(names) == 2:
        for i, key in enumerate(names):
            angles = np.asarray(groups[key])
            # Do not call a short arc or a sparse imported profile a full turn.
            if (
                len(angles) >= 180
                and np.max(np.diff(np.r_[np.sort(angles), np.min(angles) + 360])) <= 2.01
            ):
                lengths = [len(p) for p in channels[key]]
                halves[i] = np.repeat(angles >= 180, lengths)
                ends[i] = np.cumsum(lengths)
    del channels
    if not data:
        raise ValueError("No finite profile points")
    if require_both and len(data) != 2:
        raise ValueError("测量区域内没有完整双路回波，请检查左右光平面和轴心")
    observations = [] if filter_outliers and all(h is not None for h in halves) else None
    if on_agreement is not None and len(data) == 2:
        on_agreement(
            compare_channels(
                *data, labels=names, halves=halves, review=review, observations=observations
            )
        )
    if not filter_outliers:
        return np.vstack(data)
    if checkpoint:
        checkpoint("echo")
    if len(data) == 2:
        if observations is not None:
            if not observations:
                width, cell = lattice(*data)
                observations = [moments(p, width, cell) for p in data]
            data = multipath.suppress(
                data, names, ends, halves, observations, echo_gap, review, on_disputed=on_disputed
            )
        del observations, halves
    return filter_channels(
        data, xy_radius=xy_radius, echo_gap=echo_gap, checkpoint=checkpoint, compute=compute
    )


def filter_channels(data, *, xy_radius=0.22, echo_gap=1.0, checkpoint=None, compute=None):
    """Use the same conflict and outlier checks for the primary and comparison runs."""
    if len(data) == 2:
        kept = []
        masks = cuda_spatial.conflicts(data, xy_radius, echo_gap, compute)
        if masks is None:
            masks = metric_kernel.conflicts(data, xy_radius, echo_gap)
            if masks is not None and compute is not None:
                compute["cpu_echo_index"] = "grid"
        trees = [index(d) for d in data] if masks is None else None
        for i, a in enumerate(data):
            if masks is not None:
                drop = masks[i]
                kept.append(a[~drop] if drop.any() else a)
                continue
            # Match in 3D first; nearby points on opposite sides of a step survive.
            close = (
                trees[1 - i].query(a, distance_upper_bound=xy_radius, workers=workers(len(a)))[0]
                < np.inf
            )
            if np.all(close) or not close.any():
                kept.append(a)
                continue
            # Isolate unsupported returns first. Reuse the same-channel XYZ
            # index and avoid building an XY tree unless a candidate remains.
            unpaired = np.flatnonzero(~close)
            isolated = (
                trees[i].query_ball_point(
                    a[unpaired], 0.4, return_length=True, workers=workers(len(unpaired))
                )
                < 4
            )
            suspect = unpaired[isolated]
            if len(suspect):
                good = a[close]
                dist, idx = index(good[:, :2], dimensions=2).query(
                    a[suspect, :2],
                    distance_upper_bound=xy_radius,
                    workers=workers(len(suspect)),
                )
                found = dist < xy_radius
                conflict = suspect[found]
                drop = conflict[np.abs(good[idx[found], 2] - a[conflict, 2]) > echo_gap]
                if len(drop):
                    mask = np.ones(len(a), bool)
                    mask[drop] = False
                    a = a[mask]
            kept.append(a)
        del trees, masks
        data = kept
    if checkpoint:
        checkpoint("outliers")
    return denoise(np.vstack(data), compute=compute)
