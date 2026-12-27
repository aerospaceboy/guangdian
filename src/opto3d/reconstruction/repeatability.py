"""Local consistency of repeat observations. Never change a measured height.

Dual-channel average residuals can hide isolated reflections. Comparing
opposed half-turns of each stripe can also expose common-mode shifts.
All tests require support in both groups and stable, contiguous regions.
"""

import cv2
import numpy as np

MIN_AREA_MM2 = 12.0
DELTA_MM = 0.5
GAP_AREA_MM2 = 4.0


def interior_gaps(grid):
    """Locate unobserved patches surrounded by raised material. Never fill them.

    A measured zero is physical evidence (including a through hole). Exclude
    missing cells that touch the platen or field edge from this local check.
    They still contribute to the full missing-area bound.
    """
    z = grid.values
    unknown = grid.domain & np.isnan(z)
    if np.count_nonzero(unknown) * grid.pitch**2 < GAP_AREA_MM2:
        return []
    mask = unknown.astype(np.uint8)
    kernel = np.ones((3, 3), np.uint8)
    core = cv2.erode(mask, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
    if not core.any():
        return []
    _, labels, stats, centers = cv2.connectedComponentsWithStats(mask, connectivity=8)
    outside = (~grid.domain | (z <= 0)).astype(np.uint8)
    near = cv2.dilate(outside, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=1)
    candidates = np.setdiff1d(np.unique(labels[core != 0]), labels[unknown & (near != 0)])
    result = []
    for i in candidates:
        x, y, w, h, n = map(int, stats[i])
        area = n * grid.pitch**2
        if area < GAP_AREA_MM2:
            continue
        start = np.array([grid.x[0], grid.y[0]])
        bounds = np.array([x, y, x + w, y + h]) - 0.5
        result.append(dict(
            cells=n,
            area_mm2=float(area),
            center_xy_mm=(start + centers[i] * grid.pitch).tolist(),
            bounds_xy_mm=(np.tile(start, 2) + bounds * grid.pitch).tolist(),
        ))
    return sorted(result, key=lambda r: -r["area_mm2"])


def half_turn_cells(cell_ids, residual, mean, second):
    """Compare tangent-corrected residuals in 0..180 and 180..360 degrees."""
    count = len(mean)
    # Disjoint bins preserve the within-group variation even when the full
    # cell is inconsistent. Averaging first could conceal opposite errors.
    idx = cell_ids.copy()
    idx[second] += count

    def sums(weights):
        return np.bincount(idx, weights=weights, minlength=count * 2).reshape(2, count)

    return half_turn_stats(sums(None), sums(residual), sums(residual * residual), mean)


def half_turn_stats(n, total, squares, mean):
    """Apply the same evidence thresholds to either accumulation backend."""
    den = np.maximum(n, 1)
    average = total / den
    variance = squares / den - average * average
    valid = ((n >= 2) & (variance <= 0.12**2)).all(0) & (mean > 1.0)
    return valid, average[1] - average[0]


def regions(valid, delta, width, cell):
    """Find like-signed components with a 3x3 interior, excluding edge filaments."""
    observed = int(np.count_nonzero(valid))
    changes = valid & (np.abs(delta) > DELTA_MM)
    result = dict(
        stable_cells=observed,
        discrepant_cells=int(np.count_nonzero(changes)),
        median_mm=float(np.median(delta[valid])) if observed else None,
        regions=[],
    )
    if result["discrepant_cells"] * cell**2 < MIN_AREA_MM2:
        return result
    grid = delta.reshape(width, width)
    for sign in (1, -1):
        active = (changes & (sign * delta > 0)).reshape(width, width).astype(np.uint8)
        core = cv2.erode(
            active,
            np.ones((3, 3), dtype=np.uint8),
            borderType=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        if not core.any():
            continue
        _, labels, stats, centers = cv2.connectedComponentsWithStats(active, connectivity=8)
        for i in np.unique(labels[core != 0]):
            x, y, w, h, n = map(int, stats[i])
            area = n * cell**2
            if area < MIN_AREA_MM2:
                continue
            sl = np.s_[y : y + h, x : x + w]
            values = grid[sl][labels[sl] == i]
            center = (centers[i] + 0.5 - width // 2) * cell
            result["regions"].append(
                dict(
                    cells=n,
                    area_mm2=float(area),
                    center_xy_mm=center.tolist(),
                    median_mm=float(np.median(values)),
                    abs_difference_cm3=float(np.sum(np.abs(values)) * cell**2 / 1000.0),
                    bounds_xy_mm=(
                        (np.array([x, y, x + w, y + h]) - width // 2) * cell
                    ).tolist(),
                )
            )
    result["regions"].sort(key=lambda q: -q["area_mm2"])
    return result


def notes(review, channel_stats):
    """Keep each alarm actionable. Both diagnostics use table coordinates."""
    if not review:
        return []
    out = []
    common = review["channels"]
    if common["regions"] and (channel_stats.get("over_half_mm_fraction") or 0) <= 0.05:
        area = common["regions"][0]
        x, y = area["center_xy_mm"]
        out.append(
            f"双光局部高差 {area['median_mm']:+.2f} mm，复核台面 ({x:.1f}, {y:.1f}) mm 附近反光"
        )
    for name, label in zip(review["labels"], ("左", "右")):
        echo = review.get("secondary_echo", {}).get(name)
        if echo:
            out.append(
                f"{label}光疑似多重回波，排除 {echo['removed']} 点，保留待确认 {echo['preserved']} 点，请复核原图"
            )
        info = review["half_turns"].get(name)
        if not info:
            continue
        if info["stable_cells"] >= 100 and abs(info["median_mm"]) > 0.15:
            out.append(f"{label}光前后半圈中位高差 {info['median_mm']:+.3f} mm，复核转台与装夹")
        elif info["regions"]:
            area = info["regions"][0]
            x, y = area["center_xy_mm"]
            out.append(
                f"{label}光前后半圈局部高差 {area['median_mm']:+.2f} mm，复核 ({x:.1f}, {y:.1f}) mm 附近"
            )
    return out
