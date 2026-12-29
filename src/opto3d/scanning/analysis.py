"""Reconstruct the scan, compare independent integrals and publish inspectable results."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import json
from pathlib import Path
import hashlib
from tempfile import TemporaryDirectory
from time import perf_counter

import cv2
import numpy as np

from opto3d import ALGORITHM_VERSION, compute_label
from opto3d.reconstruction.fusion import fuse
from opto3d.reconstruction.agreement import agreement_notes
from opto3d.reconstruction import repeatability
from opto3d.reconstruction.relief import depressions
from opto3d.utils.atomic import write_json, write_text
from opto3d.utils.image_io import save_lossless_image
from opto3d.volume import measure
from opto3d.volume.heightmap import HeightMap
from opto3d.station.cloud import LiveCloud, render_cloud, thin
from opto3d.station.correction import apply_scale, fingerprint
from opto3d.station.reporting import measurement_report
from opto3d.station import sections
from .calibrations import Rig, read_axis
from .manifest import Scan, iter_profiles
from .inspection import summarize_signals, signal_notes
from .sensitivity import compare_echoes, echo_note
from .diagnostics import scan_record


def _noop(*args):
    pass


@dataclass
class Result:
    report: dict
    preview: np.ndarray
    folder: Path | None
    grid: HeightMap | None = None
    cloud: np.ndarray | None = None
    comparison: HeightMap | None = None


def next_directory(parent, tag):
    return Path(parent) / (datetime.now().strftime("%Y%m%d_%H%M%S_%f") + "_" + tag)


def render_heights(grid):
    """BGR height map. Pink is unobserved, dark blue is a measured zero."""
    peak = float(np.nanmax(grid.values))
    level = np.nan_to_num(grid.values, nan=0.0)
    tone = np.clip(level * (255.0 / max(peak, 1.0)), 0, 255).astype("uint8")
    im = cv2.applyColorMap(tone, cv2.COLORMAP_VIRIDIS)
    im[tone == 0] = (56, 36, 21)
    im[np.isnan(grid.values)] = (154, 58, 238)
    im[~grid.domain] = (243, 241, 238)
    return np.flipud(im).copy()


def quality(measurement, step, edge):
    notes = []
    if step > 0.501:
        notes.append("1° 仅供预览，请改用 0.5° 或 0.25° 复测")
    if edge:
        notes.append("有效高度触及测量边界，请将工件移到转台中心")
    if measurement.missing_fraction > 0.002:
        notes.append("缺测超过测量区域的 0.2%，检查暗部、遮挡及曝光")
    elif measurement.missing_bound_mm3 > measurement.height_mm3 * 0.005:
        notes.append("仅缺测一项的体积上界已超过主值的 0.5%")
    if measurement.spread_pct > 0.5:
        notes.append("三法极差超过主值的 0.5%，需复核")
    if not 50_000 <= measurement.height_mm3 <= 800_000:
        notes.append("体积在赛题参考范围 50–800 cm³ 之外")
    return notes


def summary(r):
    origin = "模拟数据 · 不可作为实测成绩" if r["synthetic"] else "采集数据"
    lines = [
        f"光电三维测量   V3.5   /   {r['algorithm']}",
        origin,
        f"来源  {r['source']}",
        f"工位数  {r['positions']}    最大角间隔  {r['step_deg']:g}°",
        f"有效点数  {r['points']:,}    测量半径  {r['radius_mm']:g} mm",
        f"点云计算  {compute_label(r)}    {r.get('compute', {}).get('device', '')}".rstrip(),
        "",
        f"主值      {r['volume_cm3']:.3f} cm³",
        f"分层积分  {r['slices_mm3']/1000:.3f} cm³",
        f"封闭网格  {r['mesh_mm3']/1000:.3f} cm³",
        f"三法极差  {r['spread_pct']:.3f}%",
        f"缺测比例  {r['missing_fraction']*100:.3f}%",
        f"缺测上界  {r['missing_bound_cm3']:.3f} cm³",
        "该上界只考虑未知格点，三法一致也不能排除标定、角度和成像的共同误差。",
        "",
    ]
    for k, label in (("laser_a", "左"), ("laser_b", "右")):
        if k in r.get("signal_quality", {}):
            q = r["signal_quality"][k]
            lines.append(
                f"{label}光条  饱和点 {100*q['saturated_fraction']:.2f}%    最少 {q['minimum_points']} 点（{q['weakest_angle_deg']:g}°）"
            )
    agreement = r.get("channel_agreement", {})
    if agreement.get("common_body_cells", 0) > 0:
        lines.append(
            f"双光对照  {agreement['common_body_cells']} 个共同格点    "
            f"中位高差 {agreement['bias_mm']:+.4f} mm    绝对高差 P95 {agreement['p95_abs_mm']:.4f} mm"
        )
    if "truth_mm3" in r:
        lines.append(
            f"合成真值  {r['truth_mm3']/1000:.3f} cm³    主值误差  {r['errors_pct'][0]:.4f}%"
        )
    reviews = r.get("repeatability", {})
    for k, label in zip(reviews.get("labels", []), ("左", "右")):
        part = reviews["half_turns"].get(k)
        if part and part["median_mm"] is not None:
            lines.append(
                f"{label}光后半圈减前半圈  {part['median_mm']:+.4f} mm    "
                f"稳定对照格点 {part['stable_cells']}    局部异常 {len(part['regions'])} 处"
            )
    if r.get("review_map"):
        lines.append(
            "橙框为双光不一致，白框为前后半圈不一致，红框为疑似多重回波，青框为内部缺测。"
        )
    trial = r.get("echo_sensitivity", {})
    if trial.get("available"):
        lines.extend(
            [
                f"回波对照  假设排除 {trial['excluded_candidates']:,} 个待确认点，原始主值保留",
                f"对照体积  高度场 {trial['height_cm3']:.3f}、分层 {trial['slices_cm3']:.3f}、"
                f"网格 {trial['mesh_cm3']:.3f} cm³",
                f"共同可见区域有 {trial['changed_area_mm2']:.2f} mm² 的高度改变，"
                f"最大差 {trial['max_abs_delta_mm']:.3f} mm。该差值不能作为误差上界。",
            ]
        )
    if r["correction"]["applied"]:
        lines.append(
            f"另列补偿值  {r['display_cm3']:.3f} cm³    系数  {r['correction']['factor']:.7f}"
        )
    else:
        lines.append("补偿状态  " + r["correction"]["reason"])
    if "elapsed_s" in r.get("acquisition", {}):
        lines.append(f"原采集耗时  {r['acquisition']['elapsed_s']:.2f} s")
    if "controller_record" in r.get("acquisition", {}):
        lines.append("下位机  " + scan_record(r["acquisition"], r["positions"]).describe())
        lines.append("控制器记录反映指令和驱动应答，实际转角仍需标靶测量。")
    if r.get("section_file"):
        lines.append("双击截面复核.html 可离线查看两条截面、量取高差或导出 CSV。")
    for region in reviews.get("incomplete_recesses", []):
        x, y = region["center_xy_mm"]
        lines.append(
            f"凹区附近 ({x:.2f}, {y:.2f}) mm 有 {region['missing_cells']} 格缺测，未自动估算该处深度。"
        )
    for i, region in enumerate(r.get("depressions", []), 1):
        x, y = region["center_xy_mm"]
        kind = "盘面可见" if region["kind"] == "platen" else "平底凹区"
        lines.append(
            f"{kind} {i}   位置 ({x:.2f}, {y:.2f}) mm    周边与底部高差 "
            f"{region['depth_mm']:.3f} mm，供定位复核"
        )
    lines.append(f"本次计算及导出耗时  {r['elapsed_s']:.2f} s")
    if r["warnings"]:
        lines.extend(["", "需复核", *("- " + note for note in r["warnings"])])
    lines.extend(
        [
            "",
            "高度图由蓝绿到黄色表示由低到高。深蓝为零，粉色为缺测，浅灰为域外。",
            "点云坐标单位为 mm，原点位于转轴与盘面的交点。",
        ]
    )
    return "\n".join(lines) + "\n"


def _save_ply(path, points):
    # Binary little-endian, millimetres, in the de-rotated platform frame.
    with path.open("xb") as f:
        f.write(
            (
                "ply\nformat binary_little_endian 1.0\ncomment units mm\n"
                f"element vertex {len(points)}\nproperty float x\nproperty float y\n"
                "property float z\nend_header\n"
            ).encode("ascii")
        )
        for i in range(0, len(points), 65536):
            f.write(points[i : i + 65536].astype("<f4").tobytes())


def render_review(image, grid, review):
    """Keep the original heatmap intact. Image rows increase downward."""
    if not review:
        return None
    layers = [(review.get("channels", {"regions": []}), (0, 148, 255))]
    layers.extend((r, (255, 255, 255)) for r in review.get("half_turns", {}).values())
    layers.append(({"regions": review.get("secondary_echo", {}).values()}, (25, 35, 235)))
    layers.append(({"regions": review.get("interior_gaps", [])}, (240, 240, 0)))
    annotated = None
    for check, color in layers:
        for region in check["regions"]:
            if annotated is None:
                annotated = image.copy()
            x0, y0, x1, y1 = region["bounds_xy_mm"]
            lo = (round((x0 - grid.x[0]) / grid.pitch), round((grid.y[-1] - y1) / grid.pitch))
            hi = (round((x1 - grid.x[0]) / grid.pitch), round((grid.y[-1] - y0) / grid.pitch))
            cv2.rectangle(annotated, lo, hi, (34, 40, 45), 4)
            cv2.rectangle(annotated, lo, hi, color, 2)
    return annotated


def evaluate(
    profiles,
    axis,
    *,
    source,
    step,
    radius=90.0,
    pitch=0.20,
    support=0.26,
    adapt=True,
    base_tol=None,
    progress=_noop,
    check=_noop,
    folder=None,
    synthetic=False,
    truth=None,
    started=None,
    position_count=None,
    save_cloud=True,
    extra=None,
    on_cloud=None,
    replayed=False,
    correction=None,
    on_profiles=None,
):
    """Evaluate in mm. Publish report.json last so failed runs are never final readings."""
    start = perf_counter() if started is None else started
    times = {}
    phase = "profiles"
    last = start

    def milestone(name):
        nonlocal last, phase
        check()
        now = perf_counter()
        times[phase] = round(now - last, 6)
        phase, last = name, now
        progress(name, 0, 0)

    if (
        not np.isfinite([radius, pitch, support, step]).all()
        or min(radius, pitch, support, step) <= 0
    ):
        raise ValueError("测量范围和采样参数应为正数")
    # Use the independent empty-platen residual rather than choosing a floor
    # from the specimen itself. Do not interpret near-zero sensor noise as solid.
    if base_tol is None:
        base_tol = float(np.clip(axis.platform_rmse_mm * 3, 0.05, 0.4))
    # Retain a margin for nearest-neighbour queries, but reject distant background
    # before building millions of tree nodes. No infilling of unobserved cells.
    margin = max(
        support, float(np.hypot(0.16, 90 * np.sin(np.deg2rad(step / 2)))) if adapt else 0
    )
    rows = []

    def streamed(source):
        live = LiveCloud(axis, position_count or 1440, on_cloud) if on_cloud else None
        for profile in source:
            check()
            if profile.signal_counts is not None:
                rows.append((profile.laser_id, profile.angle_deg, profile.signal_counts))
            if live:
                live.push(profile)
            yield profile
        if live:
            live.flush()

    agreement, review, disputed = {}, {}, []
    compute = dict(echo="cpu", neighbors="cpu", surface="cpu")
    points = fuse(
        streamed(profiles),
        axis,
        radius=radius + margin,
        checkpoint=milestone,
        require_both=True,
        on_agreement=agreement.update,
        review=review,
        compute=compute,
        on_disputed=disputed.append,
        on_profiles=on_profiles,
    )
    milestone("grid")
    grids = []
    sampling = dict(
        pitch=pitch,
        support=support,
        radius=radius,
        base_tol=base_tol,
        bounds=(-radius, radius, -radius, radius),
        step_deg=step if adapt else None,
    )
    result = measure(
        points,
        **sampling,
        checkpoint=milestone,
        on_grid=grids.append,
        compute=compute,
    )
    grid = grids[0]
    comparison = trial = None
    if disputed:
        milestone("sensitivity")
        trial, comparison = compare_echoes(disputed.pop(), review, result, grid, sampling, check)
    milestone("export")
    image = render_heights(grid)
    cloud = thin(points)
    if on_cloud:
        on_cloud(cloud)
    edge = ((grid.x[None, :] ** 2 + grid.y[:, None] ** 2) > max(0, radius - 2 * pitch) ** 2) & (
        grid.values > max(1.0, base_tol)
    )
    warnings = quality(result, step, bool(np.any(edge)))
    quality_stats = summarize_signals(rows) if rows else (extra or {}).get("signal_quality", {})
    warnings.extend(signal_notes(quality_stats))
    warnings.extend(agreement_notes(agreement, base_tol))
    warnings.extend(repeatability.notes(review, agreement))
    if trial:
        warnings.insert(0, echo_note(trial))
    gaps = repeatability.interior_gaps(grid)
    if gaps:
        review["interior_gaps"] = gaps
        x, y = gaps[0]["center_xy_mm"]
        warnings.append(
            f"工件内部有 {len(gaps)} 处连续缺测，最大区域 {gaps[0]['area_mm2']:.1f} mm²，"
            f"请复核台面 ({x:.1f}, {y:.1f}) mm 附近"
        )
    if synthetic and ((extra or {}).get("case", source) == "X03_FreeformTest"):
        warnings.append("X03 存在局部倒扣，单高度场无法测到悬空区，仅供遮挡复核")
    unresolved = []
    features = depressions(grid, unresolved=unresolved)
    if unresolved:
        review["incomplete_recesses"] = unresolved
    data = dict(
        algorithm=ALGORITHM_VERSION,
        replayed=bool(replayed),
        source=str(source),
        synthetic=bool(synthetic),
        **asdict(result),
        positions=position_count,
        step_deg=step,
        pitch_mm=pitch,
        radius_mm=radius,
        support_mm=support,
        angular_support=bool(adapt),
        base_tolerance_mm=base_tol,
        volume_cm3=result.height_mm3 / 1000.0,
        peak_height_mm=float(np.nanmax(grid.values)),
        missing_bound_cm3=result.missing_bound_mm3 / 1000.0,
        observed_cells=int(np.isfinite(grid.values).sum()),
        warnings=warnings,
        signal_quality=quality_stats,
        channel_agreement=agreement,
        repeatability=review,
        depressions=features,
        assessment="simulation" if synthetic else ("review" if warnings else "measured"),
        timing_s=times,
        compute=compute,
    )
    if trial:
        data["echo_sensitivity"] = trial
    if extra:
        data["acquisition"] = extra
    apply_scale(data, correction)
    if truth is not None:
        data["truth_mm3"] = float(truth)
        data["errors_pct"] = [
            abs(data[k] / truth - 1) * 100 for k in ("height_mm3", "slices_mm3", "mesh_mm3")
        ]
    overlay = render_review(image, grid, review)
    if folder is not None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=False)
        save_lossless_image(image, folder / "height.png")
        if overlay is not None:
            data["review_map"] = "复核定位.png"
            save_lossless_image(overlay, folder / data["review_map"])
        save_lossless_image(render_cloud(cloud, 960, 600), folder / "cloud.png")
        np.savez_compressed(
            folder / "height.npz",
            height_mm=grid.values,
            x_mm=grid.x,
            y_mm=grid.y,
            domain=grid.domain,
            **({"echo_comparison_mm": comparison.values} if comparison is not None else {}),
        )
        if save_cloud:
            check()
            _save_ply(folder / "cloud.ply", points)
    check()
    end = perf_counter()
    times["export"] = round(end - last, 6)
    data["elapsed_s"] = round(end - start, 6)
    if folder is not None:
        # A stop while drawing the PDF must not leave a final-looking reading.
        # The source scan stays available for an explicit replay in every case.
        with TemporaryDirectory(dir=folder, prefix=".pending_") as tmp:
            pending = Path(tmp)
            write_text(pending / sections.FILENAME, sections.viewer(data, grid, comparison))
            data["section_file"] = sections.FILENAME
            check()
            end = perf_counter()
            times["export"] = round(end - last, 6)
            data["elapsed_s"] = round(end - start, 6)
            data["pdf_available"] = (
                measurement_report(data, folder, destination=pending) is not None
            )
            write_text(pending / "测量摘要.txt", summary(data))
            write_json(pending / "report.json", data)
            check()
            for title in (
                "报告导出提示.txt",
                "测量报告.pdf",
                sections.FILENAME,
                "测量摘要.txt",
                "report.json",
            ):
                if (pending / title).is_file():
                    (pending / title).replace(folder / title)
    return Result(
        data, overlay if overlay is not None else image, folder, grid, cloud, comparison
    )


def replay(
    manifest, configuration, *, axis_path=None, progress=_noop, check=_noop, workers=2, **kwargs
):
    start = perf_counter()
    scan = Scan.read(manifest)
    if scan.meta.get("mode") == "axis":
        raise ValueError("这是转轴标定清单，请选择工件扫描清单")
    check()
    # For a relocated dataset the matching snapshot travels with scan.csv.
    config = Path(configuration)
    meta = dict(scan.meta)
    if meta.get("axis_sha256") and axis_path is None:
        if (
            hashlib.sha256((config / "calib_axis.yaml").read_bytes()).hexdigest()
            != meta["axis_sha256"]
        ):
            raise ValueError("截面所附轴标定已改变，请恢复原版后再复算")
    if meta.get("calibration_id") and (
        axis_path or fingerprint(config) != meta["calibration_id"]
    ):
        if axis_path is None and config.resolve() == (scan.path.parent / "calibration").resolve():
            raise ValueError("采集时的标定副本已改变，已中止自动复算")
        meta.pop("calibration_id", None)
    if scan.images:
        identity = config / "source.json"
        if identity.exists() and scan.meta.get("serial"):
            if json.loads(identity.read_text("utf8"))["serial"] != scan.meta["serial"]:
                raise ValueError("扫描相机与标定相机不一致")
        rig = Rig.load(config, axis_path=axis_path)
        axis = rig.axis
    else:
        rig = None
        # A CSV already contains metric camera-frame points. No laser calibration
        # or camera SDK is required to read it.
        axis = read_axis(axis_path or config / "calib_axis.yaml")
    frames = iter_profiles(
        scan, rig, workers=workers, progress=lambda n, t: progress("profiles", n, t), check=check
    )
    return evaluate(
        frames,
        axis,
        source=scan.path.name,
        step=scan.step,
        started=start,
        synthetic=bool(scan.meta.get("synthetic", False)),
        position_count=len(scan.pairs),
        extra=meta,
        replayed=True,
        progress=progress,
        check=check,
        **kwargs,
    )


def simulate(case, step=0.5, *, progress=_noop, check=_noop, **kwargs):
    from opto3d.simulation import scan, ALL_TARGETS

    start = perf_counter()
    progress("simulate", 0, 0)
    frames, axis = scan(case, step, check=check)
    check()
    return evaluate(
        frames,
        axis,
        source=case,
        step=step,
        radius=60.0,
        started=start,
        position_count=len(frames) // 2,
        synthetic=True,
        truth=ALL_TARGETS[case],
        progress=progress,
        check=check,
        **kwargs,
    )
