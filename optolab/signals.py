"""Compare recorded stripes without opening the SDK, camera or serial port."""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import re
import numpy as np

from opto3d.laser import LaserExtractionConfig, extract_dual_centerlines, extract_laser_centerline
from opto3d.scanning.inspection import signal_counts
from opto3d.scanning.alignment import load_triplet
from opto3d.scanning.manifest import Scan
from opto3d.utils.config_loader import load_yaml_config, project_root
from opto3d.utils.image_io import load_image
from .catalog import read_json, number, inspect_tree

SINGLE = re.compile(r"(.+)_on_(\d+)us\.(png|bmp)$", re.I)


@dataclass(frozen=True)
class FrameSet:
    folder: Path
    kind: str
    exposure: float
    gain: float | None
    serial: str
    synthetic: bool | None
    ids: tuple = ()
    angle: float | None = None

    def read(self):
        if self.kind == "triplet":
            return load_triplet(self.folder)
        if self.kind == "scan":
            a, b = self.ids
            return (
                load_image(a.background, expected_sha256=a.background_hash),
                load_image(a.path, expected_sha256=a.file_hash),
                load_image(b.path, expected_sha256=b.file_hash),
            )
        return tuple(load_image(p) for p in self.ids)


@dataclass(frozen=True)
class Line:
    points: int
    saturated: float
    strength: float
    coverage: int
    longest_gap: int
    touches_edge: bool
    threshold: float

    @property
    def reason(self):
        if self.points < 40:
            return "信号不足"
        if self.saturated > 0.05:
            return "饱和偏高"
        return "可比较"


@dataclass
class Stripe:
    source: FrameSet
    channels: tuple[Line, ...]
    images: tuple[np.ndarray, ...] = ()
    points: tuple[np.ndarray, ...] = ()
    diffs: tuple[np.ndarray, ...] = ()

    @property
    def reason(self):
        return next((s.reason for s in self.channels if s.reason != "可比较"), "可比较")


@dataclass(frozen=True)
class Ranking:
    index: int | None
    reason: str


def _exposure(data, key):
    return number(data.get(key), "曝光时间", minimum=1, maximum=1.0e6)


def _gain(data):
    return number(data["gain_db"], "增益") if data.get("gain_db") is not None else None


def collect(folder):
    """E6 stationary triplets or the project's matching historical on/off pairs."""
    folder = Path(folder)
    if folder.is_file():
        if folder.name.lower() != "scan.csv":
            raise ValueError("请选择完整扫描清单 scan.csv 或曝光照片目录")
        scan = Scan.read(folder)
        if not scan.images:
            raise ValueError("此记录只含三维截面，没有原图可供曝光诊断")
        meta = scan.meta
        out = []
        for p in scan.pairs:
            if p.left.background != p.right.background or any(
                not f.resolve().is_relative_to(scan.path.parent)
                for f in (p.left.path, p.right.path, p.left.background)
            ):
                raise ValueError("需要同一目录内共用暗场的原图")
            out.append(
                FrameSet(
                    scan.path.parent,
                    "scan",
                    _exposure(meta, "exposure_us"),
                    _gain(meta),
                    str(meta.get("serial", "")),
                    meta.get("synthetic"),
                    (p.left, p.right),
                    p.angle,
                )
            )
        return out
    results = []
    for path, names, problem in inspect_tree(folder, max_depth=3):
        if problem:
            raise ValueError(problem)
        if "triplet.json" in names:
            info = read_json(path / "triplet.json")
            if not all(k in names for k in ("off.bmp", "a.bmp", "b.bmp")):
                raise ValueError("双光三帧不完整 · " + path.name)
            results.append(
                FrameSet(
                    path,
                    "triplet",
                    _exposure(info, "exposure_us"),
                    _gain(info),
                    str(info.get("serial", "")),
                    info.get("synthetic"),
                )
            )
        for name in sorted(names):
            match = SINGLE.fullmatch(name)
            if not match:
                continue
            tag, us, ext = match.groups()
            back = tag + "_off_" + us + "us." + ext
            if back not in names:
                raise ValueError("缺少配对暗场 · " + back)
            off, on = path / back, path / name
            info = [
                read_json(p.with_suffix(".json")) if p.with_suffix(".json").is_file() else {}
                for p in (off, on)
            ]
            settings = [
                (
                    x.get("serial_number", ""),
                    x.get("exposure_time_us", int(us)),
                    _gain(x),
                    x.get("synthetic"),
                )
                for x in info
            ]
            if settings[0] != settings[1]:
                raise ValueError("暗场与开光照片的相机、曝光或增益不一致")
            serial, exp, gain, synthetic = settings[0]
            exp = number(exp, "曝光时间", minimum=1, maximum=1.0e6)
            if abs(exp - int(us)) > max(2.0, 0.02 * exp):
                raise ValueError("文件名和曝光记录不一致")
            results.append(FrameSet(path, "single", exp, gain, str(serial), synthetic, (off, on)))
    if not results:
        raise ValueError("未找到 triplet.json 三帧或 *_on_2000us.png 与 *_off_2000us.png 配对照片")
    if len(results) > 400:
        raise ValueError("曝光组过多，请缩小照片目录或直接选择 scan.csv")
    return sorted(results, key=lambda q: (q.exposure, q.folder.name))


def describe(image, ridge):
    n, sat = signal_counts(image, ridge)
    if not n:
        return Line(0, 0.0, 0.0, 0, 0, False, float(ridge.threshold_used))
    points = ridge.points_xy
    centered = points - points.mean(0)
    # Count independent occupied positions along the dominant stripe direction.
    # Extra peaks at the same position cannot inflate this length like raw counts.
    eig, vec = np.linalg.eigh(centered.T @ centered)
    t = np.unique(np.rint(centered @ vec[:, -1]).astype("i4"))
    # At least one pixel of continuity is meaningful for Steger's lattice.
    occupied = np.unique(np.floor_divide(t, 2))
    edge = bool(np.any(points < 1.0) or np.any(points >= [image.shape[1] - 2, image.shape[0] - 2]))
    return Line(
        n,
        sat / n,
        float(np.median(ridge.intensities)),
        2 * len(occupied),
        int(max(0, int(np.diff(t).max(initial=1)) - 1)),
        edge,
        float(ridge.threshold_used),
    )


def analyse_frame(frame, *, retain=True):
    cfgfile = project_root() / "config/laser_stage1.yaml"
    if frame.kind == "scan":
        own = frame.folder / "calibration/laser_stage1.yaml"
        if own.exists():
            cfgfile = own
    cfg = LaserExtractionConfig.from_dict(load_yaml_config(cfgfile))
    images = frame.read()
    dark = images[0]
    if any(
        v.dtype != np.uint8
        or v.shape != dark.shape
        or not (v.ndim == 2 or v.ndim == 3 and v.shape[2] == 3)
        for v in images
    ):
        raise ValueError("光条输入要求相同尺寸的 8 位图像")
    lasers = images[1:]
    if len(lasers) == 2:
        ridges = extract_dual_centerlines(*lasers, dark, cfg)
    else:
        ridges = (extract_laser_centerline(lasers[0], dark, cfg),)
    stats = tuple(describe(im, q) for im, q in zip(lasers, ridges))
    if not retain:
        return Stripe(frame, stats)
    return Stripe(
        frame, stats, images, tuple(q.points_xy for q in ridges), tuple(q.diff_map for q in ridges)
    )


def rank(rows):
    if not rows:
        return Ranking(None, "没有光条记录")
    if any(r.source.kind == "scan" for r in rows):
        return Ranking(None, "同一整圈的工位只能定位弱光和饱和，不能比较不同曝光")
    if (
        len(
            {
                (r.source.kind, r.source.serial, r.source.gain, r.source.synthetic, len(r.channels))
                for r in rows
            }
        )
        != 1
    ):
        return Ranking(None, "不同设备、增益或来源不能混合比较")
    if len({r.source.exposure for r in rows}) < 2:
        return Ranking(None, "至少要有两档曝光才能比较")
    if not rows[0].source.serial or rows[0].source.gain is None:
        return Ranking(None, "缺少设备或增益信息，无法确认曝光条件")
    good = [i for i, r in enumerate(rows) if r.reason == "可比较"]
    if not good:
        return Ranking(None, "没有同时满足点数和饱和条件的曝光")
    channels = range(len(rows[0].channels))
    # Estimate the upper extent from two distinct settings when possible.
    # A single long, blooming stripe is a poor estimate of useful coverage.
    # When only two settings exist still require 90% of the larger span.
    exposures = {row.source.exposure for row in rows}
    peak = []
    for j in channels:
        spans = sorted(
            (
                np.median([r.channels[j].coverage for r in rows if r.source.exposure == e])
                for e in exposures
            ),
            reverse=True,
        )
        peak.append(float(np.mean(spans[:2])) if len(spans) > 2 else spans[0])
    candidates = [
        i for i in good if all(rows[i].channels[j].coverage >= 0.9 * peak[j] for j in channels)
    ]
    if not candidates:
        return Ranking(None, "低饱和照片中没有一档同时达到各路参考覆盖的 90%")
    k = min(candidates, key=lambda i: rows[i].source.exposure)
    tip = "同一静态场景下，取各路覆盖达到参考值 90%、饱和不超过 5% 的最短曝光"
    if any(s.touches_edge for s in rows[k].channels):
        tip += "。光条触及画面边缘，请核查取景"
    return Ranking(k, tip)


def measure_folder(folder, *, check=lambda: None, progress=lambda *_: None):
    frames = collect(folder)
    rows = []
    for i, frame in enumerate(frames, 1):
        check()
        rows.append(analyse_frame(frame, retain=False))
        progress("提取光条", i, len(frames))
    return rows, rank(rows)
