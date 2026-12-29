"""Opt-in P1 and P2 replay. Keep E6 readings intact; write a separate experiment."""

from __future__ import annotations
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
import hashlib
from pathlib import Path
from time import perf_counter

import numpy as np

from opto3d.laser import extract_dual_centerlines, metric
from opto3d.reconstruction.fusion import Profile
from opto3d.reconstruction.triangulation import triangulate_laser_points
from opto3d.scanning.analysis import evaluate
from opto3d.scanning.calibrations import Rig, read_axis, LASERS
from opto3d.scanning.inspection import signal_counts
from opto3d.scanning.manifest import Scan, iter_profiles
from opto3d.station.correction import fingerprint
from opto3d.utils.image_io import load_image

from . import VERSION, contour, endpoints
from .catalog import read_json
from .polar import MAX_RADIAL_POINTS, radial_trial, Polar


@dataclass
class PrecisionResult:
    base: object
    optical: object
    polar: Polar
    selected: str
    candidate_cm3: float
    shifts: int
    adjusted_frames: int
    notes: list
    images: bool
    elapsed: float
    reason: str
    boundary: contour.Contour | None = None

    def record(self):
        def brief(result):
            d = result.report
            return {
                k: d.get(k)
                for k in (
                    "points",
                    "height_mm3",
                    "slices_mm3",
                    "mesh_mm3",
                    "volume_cm3",
                    "missing_fraction",
                    "missing_bound_cm3",
                    "spread_pct",
                    "channel_agreement",
                    "signal_quality",
                    "compute",
                    "warnings",
                )
            }

        return dict(
            schema="optolab-p2",
            optolab_version=VERSION,
            synthetic=self.base.report["synthetic"],
            comparison_only=True,
            source_unchanged=True,
            images=self.images,
            positions=self.base.report["positions"],
            step_deg=self.base.report["step_deg"],
            reference=brief(self.base),
            optical=brief(self.optical),
            radial=asdict(self.polar),
            contour=asdict(self.boundary) if self.boundary else None,
            adjusted_endpoints=self.shifts,
            adjusted_profiles=self.adjusted_frames,
            method=self.selected,
            candidate_cm3=self.candidate_cm3,
            change_pct=(self.candidate_cm3 / self.base.report["volume_cm3"] - 1) * 100,
            warnings=self.notes,
            selection=self.reason,
            elapsed_s=self.elapsed,
        )


def pair(angle, dark, a, b, rig):
    dims = (rig.camera.image_height, rig.camera.image_width)
    if any(
        q.shape[:2] != dims or q.dtype != np.uint8 or q.shape != dark.shape for q in (a, b, dark)
    ):
        raise ValueError("图像尺寸或通道与相机标定不一致")
    ridges = extract_dual_centerlines(a, b, dark, rig.extraction)
    pairs = []
    for name, image, ridge in zip(LASERS, (a, b), ridges):
        base = metric.refine_profile_pixels(image, dark, ridge, rig.extraction)
        changes = []
        fine = endpoints.refine(image, dark, ridge, rig.extraction, baseline=base, trace=changes)
        signal = signal_counts(image, ridge)

        def make(uv):
            xyz = triangulate_laser_points(
                uv, rig.camera, rig.planes[name], **rig.triangulation
            ).points_3d_mm
            if not len(xyz) or not np.isfinite(xyz).all():
                raise ValueError(f"{angle:g}° · {name} 没有有效三维点")
            return Profile(angle, name, xyz, signal_counts=signal)

        original = make(base)
        pairs.append((original, make(fine) if changes else original, len(changes)))
    return pairs


def analyse(
    pairs,
    axis,
    *,
    step,
    synthetic,
    images=True,
    acquisition=None,
    started=None,
    check=lambda: None,
    progress=lambda *_: None,
):
    """No specimen labels, design dimensions or truth are used to choose an estimate."""
    start = started if started is not None else perf_counter()
    original = []
    accurate = []
    adjusted = changed = 0
    for a, b, k in pairs:
        check()
        original.append(a)
        accurate.append(b)
        adjusted += k
        changed += int(k > 0)
    count = len(original) // 2
    if step not in (0.25, 0.5, 1.0) or count != round(360 / step) or len(original) != 2 * count:
        raise ValueError("需要完整 360° 的双光记录")

    # Only retain the exact surviving views of the pass eligible for radial review.
    # Keeping the two full clouds would defeat the radial point budget.
    radial_input = accurate if changed >= 3 else original
    frames = []
    capture = step <= 0.5 and sum(len(p.points_mm) for p in radial_input) <= MAX_RADIAL_POINTS

    def run(profiles):
        return evaluate(
            profiles,
            axis,
            step=step,
            source="scan.csv",
            synthetic=synthetic,
            replayed=True,
            save_cloud=False,
            position_count=count,
            check=check,
            extra=acquisition,
            on_profiles=frames.extend if capture and profiles is radial_input else None,
        )

    progress("基准复算", 0, 0)
    base = run(original)
    progress("复核曲线端点", 0, 0)
    enhanced = run(accurate) if adjusted else base
    check()
    notes = list(dict.fromkeys(base.report["warnings"] + enhanced.report["warnings"]))
    b = base.report
    q = enhanced.report
    bv = b["volume_cm3"]
    value = bv
    method = "E6"
    if adjusted and (
        q["missing_fraction"] > b["missing_fraction"] + 1.0e-12
        or abs(q["volume_cm3"] / bv - 1) > 0.005
    ):
        notes.append("端点调整增加缺测或主值变化超过 0.5%，请检查原图")
    if notes:
        polar = Polar().reject("有复核提示，未启用径向估计")
        reason = "存在待复核数据，原始读数仅供排查"
    else:
        if changed >= 3:
            method = "P1 · 端点"
            value = q["volume_cm3"]
        progress("径向截面复核", 0, 0)
        polar = radial_trial(
            radial_input, axis, enhanced if changed >= 3 else base, check, records=frames
        )
        if polar.value_cm3 is None:
            reason = polar.status
        elif abs(polar.value_cm3 / value - 1) * 100 <= max(0.01, q["spread_pct"]):
            reason = "径向差异未超过三法极差或 0.01%，保留高度场"
        elif abs(polar.value_cm3 / bv - 1) > 0.005:
            reason = "径向值与原始主值相差超过 0.5%，仅作对照"
            notes.append(reason)
            method, value = "E6", bv
        else:
            method = "P1 · 径向"
            value = polar.value_cm3
            reason = "完整观测与双路一致性检查通过，列出径向对照"
    boundary = contour.Contour(value, method)
    if not notes and frames and len(frames) == len(radial_input):
        progress("测量轮廓边界", 0, 0)
        boundary = contour.refine(
            frames, enhanced if changed >= 3 else base, polar, value, method, check
        )
        if boundary.value_cm3 is not None:
            if abs(boundary.value_cm3 / bv - 1) > 0.005:
                boundary.reject("轮廓法与原始主值相差超过 0.5%")
            else:
                value, method = boundary.value_cm3, boundary.method
                reason = boundary.status
    else:
        if "missing_fraction" in b and b["missing_fraction"] > 0:
            boundary.missing_cells = int(
                np.count_nonzero(base.grid.domain & ~np.isfinite(base.grid.values))
            )
        boundary.reject("保留原判定，未启用轮廓修正")
    check()
    return PrecisionResult(
        base,
        enhanced,
        polar,
        method,
        value,
        adjusted,
        changed,
        notes,
        images,
        perf_counter() - start,
        reason,
        boundary,
    )


def _from_images(scan, rig, progress, check):
    def work(item):
        a, b = item.left, item.right
        if a.background != b.background:
            raise ValueError("精细复算要求同一工位的左右光条共用暗场")
        dark = load_image(a.background, expected_sha256=a.background_hash)
        first = load_image(a.path, expected_sha256=a.file_hash)
        second = load_image(b.path, expected_sha256=b.file_hash)
        return pair(item.angle, dark, first, second, rig)

    # Keep at most two jobs in flight, even with thousands of full-resolution frames.
    with ThreadPoolExecutor(2, thread_name_prefix="p1") as pool:
        pending = deque()
        it = iter(scan.pairs)
        try:
            for i in range(len(scan.pairs)):
                check()
                while len(pending) < 2:
                    p = next(it, None)
                    if p is None:
                        break
                    pending.append(pool.submit(work, p))
                yield from pending.popleft().result()
                progress("处理原图", i + 1, len(scan.pairs))
        finally:
            for job in pending:
                job.cancel()


def recompute(path, *, check=lambda: None, progress=lambda *_: None):
    """Read a single acquisition and its own calibration, without opening a device."""
    start = perf_counter()
    path = Path(path).resolve(strict=True)
    meta = read_json(path.parent / "session.json")
    if (
        not isinstance(meta.get("synthetic"), bool)
        or not meta.get("serial")
        or not meta.get("run_id")
        or meta.get("mode") != "measure"
        or meta.get("analysis_error")
        or not meta.get("synthetic")
        and str(meta.get("serial")).upper().startswith("SIM")
    ):
        raise ValueError("请选择来自工作站、带完整来源与标定副本的工件扫描")
    folder = path.parent / "calibration"
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("未找到本次采集的标定副本")
    progress("核对采集记录", 0, 0)
    scan = Scan.read(path)
    if scan.meta != meta:
        raise ValueError("采集记录在读取时发生了变化")
    for item in scan.pairs:
        for q in (item.left.path, item.right.path, item.left.background, item.right.background):
            if q and not q.resolve().is_relative_to(path.parent):
                raise ValueError("采集清单引用了测量目录以外的文件")
    if any(abs(p.angle - i * scan.step) > 1.0e-5 for i, p in enumerate(scan.pairs)):
        raise ValueError("不支持不等角度的扫描")
    if meta.get("calibration_id"):
        if fingerprint(folder) != meta["calibration_id"]:
            raise ValueError("标定副本与原采集不符")
    elif not scan.images and meta.get("axis_sha256"):
        digest = hashlib.sha256((folder / "calib_axis.yaml").read_bytes()).hexdigest()
        if digest != meta["axis_sha256"]:
            raise ValueError("扫描附带的转轴标定已改变")
    else:
        raise ValueError("缺少与采集记录匹配的标定校验信息")
    if scan.images:
        source = folder / "source.json"
        if source.exists() and read_json(source).get("serial") != meta["serial"]:
            raise ValueError("图像与标定的相机编号不同")
        rig = Rig.load(folder)
        axis = rig.axis
        pairs = _from_images(scan, rig, progress, check)
    else:
        axis = read_axis(folder / "calib_axis.yaml")
        frames = iter_profiles(scan, check=check, progress=lambda i, n: progress("读取截面", i, n))
        pairs = ((p, p, 0) for p in frames)
    return analyse(
        pairs,
        axis,
        step=scan.step,
        synthetic=meta["synthetic"],
        images=scan.images,
        acquisition=meta,
        started=start,
        check=check,
        progress=progress,
    )
