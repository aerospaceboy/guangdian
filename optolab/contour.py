"""OptoLab P2: estimate footprint bias from the two observed sides of a step.

Only the comparison value is affected. No shape identity, reference dimensions,
analytical volume, fitted hole template or missing-cell reconstruction is used.
"""

from dataclasses import dataclass

import cv2
import numpy as np
from .polar import _grid_intervals


@dataclass
class Contour:
    previous_cm3: float
    previous_method: str
    value_cm3: float | None = None
    method: str = ""
    status: str = ""
    footprint_mm2: float | None = None
    grid_footprint_mm2: float | None = None
    channel_delta_pct: float | None = None
    exterior_noise_cm3: float = 0.0
    edge_delta_cm3: float = 0.0
    missing_cells: int = 0
    transitions: int = 0
    grid_crossings: int = 0

    def reject(self, reason):
        self.status = reason
        self.value_cm3 = None
        return self


def _edges(s, z, jump, support):
    """Sub-cell position from one-sided sample intervals, bounded by the returns.

    For independent sampling phases the left/right endpoints fall short by
    half their respective sample intervals in expectation. The midpoint bias
    is therefore (right pitch - left pitch)/4. Never extrapolate past a sample.
    """
    left, right = jump, jump + 1
    mid = (s[left] + s[right]) * 0.5
    gap = s[right] - s[left]
    # Six intervals avoid estimating pitch from a single noisy endpoint.
    a = (s[left] - s[left - 6]) / 6
    b = (s[right + 6] - s[right]) / 6
    valid = (gap <= 2 * support) & (a > 0) & (b > 0) & (np.maximum(a, b) <= support)
    valid &= (np.abs(z[left] - z[left - 6]) < 3) & (np.abs(z[right + 6] - z[right]) < 3)
    shift = np.where(valid, np.clip((a - b) / 4, -gap / 2, gap / 2), 0.0)
    return mid, mid + shift, valid


def _footprint(grid):
    # Flood only for classifying the outside. Interior zeros and NaNs never
    # enter the volume as solid, including in the flat-rim branch.
    z = grid.values
    mask = (z > 0.4).astype("uint8")
    cv2.floodFill(mask, None, (0, 0), 2)
    exterior = mask == 2
    outside = grid.domain & exterior
    # Suppress isolated near-floor flecks only if surrounded by measured
    # zeros. A shelf, connected lip or real low feature is not a noise vote.
    zeros = ((z == 0) & grid.domain).astype("uint8")
    votes = cv2.boxFilter(
        zeros, cv2.CV_16U, (5, 5), normalize=False, borderType=cv2.BORDER_CONSTANT
    )
    speckle = outside & (z > 0) & (z <= 0.15) & (votes >= 21)
    return exterior, speckle


def _grid_edge(grid, direction, left, right, rising):
    """Locate a single observed jump in the grid. Do not span unknown cells."""
    if right - left > 2.0:
        return None
    _, lo, hi = _grid_intervals(
        np.array([left - 2 * grid.pitch]),
        np.array([right + 2 * grid.pitch]),
        direction[None, :],
        grid,
    )
    r = (lo + hi) / 2
    i = np.rint((r * direction[0] - grid.x[0]) / grid.pitch).astype(int)
    j = np.rint((r * direction[1] - grid.y[0]) / grid.pitch).astype(int)
    if (i < 0).any() or (j < 0).any() or (i >= len(grid.x)).any() or (j >= len(grid.y)).any():
        return None
    h = grid.values[j, i]
    if not np.isfinite(h).all() or not grid.domain[j, i].all():
        return None
    raised = h > 0.4
    crossings = np.flatnonzero(raised[1:] != raised[:-1])
    if len(crossings) != 1 or raised[0] == rising:
        return None
    return float(np.clip(hi[crossings[0]], left, right))


def refine(records, result, radial, previous, method, check=lambda: None):
    out = Contour(previous, method)
    report = result.report
    if not records or report.get("warnings") or report.get("step_deg", 1) > 0.5:
        return out.reject("未满足整圈双光复核条件")
    count = len(records) // 2
    if count not in (720, 1440) or len(records) != 2 * count or count * report["step_deg"] != 360:
        return out.reject("角度覆盖不完整")
    if sum(len(p) for _, p in records) != report["points"]:
        return out.reject("截面与筛选点数不符")
    g = result.grid
    z = g.values
    missing = g.domain & ~np.isfinite(z)
    out.missing_cells = int(missing.sum())
    if (
        report["missing_fraction"] > 0.0001
        or report.get("missing_bound_mm3", 0) / 1000 > previous * 0.001
    ):
        return out.reject("缺测范围超过轮廓复核预算")
    if radial.results_cm3 is not None and radial.value_cm3 is None:
        return out.reject("径向体积一致性未通过")
    outside, speckle = _footprint(g)
    if missing.any():
        near = cv2.dilate(missing.astype("uint8"), np.ones((7, 7), "uint8")).astype(bool)
        if (near & outside).any():
            return out.reject("外轮廓附近存在缺测")
    area = float(np.count_nonzero(~outside) * g.pitch**2)
    out.grid_footprint_mm2 = area
    if not area or np.any((~outside) & ~g.domain):
        return out.reject("工件轮廓超出测量域")
    support, tol = report["support_mm"], report["base_tolerance_mm"]
    observed = np.zeros((2, count), bool)
    areas = np.empty((2, count))
    angles = np.empty((2, count))
    shifts = np.zeros((2, count))
    lips = np.empty((2, count, 2))
    edge_ok = 0
    for n, ((channel, angle), p) in enumerate(records):
        if n % 48 == 0:
            check()
        if not np.isfinite(angle):
            return out.reject("无效扫描角")
        idx = round(angle / report["step_deg"])
        if (
            channel not in (0, 1)
            or not 0 <= idx < count
            or abs(angle - idx * report["step_deg"]) > 1e-6
            or observed[channel, idx]
        ):
            return out.reject("重复或非等间隔角度")
        observed[channel, idx] = True
        p = p[p[:, 2] >= -tol]
        if len(p) < 40 or not np.isfinite(p).all():
            return out.reject("光条不足")
        xy = p[:, :2]
        norm = np.hypot(xy[:, 0], xy[:, 1])
        d = xy[np.argmax(norm)] / max(norm.max(), 1e-10)
        transverse = np.abs(xy[:, 0] * d[1] - xy[:, 1] * d[0])
        if np.count_nonzero(transverse > 0.15) > 0.01 * len(p):
            return out.reject("截面未通过转轴")
        angles[channel, idx] = np.arctan2(d[1], d[0])
        dist = np.copysign(norm, xy @ d)
        order = np.argsort(dist, kind="stable")
        s = dist[order]
        h = p[order, 2]
        h = np.where(h <= tol, 0.0, h)
        raised = h > 0.4
        if np.ptp(s) < 2 * report["radius_mm"] - 4 or raised[:6].any() or raised[-6:].any():
            return out.reject("截面未完整观测两侧盘面")
        jumps = np.flatnonzero(raised[:-1] != raised[1:])
        if len(jumps) < 2 or jumps[0] < 6 or jumps[-1] + 7 >= len(s) or raised[0] or raised[-1]:
            return out.reject("缺少双侧盘面与轮廓")
        j, k = jumps[0], jumps[-1]
        if s[j + 1] >= 0 or s[k] <= 0 or np.max(h[[j + 1, k]]) > g.limit_mm:
            return out.reject("外缘不包围转轴")
        mid, corrected, ok = _edges(s, h, jumps, support)
        outer = corrected[[0, -1]]
        for side, at in enumerate((j, k)):
            if s[at + 1] - s[at] > 2 * support:
                edge = _grid_edge(g, d, s[at], s[at + 1], side == 0)
                if edge is None:
                    return out.reject("外缘缺少可核对的实测过渡")
                outer[side] = edge
                out.grid_crossings += 1
        edge_ok += int(ok[0]) + int(ok[-1])
        lips[channel, idx] = h[[j + 1, k]]
        areas[channel, idx] = (outer[0] ** 2 + outer[1] ** 2) / 2
        delta = (corrected * np.abs(corrected) - mid * np.abs(mid)) / 2
        shifts[channel, idx] = (h[jumps] - h[jumps + 1]) @ delta
        out.transitions += int(ok.sum())
    if not observed.all() or edge_ok < 0.95 * 4 * count:
        return out.reject("有效边缘不足")
    # A metadata-only angle sequence cannot prove a full angular sweep.
    # Orientation is modulo pi, and both spindle signs are allowed.
    sweep = np.arange(count) * 2 * np.pi / count
    if (
        max(
            np.min(np.abs(np.mean(np.exp(2j * (angles + sign * sweep)), axis=1)))
            for sign in (-1, 1)
        )
        < 0.9999
    ):
        return out.reject("光条方向和步进角不符")
    sectors = areas.mean(axis=1) * np.pi
    measured = float(sectors.mean())
    out.footprint_mm2 = measured
    out.channel_delta_pct = float(100 * abs(sectors[0] - sectors[1]) / measured)
    if out.channel_delta_pct > 0.15 or abs(measured / area - 1) > 0.004:
        return out.reject("双光外轮廓或栅格面积不一致")
    if radial.value_cm3 is not None and not out.missing_cells:
        # Only the outer annulus came from the grid in the radial estimator.
        rho2 = g.x[None, :] ** 2 + g.y[:, None] ** 2
        speckle &= rho2 >= radial.radial_limit_mm**2
        correction = shifts.mean(axis=1) * np.pi / 1000
        beams = np.asarray(radial.results_cm3) + correction
        if abs(beams[0] - beams[1]) > 0.0015 * beams.mean():
            return out.reject("调整后双光体积差异过大")
        out.edge_delta_cm3 = float(correction.mean())
        origin = radial.value_cm3
        out.method = "P2 · 径向边界"
    else:
        # With shadowed interior features, update only the outside of an
        # independently verified flat rim. Do not integrate a hidden floor.
        if np.any((lips < 2.0)):
            return out.reject("缺少清晰台阶")
        rim = float(np.median(lips))
        ring = (~outside) & cv2.dilate(outside.astype("uint8"), np.ones((5, 5), "uint8")).astype(
            bool
        )
        if (
            rim < 2
            or not ring.any()
            or not np.isfinite(z[ring]).all()
            or np.percentile(abs(lips - rim), 98) > 0.25
            or np.percentile(abs(z[ring] - rim), 98) > 0.25
        ):
            return out.reject("外缘高度不稳定，无法独立修正轮廓")
        out.edge_delta_cm3 = (measured - area) * rim / 1000
        origin = report["volume_cm3"]
        out.method = "P2 · 平边轮廓"
    out.exterior_noise_cm3 = float(z[speckle].sum() * g.pitch**2 / 1000)
    value = origin + out.edge_delta_cm3 - out.exterior_noise_cm3
    if not np.isfinite(value) or value <= 0 or abs(value / previous - 1) > 0.003:
        return out.reject("边界复算偏离原实验值超过 0.3%")
    out.value_cm3 = float(value)
    out.status = "双光外缘一致，按两侧实测间距修正边界"
    if out.missing_cells:
        out.status += f"，保留 {out.missing_cells} 格缺测"
    return out
