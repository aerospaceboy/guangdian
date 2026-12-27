"""Lossless PNG/BMP image I/O with full Unicode (Chinese) path support on Windows."""

from __future__ import annotations

import json
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

SUPPORTED_LOSSLESS_FORMATS = {"png", "bmp"}


def save_lossless_image(
    image: np.ndarray,
    output_path: str | Path,
    metadata: dict[str, Any] | None = None,
    *,
    digest=None,
) -> Path:
    """Save an image losslessly as PNG or BMP, safely supporting Unicode file paths.

    OpenCV's ``cv2.imwrite`` fails on non-ASCII Windows paths, so this function
    encodes in memory via ``cv2.imencode`` and writes bytes through ``pathlib.Path``.
    """
    if image is None or image.size == 0:
        raise ValueError("Cannot save an empty image.")

    path = Path(output_path)
    ext = path.suffix.lower().lstrip(".")
    if ext not in SUPPORTED_LOSSLESS_FORMATS:
        raise ValueError(
            f"Unsupported format '.{ext}'. Only lossless formats {sorted(SUPPORTED_LOSSLESS_FORMATS)} are allowed."
        )

    path.parent.mkdir(parents=True, exist_ok=True)

    encode_params: list[int] = []
    if ext == "png":
        # PNG compression level 1: fast and strictly lossless
        encode_params = [int(cv2.IMWRITE_PNG_COMPRESSION), 1]

    ok, buffer = cv2.imencode(f".{ext}", image, encode_params)
    if not ok:
        raise RuntimeError(f"Failed to encode image as .{ext}")

    if path.write_bytes(memoryview(buffer)) != buffer.nbytes:
        raise OSError(f"Incomplete image write: {path}")
    if digest is not None:
        digest.update(memoryview(buffer))

    if metadata is not None:
        meta_path = path.with_suffix(".json")
        payload = {
            "image_file": path.name,
            "saved_at": datetime.now().isoformat(timespec="milliseconds"),
            "shape": list(image.shape),
            "dtype": str(image.dtype),
            **metadata,
        }
        meta_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return path


def load_image(
    image_path: str | Path, flags: int = cv2.IMREAD_UNCHANGED, *, expected_sha256=None
) -> np.ndarray:
    """Load an image from a Unicode-safe path."""
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image file not found: {path}")
    raw = np.fromfile(str(path), dtype=np.uint8)
    if expected_sha256 is not None and hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError(f"图像校验不通过，文件可能被替换或损坏 · {path.name}")
    image = cv2.imdecode(raw, flags)
    if image is None:
        raise ValueError(f"Failed to decode image file: {path}")
    return image
