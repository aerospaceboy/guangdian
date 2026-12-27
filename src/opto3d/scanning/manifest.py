"""Validate one revolution before opening large image sets, then reconstruct in angle order."""

from __future__ import annotations

import csv
import hashlib
import re
import zipfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from io import BytesIO, TextIOWrapper
import json
from pathlib import Path
from stat import S_ISREG
from typing import Callable
import numpy as np

from opto3d.laser import extract_dual_centerlines, extract_laser_centerline
from opto3d.camera.frame_counter import follows
from opto3d.laser.metric import refine_profile_pixels
from opto3d.reconstruction.fusion import Profile
from opto3d.reconstruction.triangulation import triangulate_laser_points
from opto3d.utils.image_io import load_image
from .calibrations import LASERS, Rig
from .inspection import signal_counts
from .diagnostics import scan_record
from . import bundle


@dataclass(frozen=True)
class Exposure:
    path: Path
    background: Path | None = None
    key: str | None = None
    file_hash: str | None = None
    background_hash: str | None = None


@dataclass(frozen=True)
class Pair:
    angle: float
    left: Exposure
    right: Exposure


@dataclass(frozen=True)
class Scan:
    path: Path
    pairs: tuple[Pair, ...]
    step: float
    images: bool
    meta: dict
    snapshot: zipfile.ZipFile | None = field(default=None, compare=False, repr=False)

    @classmethod
    def read(cls, path):
        path = Path(path).resolve()
        if path.stem.lower().startswith("incomplete") or path.suffix.lower() != ".csv":
            raise ValueError("请选择完整一圈的 scan.csv，不能处理未完成的清单")
        info = path.parent / "session.json"
        meta = json.loads(info.read_text("utf-8-sig")) if info.exists() else {}
        if info.exists() and (not isinstance(meta, dict) or meta.get("status") != "complete"):
            raise ValueError("采集记录未完成，不生成测量结果")
        groups = {}
        files = set()
        frame_info = {}
        raw = None
        sealed = meta.get("acquisition_algorithm") == "E6" or "manifest_sha256" in meta
        if sealed or meta.get("format") == "npz":
            with path.open("rb") as stream:
                raw = stream.read(16 * 1024**2 + 1)
            if len(raw) > 16 * 1024**2:
                raise ValueError("整圈截面索引过大")
            if meta.get("format") != "npz" and hashlib.sha256(raw).hexdigest() != meta.get(
                "manifest_sha256"
            ):
                raise ValueError("采集清单与原记录不一致，请恢复原文件")
        with TextIOWrapper(
            BytesIO(raw) if raw is not None else path.open("rb"), encoding="utf-8-sig", newline=""
        ) as f:
            reader = csv.DictReader(f)
            fields = reader.fieldnames or []
            mode = {"on", "off"} <= set(fields)
            packed = "npz_key" in fields
            digest_fields = {"file_sha256", "off_sha256"} if mode else {"file_sha256"}
            present = {"file_sha256", "off_sha256"}.intersection(fields)
            if present != (digest_fields if sealed and not packed else set()):
                raise ValueError("清单与采集记录的文件校验字段不一致")
            frame_keys = {"on_frame", "off_frame", "exposure_us", "gain_db"}
            if frame_keys.intersection(fields) and not frame_keys.issubset(fields):
                raise ValueError("帧号和曝光记录不完整")
            if (
                int("csv" in fields) + int(mode) + int(packed) != 1
                or (not mode and bool({"on", "off"}.intersection(fields)))
                or (meta.get("format") == "npz") != packed
                or not {"angle_deg", "laser_id"} <= set(fields)
                or len(fields) != len(set(fields))
            ):
                raise ValueError("清单需包含角度、通道及唯一格式的图像、CSV 或 NPZ 索引")
            for line, row in enumerate(reader, 2):
                try:
                    angle = float(row["angle_deg"])
                    laser = row["laser_id"]
                    if not np.isfinite(angle) or not 0 <= angle < 360 or laser not in LASERS:
                        raise ValueError
                    group = groups.setdefault(angle, {})
                    if laser in group:
                        raise ValueError
                    src = path.parent / (
                        bundle.ARCHIVE if packed else row["on" if mode else "csv"]
                    )
                    bg = (path.parent / row["off"]) if mode else None
                    if not packed and (mode or meta.get("run_id")):
                        if src == bg or src in files:
                            raise ValueError
                        files.add(src)
                    if "on_frame" in fields:
                        numbers = (int(row["off_frame"]), int(row["on_frame"]))
                        settings = (float(row["exposure_us"]), float(row["gain_db"]))
                        if (
                            not np.isfinite(settings).all()
                            or settings[0] <= 0
                            or min(numbers) < 0
                            or numbers[0] == numbers[1]
                        ):
                            raise ValueError
                        frame_info[angle, laser] = (numbers, settings)
                    if any(not re.fullmatch("[a-f0-9]{64}", row.get(k) or "") for k in present):
                        raise ValueError
                    group[laser] = Exposure(
                        src,
                        bg,
                        row["npz_key"] if packed else None,
                        row.get("file_sha256"),
                        row.get("off_sha256"),
                    )
                except (KeyError, ValueError, TypeError) as exc:
                    raise ValueError(f"扫描清单第 {line} 行角度、通道或文件重复或无效") from exc
        angles = sorted(groups)
        if not angles or any(len(p) != 2 for p in groups.values()):
            raise ValueError("每个角度必须有左右两路数据")
        gaps = np.diff([*angles, angles[0] + 360])
        if gaps.max() > 1.001 or gaps.min() < 1e-5:
            raise ValueError("扫描未覆盖完整一圈或角度重复，最大间隔须不超过 1°")
        # Old controller exports have no session.json. A missing paired angle
        # in a uniform 0.25 or 0.5 degree command sequence still leaves a gap <= 1.
        if (
            "step_deg" not in meta
            and mode
            and np.allclose(
                np.array(angles) * 4, np.rint(np.array(angles) * 4), atol=1e-6, rtol=0
            )
            and not np.allclose(gaps, gaps[0], rtol=0, atol=1e-6)
        ):
            raise ValueError("指令角度间隔不一致，可能缺少工位")
        if "step_deg" in meta:
            expected = float(meta["step_deg"])
            if expected not in (0.25, 0.5, 1) or not np.allclose(
                gaps, expected, atol=1e-5, rtol=0
            ):
                raise ValueError("角度序列与采集步距不一致")
            if meta.get("positions", len(angles)) != len(angles):
                raise ValueError("记录的工位数与清单不符")
            if meta.get("completed", len(angles)) != len(angles):
                raise ValueError("已完成的工位数与清单不符")
        if meta.get("run_id"):
            if not frame_info or angles[0] != 0:
                raise ValueError("整圈采集缺少帧号或相对零度")
            if (meta.get("format") in ("bmp", "png")) != mode or meta.get("format") not in (
                "bmp",
                "png",
                "csv",
                "npz",
            ):
                raise ValueError("原始图像或截面格式与采集记录不一致")
            if not isinstance(meta.get("synthetic"), bool):
                raise ValueError("数据来源不明确")
            if any(
                (meta.get("exposure_us"), meta.get("gain_db")) != s
                for _, s in frame_info.values()
            ):
                raise ValueError("采集曝光或增益与清单不一致")
        if meta.get("controller") == "E6" or "controller_record" in meta:
            scan_record(meta, len(angles))
        snapshot = None
        if packed:
            snapshot = bundle.check_bundle(path.parent / bundle.ARCHIVE, raw, meta, len(angles))
        pairs = []
        observed = set()
        previous = None
        settings = None
        for index, angle in enumerate(angles):
            a, b = (groups[angle][key] for key in LASERS)
            if packed and (a.key, b.key) != bundle.keys(index):
                raise ValueError("截面索引与工位或激光通道不匹配")
            if frame_info:
                (num_a, setting_a), (num_b, setting_b) = (frame_info[angle, k] for k in LASERS)
                if (
                    a.background != b.background
                    or a.background_hash != b.background_hash
                    or num_a[0] != num_b[0]
                    or setting_a != setting_b
                    or settings not in (None, setting_a)
                ):
                    raise ValueError(f"{angle:g}° 暗场、曝光或增益不一致")
                settings = setting_a
                for n in (num_a[0], num_a[1], num_b[1]):
                    if not follows(previous, n):
                        raise ValueError(f"{angle:g}° 帧号不连续")
                    previous = n
            if mode and (a.background in files or b.background in files):
                raise ValueError("暗场帧不能同时作为开光帧")
            for p in (() if packed else {a.path, b.path, a.background, b.background} - {None}):
                stat = p.stat()
                if not S_ISREG(stat.st_mode) or stat.st_size == 0:
                    raise FileNotFoundError(f"扫描文件缺失或为空 · {p}")
                # A recorded triplet owns exactly one distinct dark image.
                # Use file identity to include aliases, links and '..' paths.
                # Older imports without frame numbers can share a dark field.
                if frame_info:
                    identity = (stat.st_dev, stat.st_ino) if stat.st_ino else p.resolve()
                    if identity in observed:
                        raise ValueError(f"{angle:g}° 复用其他帧的文件或暗场 · {p.name}")
                    observed.add(identity)
            pairs.append(Pair(angle, a, b))
        return cls(path, tuple(pairs), float(gaps.max()), mode, meta, snapshot)


def _read_xyz(path, digest=None):
    if digest is not None:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"三维截面校验不通过 · {path.name}")
        stream = BytesIO(raw)
    else:
        stream = path.open("rb")
    with TextIOWrapper(stream, encoding="utf-8-sig") as f:
        if next(csv.reader(f), [])[:3] != ["x_mm", "y_mm", "z_mm"]:
            raise ValueError(f"非相机坐标截面 · {path}")
        xyz = np.loadtxt(f, delimiter=",", usecols=(0, 1, 2), ndmin=2)
    if not len(xyz) or not np.isfinite(xyz).all():
        raise ValueError(f"截面缺失或坐标异常 · {path}")
    return xyz


def reconstruct(angle, left, right, dark, rig: Rig, *, right_dark=None, chord_probe=None):
    """Return two complete camera-frame profiles, never the large temporary image maps."""
    dims = (rig.camera.image_height, rig.camera.image_width)
    if any(
        im.shape[:2] != dims or im.dtype != np.uint8
        for im in (dark, left, right, right_dark)
        if im is not None
    ):
        raise ValueError(f"{angle:g}° 图像尺寸或位深与相机标定不符")
    if right_dark is None:
        ridges = extract_dual_centerlines(left, right, dark, rig.extraction)
    else:
        ridges = (
            extract_laser_centerline(left, dark, rig.extraction),
            extract_laser_centerline(right, right_dark, rig.extraction),
        )
    result = []
    for laser, ridge, image, background in zip(
        LASERS, ridges, (left, right), (dark, dark if right_dark is None else right_dark)
    ):
        pixels = refine_profile_pixels(image, background, ridge, rig.extraction)
        xyz = triangulate_laser_points(
            pixels, rig.camera, rig.planes[laser], **rig.triangulation
        ).points_3d_mm
        if chord_probe:
            result.append(chord_probe(angle, laser, xyz, ridge.diff_map))
            continue
        if not len(xyz) or not np.isfinite(xyz).all():
            raise ValueError(f"{angle:g}° {laser} 无有效三维点，请检查曝光、光路与通道")
        result.append(Profile(angle, laser, xyz, signal_counts=signal_counts(image, ridge)))
    return tuple(result)


def read_pair(pair: Pair, rig: Rig | None, *, reader=None):
    a, b = pair.left, pair.right
    if a.key is not None:
        if reader is None:
            with zipfile.ZipFile(a.path) as f:
                return read_pair(pair, rig, reader=f)
        return tuple(
            Profile(pair.angle, k, bundle.load_points(reader, v.key))
            for k, v in zip(LASERS, (a, b))
        )
    if a.background is None:
        return (
            Profile(pair.angle, LASERS[0], _read_xyz(a.path, a.file_hash)),
            Profile(pair.angle, LASERS[1], _read_xyz(b.path, b.file_hash)),
        )
    if rig is None:
        raise ValueError("原始图像需要相机和双光平面标定")
    return reconstruct(
        pair.angle,
        load_image(a.path, expected_sha256=a.file_hash),
        load_image(b.path, expected_sha256=b.file_hash),
        load_image(a.background, expected_sha256=a.background_hash),
        rig,
        right_dark=(
            None
            if b.background == a.background
            else load_image(b.background, expected_sha256=b.background_hash)
        ),
    )


def iter_profiles(
    scan: Scan, rig: Rig | None = None, *, workers=2, progress: Callable | None = None, check=None
):
    """Bounded read-ahead. Always yield A then B for the same angle, even on a slow disk."""
    if not 1 <= workers <= 4:
        raise ValueError("workers must be in 1..4")
    if scan.meta.get("format") == "npz":
        # Keep the central directory open exactly once. Every member is read
        # in acquisition order, with its own checksum and bounded byte length.
        with bundle.checked_reader(scan, check) as reader:
            for i, pair in enumerate(scan.pairs, 1):
                if check:
                    check()
                yield from read_pair(pair, rig, reader=reader)
                if progress:
                    progress(i, len(scan.pairs))
        return
    it = iter(scan.pairs)
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="profile") as pool:
        pending = deque()
        try:
            for i in range(len(scan.pairs)):
                if check:
                    check()
                while len(pending) < workers:
                    pair = next(it, None)
                    if pair is None:
                        break
                    pending.append(pool.submit(read_pair, pair, rig))
                yield from pending.popleft().result()
                if progress:
                    progress(i + 1, len(scan.pairs))
        finally:
            for f in pending:
                f.cancel()
