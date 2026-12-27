"""Rigid XY comparison of two independent height maps, strictly for inspection.

A feature raster is used for the fit only. Measurements use nearest observed
cells, never interpolation, completed holes or the manufacturer's intended shape.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import zipfile

import cv2
import numpy as np

from .catalog import Record

CELL_LIMIT = 6_000_000
MIN_HEIGHT_MM = 0.4


@dataclass(frozen=True)
class Sheet:
    x: np.ndarray
    y: np.ndarray
    z: np.ndarray
    domain: np.ndarray
    pitch: float

    @property
    def surface(self):
        return self.domain & (self.z > MIN_HEIGHT_MM)


def _member(archive, key):
    name = key + ".npy"
    info = archive.getinfo(name)
    if info.file_size < 32 or info.file_size > 8 * CELL_LIMIT + 2048 or info.flag_bits & 1:
        raise ValueError("高度图成员过大或格式异常")
    with archive.open(info) as f:
        fmt = np.lib.format
        version = fmt.read_magic(f)
        if version != (1, 0):
            raise ValueError("只支持数值型 NPY 1.0 高度图")
        shape, column_major, kind = fmt.read_array_header_1_0(f)
        nd = 1 if key in ("x_mm", "y_mm") else 2
        if (
            len(shape) != nd
            or min(shape) < 1
            or max(shape) > 32768
            or math.prod(shape) > CELL_LIMIT
            or kind
            not in ((np.dtype(bool),) if key == "domain" else (np.dtype("<f4"), np.dtype("<f8")))
        ):
            raise ValueError("高度图维度或数据类型无效")
        size = math.prod(shape) * kind.itemsize
        if f.tell() + size != info.file_size:
            raise ValueError("高度图长度不正确")
        data = f.read(size + 1)
        if len(data) != size:
            raise ValueError("高度图数据不完整")
        return np.frombuffer(data, kind).reshape(shape, order="F" if column_major else "C")


def load_sheet(record: Record):
    record.unchanged()
    path = record.folder / "height.npz"
    if path.is_symlink() or not path.is_file():
        raise ValueError("结果目录中没有可读的 height.npz")
    if path.stat().st_size > 128 * 1024**2:
        raise ValueError("高度文件过大，单张对照图最多支持六百万格")
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(set(names)) != len(names) or len(names) > 8:
                raise ValueError("高度图含重复或多余成员")
            x, y, z, domain = (_member(archive, k) for k in ("x_mm", "y_mm", "height_mm", "domain"))
    except (
        OSError,
        KeyError,
        EOFError,
        TypeError,
        ValueError,
        zipfile.BadZipFile,
        RuntimeError,
    ) as exc:
        raise ValueError(f"高度图无法解读 · {exc}") from exc
    if (
        z.shape != (len(y), len(x))
        or z.shape != domain.shape
        or not domain.any()
        or np.isinf(z).any()
        or np.any(np.isfinite(z) & ~domain)
        or (z < 0).any()
        or np.any(z > 1000.0)
        or any(
            len(v) < 2
            or not np.isfinite(v).all()
            or np.abs(v).max() > 10000
            or not np.allclose(np.diff(v), record.pitch, atol=1.0e-5, rtol=1.0e-6)
            for v in (x, y)
        )
    ):
        raise ValueError("高度、范围标记或坐标轴与报告不符")
    volume = float(np.nansum(z, dtype="f8")) * record.pitch**2 / 1000
    unknown = 100 * np.count_nonzero(np.isnan(z) & domain) / np.count_nonzero(domain)
    if not math.isclose(volume, record.value, rel_tol=2.0e-7, abs_tol=1.0e-6) or not math.isclose(
        unknown, record.missing, abs_tol=1.0e-5
    ):
        raise ValueError("高度图的体积或缺测率与报告不一致，不能比较")
    return Sheet(x, y, z, domain, record.pitch)


@dataclass(frozen=True)
class Pose:
    dx: float = 0.0
    dy: float = 0.0
    angle: float = 0.0

    def __post_init__(self):
        if (
            not np.isfinite([self.dx, self.dy, self.angle]).all()
            or max(abs(self.dx), abs(self.dy)) > 1000
            or abs(self.angle) > 360
        ):
            raise ValueError("平移或角度无效")

    @property
    def rotation(self):
        c, s = math.cos(math.radians(self.angle)), math.sin(math.radians(self.angle))
        return np.array([[c, -s], [s, c]])

    def transform(self, xy):
        return np.asarray(xy) @ self.rotation.T + [self.dx, self.dy]


@dataclass(frozen=True)
class Estimate:
    pose: Pose | None
    cost: float
    alternative: float | None
    reason: str


def _object(sheet):
    fg = sheet.surface.astype(np.uint8)
    count, labels, stats, centers = cv2.connectedComponentsWithStats(fg, connectivity=8)
    if count < 2 or fg.sum() < 100:
        raise ValueError("工件有效高度不足，无法估计位姿")
    index = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
    x, y, w, h, n = stats[index]
    if n < 0.80 * fg.sum() or min(w, h) < 6:
        raise ValueError("工件分散或主体太窄，请使用手动对齐")
    mask = labels == index
    if np.any(
        mask
        & ~cv2.erode(
            sheet.domain.astype("u1"),
            np.ones((3, 3), np.uint8),
            borderType=cv2.BORDER_CONSTANT,
            borderValue=0,
        ).astype(bool)
    ):
        raise ValueError("工件触及视野边界，自动对齐缺少完整轮廓")
    cy, cx = centers[index][::-1]
    center = np.array([sheet.x[0] + cx * sheet.pitch, sheet.y[0] + cy * sheet.pitch])
    half = math.hypot(max(cx - x, x + w - cx), max(cy - y, y + h - cy)) * sheet.pitch
    high = float(np.percentile(sheet.z[mask], 96))
    relief = np.zeros_like(fg, np.float32)
    relief[mask] = np.clip((high - sheet.z[mask]) / max(3.0, 0.08 * high), 0.0, 1.0)
    f = np.stack([mask, relief, np.isfinite(sheet.z)], axis=-1).astype(np.float32)
    return center, half, n * sheet.pitch**2, high, f


def _affine(angle, dx, dy, n, pitch):
    # Height arrays increase with physical Y (opposite to screen coordinates).
    mat = cv2.getRotationMatrix2D(((n - 1) / 2, (n - 1) / 2), -angle, 1)
    mat[:, 2] += np.array([dx, dy]) / pitch
    return mat


def _warp(q, m, n):
    return cv2.warpAffine(
        q,
        m,
        (n, n),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0,
    )


def _template(sheet, feature, center, n, pitch):
    w = pitch / sheet.pitch
    x = (center[0] - sheet.x[0]) / sheet.pitch - w * (n - 1) / 2
    y = (center[1] - sheet.y[0]) / sheet.pitch - w * (n - 1) / 2
    return _warp(feature, np.array([[w, 0.0, x], [0.0, w, y]]), n)


def _cost(a, b):
    known = a[..., 2] * b[..., 2]
    overlap = known * np.maximum(a[..., 0], b[..., 0])
    support = float(overlap.sum())
    if support < 0.6 * max(float(a[..., 0].sum()), float(b[..., 0].sum()), 100.0):
        return 10.0
    shape = np.abs(a[..., 0] - b[..., 0])
    relief = np.abs(a[..., 1] - b[..., 1]) * np.minimum(a[..., 0], b[..., 0])
    return float(((shape + 1.35 * relief) * known).sum() / support)


def _blend(features):
    return np.ascontiguousarray(features[..., 0] - 0.72 * features[..., 1], dtype=np.float32)


def _norm(degrees):
    return (degrees + 180.0) % 360.0 - 180.0


def register(a: Sheet, b: Sheet, *, translation_only=False, check=lambda: None):
    """Return a suggestion, or abstain if another orientation fits equally well."""
    ca, ra, sa, ha, fa = _object(a)
    cb, rb, sb, hb, fb = _object(b)
    if min(sa, sb) / max(sa, sb) < 0.72 or abs(ha - hb) > max(0.8, 0.1 * max(ha, hb)):
        raise ValueError("高度或轮廓差异过大，请确认是否为同一工件")
    extent = 2 * max(ra, rb) + 6.0

    def templates(n):
        p = extent / n
        return _template(a, fa, ca, n, p), _template(b, fb, cb, n, p), p

    # Search the complete turn. A good outline match alone does not
    # distinguish a square's four directions or a cylinder's arbitrary yaw.
    seeds = [0.0]
    if not translation_only:
        n = 164
        left, right, p = templates(n)
        coarse = []
        for phi in range(-180, 180, 3):
            if phi % 15 == 0:
                check()
            coarse.append((_cost(left, _warp(right, _affine(phi, 0, 0, n, p), n)), float(phi)))
        seeds = []
        for cost, phi in sorted(coarse):
            if all(abs(_norm(phi - v)) > 14 for v in seeds):
                seeds.append(phi)
            if len(seeds) == 6:
                break
    n = max(192, min(512, round(extent / max(a.pitch, b.pitch))))
    left, right, p = templates(n)
    field = _blend(left)
    candidates = []
    for angle in seeds:
        check()
        m = _affine(angle, 0, 0, n, p)
        placed = _warp(right, m, n)
        best = (_cost(left, placed), m)
        try:
            change = np.eye(2, 3, dtype=np.float32)
            motion = cv2.MOTION_TRANSLATION if translation_only else cv2.MOTION_EUCLIDEAN
            _, change = cv2.findTransformECC(
                field,
                _blend(placed),
                change,
                motion,
                (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 45, 1.0e-6),
                None,
                5,
            )
            fit = m @ np.vstack([change, [0.0, 0.0, 1.0]])
            if np.isfinite(fit).all():
                score = _cost(left, _warp(right, fit, n))
                if score < best[0]:
                    best = (score, fit)
        except cv2.error:
            # Insufficient contrast or a singular derivative. Keep the evaluated seed.
            pass
        cost, fit = best
        rotation = fit[:2, :2]
        shift = (
            cb - rotation @ ca + p * (fit @ np.array([(n - 1) / 2, (n - 1) / 2, 1.0]) - (n - 1) / 2)
        )
        degrees = 0.0 if translation_only else _norm(math.degrees(math.atan2(fit[1, 0], fit[0, 0])))
        candidates.append((cost, Pose(float(shift[0]), float(shift[1]), degrees)))
    candidates.sort(key=lambda q: q[0])
    cost, pose = candidates[0]
    runner = next((score for score, v in candidates if abs(_norm(v.angle - pose.angle)) > 12), None)
    if cost > 0.18:
        return Estimate(None, cost, runner, "轮廓或局部高度不一致，未采用自动估计")
    if not translation_only and (runner is None or runner - cost < max(0.012, 0.18 * cost)):
        return Estimate(
            None, cost, runner, "多个角度同样吻合，方向不明确。可确认角度后手动输入，或仅比较平移。"
        )
    return Estimate(
        pose, cost, runner, "仅平移，假定方向相同" if translation_only else "按轮廓和表面细节估计"
    )


@dataclass
class Difference:
    pose: Pose
    reference: Sheet
    aligned: np.ndarray
    domain: np.ndarray
    common: np.ndarray
    delta: np.ndarray
    gained: np.ndarray
    lost: np.ndarray
    p95: float
    median: float
    iou: float
    outside_mm2: float

    @property
    def cell_area(self):
        return self.reference.pitch**2

    def metrics(self, threshold):
        if not 0 < threshold < 1000:
            raise ValueError("高差阈值应为正数")
        return dict(
            median_mm=self.median,
            p95_abs_mm=self.p95,
            footprint_iou=self.iou,
            threshold_mm=float(threshold),
            changed_mm2=float(np.count_nonzero(np.abs(self.delta) > threshold) * self.cell_area),
            same_support_mm2=float(self.common.sum() * self.cell_area),
            newly_observed_mm2=float(self.gained.sum() * self.cell_area),
            newly_missing_mm2=float(self.lost.sum() * self.cell_area),
            outside_mm2=self.outside_mm2,
        )


def compare(a: Sheet, b: Sheet, pose: Pose, *, check=lambda: None):
    """Sample B at R*p_A+t, counting support changes only in the common field."""
    t = pose.rotation
    z = np.full(a.z.shape, np.nan)
    dom = np.zeros_like(a.domain)
    for i in range(0, len(a.y), 128):
        check()
        sl = slice(i, i + 128)
        xx = a.x[None, :]
        yy = a.y[sl, None]
        bx = (t[0, 0] * xx + t[0, 1] * yy + pose.dx - b.x[0]) / b.pitch
        by = (t[1, 0] * xx + t[1, 1] * yy + pose.dy - b.y[0]) / b.pitch
        j = np.floor(bx + 0.5).astype(np.int64)
        k = np.floor(by + 0.5).astype(np.int64)
        ok = (k >= 0) & (j >= 0) & (k < len(b.y)) & (j < len(b.x)) & a.domain[sl]
        jj, kk = j[ok], k[ok]
        z[sl][ok] = b.z[kk, jj]
        dom[sl][ok] = b.domain[kk, jj]
    sa = a.surface
    sb = dom & (z > MIN_HEIGHT_MM)
    common = dom & np.isfinite(a.z) & np.isfinite(z) & (sa | sb)
    if not common.any():
        raise ValueError("对齐后没有可比工件表面")
    delta = np.full_like(z, np.nan)
    delta[common] = z[common] - a.z[common]
    dz = delta[common]
    gained = dom & ~np.isfinite(a.z) & sb
    lost = dom & sa & ~np.isfinite(z)
    iou = float((sa & sb & common).sum() / common.sum())
    return Difference(
        pose,
        a,
        z,
        dom,
        common,
        delta,
        gained,
        lost,
        float(np.percentile(abs(dz), 95)),
        float(np.median(dz)),
        iou,
        float((sa & ~dom).sum() * a.pitch**2),
    )


def check_pair(a, b):
    if a.folder == b.folder:
        raise ValueError("请选两份不同的报告")
    if a.origin != b.origin:
        raise ValueError("不能混用模拟、实采或来源未核的数据")
    if a.case and b.case and a.case != b.case:
        raise ValueError("所选模拟工件不同")
    notes = []
    if (
        (a.run_id and a.run_id == b.run_id)
        or (a.fingerprint and a.fingerprint == b.fingerprint)
        or a.digest == b.digest
    ):
        notes.append("同一数据源，不能证明重复性")
    if a.signature is None or a.signature != b.signature:
        notes.append("测量条件不全或不同，差异仅供排查")
    if a.warnings or b.warnings:
        notes.append("原报告有复核提示")
    return notes
