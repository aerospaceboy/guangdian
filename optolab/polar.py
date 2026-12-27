"""Direct radial integration for complete, near-diametral dual-laser scans.

This optional check is independent of the measurement object's type and volume.
Its gates test measured support, coverage and left/right repeatability.
"""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from opto3d.reconstruction.fusion import fuse, rewind


@dataclass
class Polar:
    value_cm3: float | None = None
    status: str = ""
    results_cm3: tuple[float, float] | None = None
    channel_difference_pct: float | None = None
    unsupported_area_mm2: float = 0.0
    boundary_gap_mm2: float = 0.0
    boundary_gap_pct: float = 0.0
    axis_p99_mm: float = 0.0
    radial_limit_mm: float = 0.0
    outer_grid_cm3: float = 0.0

    def reject(self, message):
        self.status = message
        self.value_cm3 = None
        return self


def ordered_profiles(profiles, axis, radius, filtered, check):
    """Locate the exact original frame of every surviving E6 sample.

    Refuse ambiguous duplicate-row assignments and any order discrepancy.
    No individual rejected echo can re-enter the new integral.
    """
    names = sorted({p.laser_id for p in profiles})
    if len(names) != 2:
        raise ValueError("需要两路点云")
    basis = axis.basis().T
    rows = []
    keys = []
    for i, name in enumerate(names):
        for p in profiles:
            if p.laser_id != name:
                continue
            if len(rows) % 64 == 0:
                check()
            a = rewind(p.points_mm, p.angle_deg, axis) @ basis
            active = np.isfinite(a).all(1) & (a[:, 0] ** 2 + a[:, 1] ** 2 <= radius**2)
            rows.append(a[active])
            keys.append((i, float(p.angle_deg)))
    ends = np.cumsum(list(map(len, rows)))
    contents = np.vstack(rows)
    del rows
    if len(contents) == len(filtered):
        mask = np.ones(len(contents), bool)
    else:
        key = np.dtype((np.void, 3 * 8))
        mask = np.isin(contents.view(key).ravel(), np.ascontiguousarray(filtered).view(key).ravel())
    if not np.array_equal(contents[mask], filtered):
        raise ValueError("无法将筛选后的点唯一对应到各光条")
    at = np.cumsum(mask)[np.maximum(ends - 1, 0)]
    at[ends == 0] = 0
    return list(zip(keys, np.split(filtered, at[:-1])))


def _ring_area(left, right):
    # The line covers two half-rays. Its signed antiderivative is t*|t|/2.
    return (right * np.abs(right) - left * np.abs(left)) * 0.5


def _integrate(records, grid, *, radius, base_tol, support, check):
    volumes = [[], []]
    blanks = []
    deltas = []
    side_gap = 0.0
    times = [[], []]
    for frame, ((channel, angle), p) in enumerate(records):
        if frame % 32 == 0:
            check()
        p = p[p[:, 2] >= -base_tol]
        if len(p) < 40 or not np.isfinite(p).all():
            return Polar().reject("局部光条点数不足")
        xy = p[:, :2]
        norm = np.hypot(xy[:, 0], xy[:, 1])
        d = xy[np.argmax(norm)] / max(norm.max(), 1.0e-12)
        side = np.copysign(norm, xy @ d)
        order = np.argsort(side, kind="stable")
        s = side[order]
        z = np.where(p[order, 2] <= base_tol, 0.0, p[order, 2])
        # Signed distance to the ideal radial line bounds axis misplacement.
        deltas.append(np.percentile(abs(xy[:, 0] * d[1] - xy[:, 1] * d[0]), 99))
        if s[0] > -radius + 2.0 or s[-1] < radius - 2.0:
            return Polar().reject("截面未覆盖测量直径")
        if any(np.median(end) > max(0.12, base_tol) or end.max() > 0.4 for end in (z[:6], z[-6:])):
            return Polar().reject("截面外缘未确认盘面")
        mid = (s[1:] + s[:-1]) * 0.5
        lo = np.clip(np.maximum(s - support, np.r_[-np.inf, mid]), -radius, radius)
        hi = np.clip(np.minimum(s + support, np.r_[mid, np.inf]), -radius, radius)
        volume = float(z @ _ring_area(lo, hi))
        frame_no = len(volumes[channel])
        times[channel].append(angle)
        volumes[channel].append(volume)
        # A gap longer than two footprints is never bridged by the endpoints.
        # Count omitted intervals explicitly even if both ends are at the base.
        u, v = np.r_[-radius, hi], np.r_[lo, radius]
        gap = np.flatnonzero(v > u + 1.0e-9)
        if gap.size:
            start, stop = u[gap], v[gap]
            if np.max(stop - start) > 6.0:
                return Polar().reject("存在过长的未观测截面")
            near = np.maximum(np.r_[0.0, z][gap], np.r_[z, 0.0][gap]) > 0.4
            side_gap += _ring_area(start[near], stop[near]).sum()
            blanks.append((channel, frame_no, start, stop, d))
    total = len(volumes[0])
    if (
        total not in (720, 1440)
        or total != len(volumes[1])
        or any(
            not np.allclose(np.sort(v), np.arange(total) * (360 / total), rtol=0, atol=1.0e-6)
            for v in times
        )
    ):
        return Polar().reject("未得到等间隔整圈的双路光条")
    peak = float(np.max(deltas))
    factor = np.pi / (2 * total)
    surface = np.count_nonzero(grid.values > 0.4) * grid.pitch**2
    q = Polar(
        axis_p99_mm=peak,
        boundary_gap_mm2=float(side_gap * factor),
        boundary_gap_pct=float(100 * side_gap * factor / max(surface, 1.0e-10)),
    )
    if peak > 0.15:
        return q.reject("光条偏离转轴，径向积分条件不足")
    if q.boundary_gap_pct > 0.2:
        return q.reject("轮廓附近的截面间隙过大")
    # Each short break requires independent coverage from the fused grid.
    # One cell of missing evidence invalidates this optional cross-check.
    tally = 0
    for n, (channel, index, start, stop, d) in enumerate(blanks):
        if n % 64 == 0:
            check()
        width = stop - start
        count = np.maximum(1, np.ceil(width / (grid.pitch * 0.5)).astype(int))
        tally += count.sum()
        if tally > 2_000_000:
            return q.reject("截面缺测范围过大")
        step = np.repeat(width / count, count)
        idx = np.arange(count.sum()) - np.repeat(np.cumsum(count) - count, count)
        x = np.repeat(start, count) + step * (idx + 0.5)
        i = np.rint((x * d[0] - grid.x[0]) / grid.pitch).astype(int)
        j = np.rint((x * d[1] - grid.y[0]) / grid.pitch).astype(int)
        if (i < 0).any() or (i >= len(grid.x)).any() or (j < 0).any() or (j >= len(grid.y)).any():
            return q.reject("间隙位于测量域外")
        values = grid.values[j, i]
        if not np.isfinite(values).all():
            return q.reject("另一视角也没有足够测量证据")
        areas = _ring_area(x - step / 2, x + step / 2)
        q.unsupported_area_mm2 += float(areas.sum() * factor)
        volumes[channel][index] += float(values @ areas)
    a, b = [float(np.mean(v) * np.pi / 1000) for v in volumes]
    q.results_cm3 = (a, b)
    estimate = 0.5 * (a + b)
    if not np.isfinite(estimate) or estimate <= 0:
        return q.reject("截面积分未得到正体积")
    q.channel_difference_pct = abs(a - b) * 100 / estimate
    if q.channel_difference_pct > 0.15:
        return q.reject("两路独立截面积分的差异超过 0.15%")
    q.value_cm3 = estimate
    q.status = "得到径向对照值"
    return q


def radial_trial(profiles, axis, result, check=lambda: None):
    report = result.report
    if report["warnings"] or report["step_deg"] > 0.501 or report["missing_fraction"] > 0:
        return Polar().reject("原图或高度场需复核，保留缺测，不计算径向值")
    if sum(len(q.points_mm) for q in profiles) > 4_000_000:
        return Polar().reject("原始点数超过径向复核的内存预算")
    radius = report["radius_mm"]
    support = report["support_mm"]
    margin = max(support, float(np.hypot(0.16, 90 * np.sin(np.deg2rad(report["step_deg"] / 2)))))
    filtered = fuse(
        profiles, axis, radius=radius + margin, require_both=True, checkpoint=lambda *_: check()
    )
    if len(filtered) != report["points"]:
        return Polar().reject("两次点云筛选不一致")
    try:
        records = ordered_profiles(profiles, axis, radius + margin, filtered, check)
    except ValueError as exc:
        return Polar().reject(str(exc))
    # Keep the original measured outer annulus. Its discrete grid cells
    # may be clipped by the circular domain, so no polar sample can prove
    # support there by rounding to the nearest grid centre.
    g = result.grid
    rho2 = g.x[None, :] ** 2 + g.y[:, None] ** 2
    limit = float(np.sqrt(rho2[g.values > 0.4].max(initial=0))) + 3.0
    if limit > radius - 2 * g.pitch:
        return Polar().reject("工件过于靠近边界")
    extra = float(np.sum(g.values[g.domain & (rho2 >= limit**2)]) * g.pitch**2 / 1000)
    q = _integrate(
        records, g, radius=limit, base_tol=report["base_tolerance_mm"], support=support, check=check
    )
    q.radial_limit_mm = limit
    q.outer_grid_cm3 = extra
    if q.value_cm3 is not None:
        q.value_cm3 += extra
    if q.value_cm3 is not None and abs(q.value_cm3 / report["volume_cm3"] - 1) > 0.005:
        return q.reject("径向值与高度场差异超过 0.5%，请复核")
    return q
