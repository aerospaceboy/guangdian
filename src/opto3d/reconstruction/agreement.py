"""Compare two physical channels BEFORE their points are merged.

Cross-check abutting surfaces in a separate coarse grid, not on one of
the volume integration lattices. An empty cell is never taken for a zero.
"""

from __future__ import annotations

import numpy as np
from opto3d.utils import metric_kernel
from . import repeatability

CELL_MM = 0.8
MIN_PAIRED = 48


def moments(p, width, cell):
    count = width * width
    ij = np.floor(p[:, :2] / cell).astype(np.int32) + width // 2
    ix = ij[:, 1] * width + ij[:, 0]
    n = np.bincount(ix, minlength=count)
    weights = np.maximum(n, 1)
    z = p[:, 2]
    mean = np.bincount(ix, weights=z, minlength=count) / weights
    var = np.bincount(ix, weights=z * z, minlength=count) / weights - mean**2
    return ix, n, mean, var


def lattice(first, second):
    extent = max(float(np.max(np.abs(p[:, :2]))) for p in (first, second))
    cell = max(CELL_MM, extent / 250.0)
    width = 2 * (int(np.ceil(extent / cell)) + 2)
    return width, cell


def _bins(p, width, cell, half=None, checks=None, label=None, observations=None):
    count = width * width
    native = metric_kernel.moments(p, width, cell)
    if native is None:
        ix, n, mean, var = moments(p, width, cell)
        weights = np.maximum(n, 1)
        x, y = [np.bincount(ix, weights=v, minlength=count) / weights for v in p[:, :2].T]
    else:
        ix, n, mean, var, x, y = native
        weights = np.maximum(n, 1)
    if observations is not None:
        observations.append((ix, n, mean.copy(), var))
    # Unequal ray densities shift the two within-cell centroids. On a cone
    # even 0.1 mm lateral separation can mimic a 0.2 mm height difference.
    # Estimate a local tangent separately in each view using opposite cells.
    flat = (n >= 2) & (var <= 0.25**2)
    raised = int(np.count_nonzero((n >= 2) & (mean > 1.0)))
    center = np.flatnonzero(n >= 2)
    nearby = center[:, None] + np.array([-1, 1, -width, width])
    available = (n[nearby] >= 2).all(axis=1)
    center, nearby = center[available], nearby[available]
    on_plane = np.zeros(len(n), bool)
    if not len(center):
        return mean, flat, on_plane, x, y, raised
    xyz = np.stack([x, y, mean], axis=1)
    neighbors = xyz[nearby]
    normal = np.cross(neighbors[:, 1] - neighbors[:, 0], neighbors[:, 3] - neighbors[:, 2])
    good = np.abs(normal[:, 2]) > cell**2
    gx, gy = (-normal[:, :2] / np.where(good, normal[:, 2], 1.0)[:, None]).T
    local = neighbors - xyz[center, None, :]
    departures = local[:, :, 2] - gx[:, None] * local[:, :, 0] - gy[:, None] * local[:, :, 1]
    # A step, isolated ghost or mixed surface cannot justify a plane. The
    # flatter-cell fallback uses no neighboring samples and cannot fill holes.
    good &= (gx * gx + gy * gy <= 3.0**2) & (np.max(np.abs(departures), axis=1) <= 0.16)
    sx = np.zeros_like(mean)
    sy = np.zeros_like(mean)
    chosen = center[good]
    sx[chosen] = gx[good]
    sy[chosen] = gy[good]
    # Verify each observation against its own plane, even for a steep slope.
    compare_halves = half is not None and checks is not None
    stats = metric_kernel.scatter(p, ix, x, y, mean, sx, sy, half if compare_halves else None)
    if stats is None:
        residual = p[:, 2] - mean[ix] - sx[ix] * (p[:, 0] - x[ix]) - sy[ix] * (p[:, 1] - y[ix])
        if compare_halves:
            valid, delta = repeatability.half_turn_cells(ix, residual, mean, half)
        scatter2 = np.bincount(ix, weights=residual * residual, minlength=count) / weights
    else:
        square, num, turns = stats
        scatter2 = square / weights
        if compare_halves:
            valid, delta = repeatability.half_turn_stats(num, *turns, mean)
    if compare_halves:
        checks[label] = repeatability.regions(valid, delta, width, cell)
    on_plane[chosen] = scatter2[chosen] < 0.12**2
    k = np.flatnonzero(on_plane)
    ref_x = (k % width - width // 2 + 0.5) * cell
    ref_y = (k // width - width // 2 + 0.5) * cell
    mean[k] += sx[k] * (ref_x - x[k]) + sy[k] * (ref_y - y[k])
    x[k] = ref_x
    y[k] = ref_y
    return mean, flat | on_plane, on_plane, x, y, raised


def compare_channels(
    first,
    second,
    *,
    labels=("laser_a", "laser_b"),
    halves=(None, None),
    review=None,
    observations=None,
):
    """Area-balanced height residuals, robust to unequal raw sampling densities."""
    width, cell = lattice(first, second)
    checks = {} if review is not None else None
    za, ok_a, plane_a, xa, ya, raised_a = _bins(
        first, width, cell, halves[0], checks, labels[0], observations
    )
    zb, ok_b, plane_b, xb, yb, raised_b = _bins(
        second, width, cell, halves[1], checks, labels[1], observations
    )
    # At the field boundary a tangent may be unobservable. Only compare
    # unadjusted heights that already agree in XY to within 0.1 mm.
    common = ok_a & ok_b & ((xa - xb) ** 2 + (ya - yb) ** 2 <= 0.1**2)
    # Require a return in both views, including a real plate return where a
    # second channel incorrectly sees a top. Disjoint occlusions are ignored.
    body = common & (np.maximum(za, zb) > 1.0)
    plate = common & (np.maximum(np.abs(za), np.abs(zb)) <= 1.0)
    n = int(body.sum())
    if review is not None:
        review.update(
            labels=list(labels),
            cell_mm=cell,
            threshold_mm=repeatability.DELTA_MM,
            min_area_mm2=repeatability.MIN_AREA_MM2,
            channels=repeatability.regions(body, za - zb, width, cell),
            half_turns=checks,
        )
    out = dict(
        channels=list(labels),
        cell_mm=cell,
        common_body_cells=n,
        paired_tangent_cells=int(np.count_nonzero(plane_a & plane_b & body)),
        observed_body_cells=[raised_a, raised_b],
        common_plate_cells=int(plate.sum()),
        supported_body_cells=[int(np.sum(ok_a & (za > 1.0))), int(np.sum(ok_b & (zb > 1.0)))],
        bias_mm=None,
        median_abs_mm=None,
        p95_abs_mm=None,
        over_half_mm_fraction=None,
        plate_medians_mm=None,
    )
    if n:
        delta = za[body] - zb[body]
        abs_delta = np.abs(delta)
        out.update(
            bias_mm=float(np.median(delta)),
            median_abs_mm=float(np.median(abs_delta)),
            p95_abs_mm=float(np.percentile(abs_delta, 95)),
            over_half_mm_fraction=float((abs_delta > 0.5).mean()),
        )
    if plate.any():
        out["plate_medians_mm"] = [float(np.median(za[plate])), float(np.median(zb[plate]))]
    return out


def agreement_notes(stats, base_tol):
    """Review thresholds only; no automatic shift, deletion or scaling."""
    if not stats:
        return []
    notes = []
    n = stats["common_body_cells"]
    if n >= MIN_PAIRED:
        if abs(stats["bias_mm"]) > 0.15:
            notes.append(f"双光共同表面的中位高差 {stats['bias_mm']:+.3f} mm，复查光平面与装夹")
        if stats["over_half_mm_fraction"] > 0.05:
            notes.append(
                f"双光高差超过 0.5 mm 的区域占 {stats['over_half_mm_fraction']:.1%}，检查错位或反光"
            )
    elif max(stats.get("observed_body_cells", stats["supported_body_cells"])) >= 4 * MIN_PAIRED:
        notes.append("双路共同可见的稳定表面不足，检查遮挡、光条与标定")
    if stats["common_plate_cells"] >= 100 and max(map(abs, stats["plate_medians_mm"])) > max(
        0.20, base_tol
    ):
        notes.append("空盘附近回波偏离基准面，请清理盘面并复核转轴标定")
    return notes
