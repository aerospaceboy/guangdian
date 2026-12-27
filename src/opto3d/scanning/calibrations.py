"""Load a consistent set of measured calibrations and keep scan-local copies."""

from __future__ import annotations

import json
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple
import shutil
import uuid
import numpy as np
import yaml

from opto3d.calibration.camera_calib import CameraCalibration, load_camera_calibration
from opto3d.calibration.axis_calib import AxisCalibration
from opto3d.calibration.laser_plane_calib import (
    LaserPlaneCalibration,
    load_laser_plane_calibration,
    validate_laser_plane,
    save_laser_plane_calibration,
)
from opto3d.laser import LaserExtractionConfig
from opto3d.utils.config_loader import load_yaml_config, project_root
from opto3d.utils.atomic import write_json

LASERS = ("laser_a", "laser_b")
PROFILE_FILES = (
    "calib_camera.yaml",
    "calib_laser_a.yaml",
    "calib_laser_b.yaml",
    "laser_stage1.yaml",
    "calib_stage2.yaml",
)


def optical_fingerprint(folder):
    """Hash the image-to-XYZ calibration independently of the replaceable spindle fit."""
    digest = hashlib.sha256()
    for name in PROFILE_FILES:
        digest.update(name.encode("ascii") + b"\0")
        digest.update((Path(folder) / name).read_bytes())
    return digest.hexdigest()


def check_origin(record, virtual):
    """An exported virtual capture cannot be activated as a physical calibration."""
    identity = record.get("serial", "")
    if not isinstance(identity, str) or not identity:
        raise ValueError("缺少标定相机序列号")
    simulation = identity in ("SIMULATOR", "SIM-E2", "SIMULATED-OPTICS")
    if record.get("synthetic", simulation) is not bool(virtual) or simulation != bool(virtual):
        raise ValueError("模拟和实机标定不能混用")
    return identity


def validate_camera(camera: CameraCalibration, target_rms=0.2):
    K = camera.camera_matrix
    if (
        not np.isfinite(K).all()
        or not np.isfinite(camera.dist_coeffs).all()
        or camera.dist_coeffs.size not in (4, 5, 8, 12, 14)
        or camera.fx <= 0
        or camera.fy <= 0
        or not np.allclose(K[2], [0, 0, 1])
        or not 0 < camera.cx < camera.image_width
        or not 0 < camera.cy < camera.image_height
        or not 0 < camera.rms_reproj_error_px <= target_rms
    ):
        raise ValueError("相机内参无效或重投影误差超限，请检查标定文件")


def check_axis(axis: AxisCalibration):
    """Bench acceptance limits in mm, with axial direction facing the camera."""
    tilt = np.degrees(np.arccos(np.clip(axis.n @ axis.plane_normal, -1, 1)))
    if max(tilt, axis.tilt_deg) > 3:
        raise ValueError(f"转轴与台面法向偏差过大 ({tilt:.3f}°)")
    if (
        axis.axial_rmse_mm > 0.25
        or axis.radial_rmse_mm > 0.25
        or axis.fit_rmse_mm > 0.25
        or axis.platform_rmse_mm > 0.20
    ):
        raise ValueError("转轴或台面拟合误差超限，请复查标志点、角度和空盘点")
    if axis.z0 >= 0 or axis.c[2] <= 0:
        raise ValueError("盘面高度正向应朝相机，请按实际转向重新拟合转轴")


def read_axis(path):
    path = Path(path)
    raw = load_yaml_config(path)
    required = {
        "n",
        "c",
        "plane_normal",
        "z0",
        "axial_rmse_mm",
        "radial_rmse_mm",
        "fit_rmse_mm",
        "platform_rmse_mm",
    }
    if required - raw.keys():
        raise ValueError("转轴文件缺少测量残差或几何数据")
    axis = AxisCalibration(**raw)
    check_axis(axis)
    return axis


@dataclass(frozen=True)
class Rig:
    camera: CameraCalibration
    planes: dict[str, LaserPlaneCalibration]
    extraction: LaserExtractionConfig
    triangulation: dict[str, float]
    axis: AxisCalibration | None

    @classmethod
    def load(cls, directory, *, need_axis=True, axis_path=None):
        path = Path(directory).resolve()
        cfg = load_yaml_config(path / "calib_stage2.yaml")
        camera = load_camera_calibration(path / "calib_camera.yaml")
        validate_camera(camera, float(cfg["camera_calibration"]["target_rms_error_px"]))
        planes = {}
        limits = cfg["laser_plane_calibration"]
        for channel in LASERS:
            plane = load_laser_plane_calibration(path / f"calib_{channel}.yaml")
            if plane.laser_id != channel:
                raise ValueError(f"光平面编号不匹配，期望 {channel}，读到 {plane.laser_id}")
            validate_laser_plane(
                plane,
                max(5, int(limits["min_poses"])),
                max(0.90, float(limits["min_inlier_ratio"])),
                min(0.10, float(limits["target_plane_rmse_mm"])),
            )
            planes[channel] = plane
        if abs(planes["laser_a"].normal @ planes["laser_b"].normal) > np.cos(np.deg2rad(5)):
            raise ValueError("左右光平面几乎平行，请检查通道、接线和标定数据")
        tri = {
            k: float(cfg["triangulation"][k])
            for k in ("z_min_mm", "z_max_mm", "min_ray_plane_angle_deg")
        }
        if not (
            0 < tri["z_min_mm"] < tri["z_max_mm"] < np.inf
            and 0 < tri["min_ray_plane_angle_deg"] < 90
        ):
            raise ValueError("三角化深度范围或夹角设置无效")
        return cls(
            camera,
            planes,
            LaserExtractionConfig.from_dict(load_yaml_config(path / "laser_stage1.yaml")),
            tri,
            read_axis(axis_path or path / "calib_axis.yaml") if need_axis else None,
        )


class Readiness(NamedTuple):
    ready: bool
    message: str
    planes: bool = False


class CalibrationStore:
    """Publish a complete pair or a fitted axis by atomically changing one pointer.

    Old versions remain intact. A new plane pair intentionally invalidates the old
    axis: the empty-table and tracking measurements depend on both planes.
    """

    def __init__(self, folder, original=None):
        self.folder = Path(folder).resolve()
        self.original = Path(original or (project_root() / "config")).resolve()

    @property
    def current(self):
        p = self.folder / "active.json"
        if not p.exists():
            return self.original
        key = json.loads(p.read_text("utf8"))["set"]
        if not isinstance(key, str) or len(key) != 32 or not key.isalnum():
            raise ValueError("标定版本索引无效")
        return self.folder / key

    def status(self):
        planes = False
        try:
            path = self.current
            camera = load_camera_calibration(path / "calib_camera.yaml")
            validate_camera(camera)
            if (camera.image_width, camera.image_height) != (1440, 1080):
                raise ValueError("相机标定应为 1440 × 1080")
            for name, tip in [("laser_a", "左光平面"), ("laser_b", "右光平面")]:
                if not (path / f"calib_{name}.yaml").is_file():
                    return Readiness(
                        False,
                        (
                            "缺少左右光平面"
                            if not any((path / f"calib_{k}.yaml").is_file() for k in LASERS)
                            else "缺少" + tip
                        ),
                    )
            Rig.load(path, need_axis=False)
            planes = True
            if not (path / "calib_axis.yaml").is_file():
                return Readiness(False, "待标定转轴和盘面", True)
            read_axis(path / "calib_axis.yaml")
        except (KeyError, TypeError, ValueError, OSError, yaml.YAMLError) as exc:
            return Readiness(False, f"标定不可用 · {exc}", planes)
        return Readiness(True, "相机、双光平面与转轴已加载", True)

    def _publish(self, *, planes=None, axis=None, serial=None):
        src = self.current
        dst = self.folder / uuid.uuid4().hex
        dst.mkdir(parents=True)
        if serial:
            write_json(dst / "source.json", {"serial": serial})
        elif (src / "source.json").exists():
            shutil.copyfile(src / "source.json", dst / "source.json")
        for name in PROFILE_FILES:
            if name.startswith("calib_laser_") and planes is not None:
                continue
            shutil.copyfile(src / name, dst / name)
        if planes is not None:
            for name in LASERS:
                save_laser_plane_calibration(planes[name], dst / f"calib_{name}.yaml")
        if axis is not None:
            check_axis(axis)
            axis.save(dst / "calib_axis.yaml")
        Rig.load(dst, need_axis=axis is not None)
        write_json(self.folder / "active.json", {"set": dst.name})
        return dst

    def publish_planes(self, planes, serial=None):
        return self._publish(planes=planes, serial=serial)

    def publish_axis(self, axis):
        return self._publish(axis=axis)

    def check_serial(self, serial):
        p = self.current / "source.json"
        if p.is_file() and json.loads(p.read_text("utf8"))["serial"] != serial:
            raise ValueError("当前相机序列号与标定记录不一致，请复核相机和标定")

    def snapshot(self, dest, *, need_axis=True):
        path = self.current
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=False)
        for name in PROFILE_FILES + (("calib_axis.yaml",) if need_axis else ()):
            shutil.copyfile(path / name, dest / name)
        if (path / "source.json").is_file():
            shutil.copyfile(path / "source.json", dest / "source.json")
        return Rig.load(dest, need_axis=need_axis)
