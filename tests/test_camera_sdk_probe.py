"""Hikrobot MVS SDK probe tests (strictly separates SDK availability from real camera hardware)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.camera.mvs_sdk import enumerate_cameras, get_sdk_version, resolve_mv_import_dir


def test_mvs_sdk_import_and_version() -> None:
    mv_dir = resolve_mv_import_dir()
    assert (mv_dir / "MvCameraControl_class.py").exists()
    raw_ver, ver_str = get_sdk_version(mv_dir)
    assert raw_ver > 0
    assert ver_str.count(".") == 3


def test_mvs_device_enumeration_runs_cleanly() -> None:
    """Verify MVS enumeration executes without SDK errors (0 devices is valid when unplugged)."""
    devices = enumerate_cameras()
    assert isinstance(devices, list)


def test_real_camera_single_frame_capture() -> None:
    """Real hardware test: skips explicitly when no physical camera is connected (never faked)."""
    devices = enumerate_cameras()
    if not devices:
        pytest.skip("No physical Hikrobot camera connected; real hardware capture not executed.")

    from opto3d.camera.hik_camera import HikCamera
    from opto3d.utils.config_loader import load_yaml_config

    cam_cfg = load_yaml_config("config/camera_default.yaml")["camera"]
    with HikCamera() as cam:
        cam.open(device_index=0)
        cam.configure_from_dict(cam_cfg)
        width, height = cam.get_resolution()
        assert (width, height) == (cam_cfg["width"], cam_cfg["height"])
        cam.start_grabbing()
        frame = cam.grab_frame(timeout_ms=1000)
        assert frame is not None
        assert frame.image_bgr.shape == (cam_cfg["height"], cam_cfg["width"], 3)
