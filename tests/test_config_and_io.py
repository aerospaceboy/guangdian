"""Unit tests for YAML configuration loading and Unicode-safe lossless image I/O."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.utils.config_loader import load_yaml_config
from opto3d.utils.image_io import load_image, save_lossless_image


def test_load_stage1_configs() -> None:
    cam_cfg = load_yaml_config("config/camera_default.yaml")
    laser_cfg = load_yaml_config("config/laser_stage1.yaml")
    assert cam_cfg["camera"]["width"] == 1440
    assert cam_cfg["camera"]["height"] == 1080
    assert laser_cfg["extraction"]["method"] in {"steger", "centroid"}


@pytest.mark.parametrize("ext", ["png", "bmp"])
def test_lossless_roundtrip_unicode_path(tmp_path: Path, ext: str) -> None:
    rng = np.random.default_rng(42)
    img = rng.integers(0, 256, size=(120, 160, 3), dtype=np.uint8)
    unicode_dir = tmp_path / "光电测试目录"
    out_path = unicode_dir / f"测试图.{ext}"

    saved = save_lossless_image(img, out_path, metadata={"exposure_time_us": 5000.0})
    assert saved.exists()

    loaded = load_image(saved)
    assert loaded.shape == img.shape
    assert loaded.dtype == img.dtype
    assert np.array_equal(loaded, img), f"Lossless roundtrip failed for .{ext}"

    meta_path = saved.with_suffix(".json")
    assert meta_path.exists()
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["exposure_time_us"] == 5000.0


def test_reject_lossy_jpg_format(tmp_path: Path) -> None:
    img = np.zeros((32, 32, 3), dtype=np.uint8)
    with pytest.raises(ValueError, match="lossless"):
        save_lossless_image(img, tmp_path / "bad.jpg")
