"""Lossless single-file metric profiles for the time-limited acquisition path.

Each scan has a regular profiles.npz with independent little-endian (n,3)
arrays. A reader can use numpy.load(..., allow_pickle=False)[npz_key].
No object arrays, custom byte order or per-frame files are needed.
"""

from __future__ import annotations

import hashlib
from io import BytesIO
from functools import lru_cache
from pathlib import Path
import zipfile

import numpy as np

ARCHIVE = "profiles.npz"
INCOMPLETE = "incomplete.npz"
MAX_POINTS = 16384  # much more than a full 1440 x 1080 single stripe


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


def check_bundle(path, manifest, meta, n):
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
    if sha256_file(path) != meta.get("profiles_sha256") or sha256_file(manifest) != meta.get(
        "manifest_sha256"
    ):
        raise ValueError("整圈截面或采集清单与原记录不一致，请恢复原文件")
    try:
        with zipfile.ZipFile(path) as f:
            names = [key + ".npy" for i in range(n) for key in keys(i)]
            if f.namelist() != names or any(
                not 0 < item.file_size <= MAX_POINTS * 24 + 512
                or item.compress_type != zipfile.ZIP_STORED
                for item in f.infolist()
            ):
                raise ValueError("整圈截面的成员数量、格式或顺序有误")
    except zipfile.BadZipFile as exc:
        raise ValueError("整圈截面包损坏") from exc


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
