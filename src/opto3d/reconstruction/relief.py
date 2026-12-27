"""Locate flat, enclosed depressions for inspection. No volume corrections."""

from __future__ import annotations

import cv2
import numpy as np


def depressions(grid, *, maximum=12, unresolved=None):
    """Measure a local rim and floor only when both have direct, stable returns.

    The dominant level proposes candidates, never the reported depth. A missing
    cell on the floor, rim or perimeter vetoes the feature. This deliberately
    abstains on curved, sloped, open-sided or multi-level profiles.
    """
    z = grid.values
    pitch = grid.pitch
    if not 0.02 <= pitch <= 1.0 or maximum <= 0:
        return []
    body = z[(z > 0) & grid.domain]
    if len(body) < 64 or np.max(body) > 1000:
        return []
    ranks = np.rint(body * 4).astype(np.int32)
    level = int(np.bincount(ranks).argmax()) / 4
    in_band = body[np.abs(body - level) <= 0.20]
    if len(in_band) < max(64, len(body) * 0.35):
        return []
    top = float(np.median(in_band))
    low = ((z <= top - 0.5) & grid.domain).astype(np.uint8)
    _, labels, stats, centers = cv2.connectedComponentsWithStats(low, connectivity=8)
    inner = max(1, round(0.4 / pitch))
    outer = max(inner + 1, round(1.2 / pitch))
    gap = np.ones((2 * inner + 1, 2 * inner + 1), np.uint8)
    ring = np.ones((2 * outer + 1, 2 * outer + 1), np.uint8)
    rows, cols = z.shape
    out = []
    # Only spend time on the largest isolated patches on noisy inputs.
    order = np.argsort(-stats[1:, cv2.CC_STAT_AREA], kind="stable")[:128] + 1
    for i in order:
        x, y, w, h, n = map(int, stats[i])
        if n * pitch**2 < 4:
            break
        if (
            min(x, y, cols - x - w, rows - y - h) < outer
            or min(w, h) <= 2 * inner
            or n > len(body)
            or len(out) >= maximum
        ):
            continue
        sx = x - outer
        sy = y - outer
        box = np.s_[sy : y + h + outer, sx : x + w + outer]
        footprint = (labels[box] == i).astype(np.uint8)
        local = z[box]
        envelope = cv2.dilate(footprint, ring).astype(bool)
        if not np.all(grid.domain[box][envelope]):
            continue
        unobserved = envelope & ~np.isfinite(local)
        missing = int(unobserved.sum())
        rim = envelope & (cv2.dilate(footprint, gap) == 0)
        core = cv2.erode(footprint, gap).astype(bool)
        if min(np.count_nonzero(core), np.count_nonzero(rim)) < 9:
            continue
        lip = local[rim & ~unobserved]
        floor = local[core]
        if len(lip) < 9:
            continue
        reference = float(np.median(lip))
        bottom = float(np.median(floor))
        spread = float(np.percentile(abs(floor - bottom), 95))
        if (
            abs(reference - top) > 0.18
            or np.percentile(abs(lip - reference), 95) > 0.15
            or spread > 0.15
            or reference - bottom < 0.5
        ):
            continue
        bounds = [
            float(grid.x[x] - pitch / 2),
            float(grid.y[y] - pitch / 2),
            float(grid.x[x + w - 1] + pitch / 2),
            float(grid.y[y + h - 1] + pitch / 2),
        ]
        # A handful of near-zero returns may lie just above the baseline
        # tolerance. Require a measured zero majority and bound the entire
        # residual, without changing even one of those positive heights.
        zero_fraction = float(np.mean(floor == 0))
        if zero_fraction and (zero_fraction < 0.95 or floor.max() > 0.12):
            continue
        if missing:
            if unresolved is not None and len(unresolved) < maximum:
                yy, xx = np.nonzero(unobserved)
                k = int(np.argmin((xx - xx.mean()) ** 2 + (yy - yy.mean()) ** 2))
                unresolved.append(
                    dict(
                        center_xy_mm=[float(grid.x[xx[k] + sx]), float(grid.y[yy[k] + sy])],
                        bounds_xy_mm=bounds,
                        missing_cells=missing,
                        missing_area_mm2=float(missing * pitch**2),
                    )
                )
            continue
        # Pick a measured interior cell, even on an irregular contour.
        yy, xx = np.nonzero(core)
        cx, cy = centers[i]
        k = int(np.argmin((xx + sx - cx) ** 2 + (yy + sy - cy) ** 2))
        out.append(
            dict(
                kind="platen" if bottom == 0 else "recess",
                center_xy_mm=[float(grid.x[xx[k] + sx]), float(grid.y[yy[k] + sy])],
                bounds_xy_mm=bounds,
                area_mm2=float(n * pitch**2),
                rim_mm=reference,
                floor_mm=bottom,
                depth_mm=reference - bottom,
                floor_p95_mm=spread,
                zero_fraction=zero_fraction,
                rim_cells=len(lip),
                floor_cells=len(floor),
            )
        )
    return out
