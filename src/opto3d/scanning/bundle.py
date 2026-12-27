"""Lossless single-file metric profiles for the time-limited acquisition path.

Each scan has a regular profiles.npz with independent little-endian (n,3)
arrays. A reader can use numpy.load(..., allow_pickle=False)[npz_key].
No object arrays, custom byte order or per-frame files are needed.
"""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
from io import BytesIO
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryFile
import zipfile

import numpy as np

ARCHIVE = "profiles.npz"
INCOMPLETE = "incomplete.npz"
MAX_POINTS = 16384  # much more than a full 1440 x 1080 single stripe
CACHE_BYTES = 96 * 1024**2


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def keys(index):
    return (f"p{index:04d}_a", f"p{index:04d}_b")


def _check(xyz):
    if (
        xyz.ndim != 2
        or xyz.shape[1] != 3
        or not 0 < len(xyz) <= MAX_POINTS
        or not np.isfinite(xyz).all()
    ):
        raise ValueError("整圈截面缺失、过密或坐标异常")
    return xyz


def add_pair(writer, index, pair):
    if len(pair) != 2:
        raise ValueError("需要成对的左右激光截面")
    names = keys(index)
    for name, profile in zip(names, pair):
        points = _check(np.ascontiguousarray(profile.points_mm, dtype="<f8"))
        stream = BytesIO()
        np.save(stream, points, allow_pickle=False)
        writer.writestr(name + ".npy", stream.getvalue(), compress_type=zipfile.ZIP_STORED)
    writer.fp.flush()
    return names


def _check_members(reader, n):
    names = [key + ".npy" for i in range(n) for key in keys(i)]
    if reader.namelist() != names or any(
        not 0 < item.file_size <= MAX_POINTS * 24 + 512
        or item.compress_type != zipfile.ZIP_STORED
        or item.compress_size != item.file_size
        or item.flag_bits & 1
        for item in reader.infolist()
    ):
        raise ValueError("整圈截面的成员数量、格式或顺序有误")


def check_bundle(path, manifest, meta, n):
    """Keep the verified bytes for normal scans, never an open OS file.

    The CSV digest covers the very bytes parsed by Scan.read. The compressed
    archive size is bounded before allocating anything proportional to it.
    """
    if (
        not meta.get("run_id")
        or meta.get("status") != "complete"
        or meta.get("format") != "npz"
        or meta.get("mode") != "measure"
        or meta.get("positions") != n
        or meta.get("completed") != n
        or n not in (360, 720, 1440)
        or meta.get("step_deg") != 360 / n
    ):
        raise ValueError("整圈截面缺少匹配的完整采集记录")
    if not path.is_file() or not 0 < path.stat().st_size <= 2 * n * (MAX_POINTS * 24 + 2048):
        raise ValueError("整圈截面包缺失或大小异常")
    size = path.stat().st_size
    raw = None
    if size <= CACHE_BYTES:
        with path.open("rb") as f:
            raw = f.read(size + 1)
        if len(raw) != size:
            raise ValueError("整圈截面包在读取时发生了变化")
    digest = hashlib.sha256(raw).hexdigest() if raw is not None else sha256_file(path)
    if digest != meta.get("profiles_sha256") or hashlib.sha256(manifest).hexdigest() != meta.get(
        "manifest_sha256"
    ):
        raise ValueError("整圈截面或采集清单与原记录不一致，请恢复原文件")
    try:
        if raw is not None:
            reader = zipfile.ZipFile(BytesIO(raw))
            _check_members(reader, n)
            return reader
        with zipfile.ZipFile(path) as f:
            _check_members(f, n)
    except zipfile.BadZipFile as exc:
        raise ValueError("整圈截面包损坏") from exc


@contextmanager
def checked_reader(scan, check=None):
    """Do not reopen an unchecked path between verification and processing."""
    if scan.snapshot is not None:
        yield scan.snapshot
        return
    # Large imports use bounded memory. Revalidate a private, temporary copy
    # before yielding its first point, including if the path was replaced.
    digest = hashlib.sha256()
    ceiling = 2 * len(scan.pairs) * (MAX_POINTS * 24 + 2048)
    with TemporaryFile() as tmp:
        with (scan.path.parent / ARCHIVE).open("rb") as src:
            for block in iter(lambda: src.read(1 << 20), b""):
                if check:
                    check()
                if tmp.tell() + len(block) > ceiling:
                    raise ValueError("整圈截面包过大")
                digest.update(block)
                tmp.write(block)
        if digest.hexdigest() != scan.meta.get("profiles_sha256"):
            raise ValueError("整圈截面包已改变，请重新选择清单")
        with zipfile.ZipFile(tmp) as reader:
            _check_members(reader, len(scan.pairs))
            yield reader


@lru_cache(maxsize=512)
def _verified_header(header):
    # Only repeated NPY metadata is shared. Never retain a point payload or
    # skip the per-member CRC, exact byte count or finite-coordinate checks.
    stream = BytesIO(header)
    fmt = np.lib.format
    if fmt.read_magic(stream) != (1, 0):
        raise ValueError("截面 NPY 版本不正确")
    shape, fortran, dtype = fmt.read_array_header_1_0(stream)
    if (
        dtype != np.dtype("<f8")
        or fortran
        or len(shape) != 2
        or shape[1] != 3
        or not 0 < shape[0] <= MAX_POINTS
        or stream.tell() != len(header)
    ):
        raise ValueError("截面坐标格式或点数不正确")
    return shape


def load_points(reader, key):
    """Verify the ZIP CRC, NPY version, shape and byte length before reading floats."""
    try:
        payload = reader.read(key + ".npy")
        offset = 10 + int.from_bytes(payload[8:10], "little")
        if offset > 10010 or offset > len(payload):
            raise ValueError("截面 NPY 头长度异常")
        shape = _verified_header(payload[:offset])
        if len(payload) - offset != shape[0] * 24:
            raise ValueError("截面坐标格式或点数不正确")
        return _check(np.frombuffer(payload, dtype="<f8", offset=offset).reshape(shape))
    except (OSError, KeyError, TypeError, EOFError, ValueError, zipfile.BadZipFile) as exc:
        raise ValueError(f"整圈截面 {key} 无效，请检查原始文件") from exc
