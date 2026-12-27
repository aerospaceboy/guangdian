"""Zhang camera intrinsic calibration, lens FOV estimation, undistortion, and board PnP."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import yaml

from opto3d.utils.config_loader import resolve_project_path
from opto3d.utils.atomic import write_text


@dataclass
class CameraCalibration:
    """Calibrated pinhole + Brown-Conrady distortion camera model."""

    image_width: int
    image_height: int
    camera_matrix: np.ndarray  # float64 (3, 3)
    dist_coeffs: np.ndarray  # float64 (1, 5) or (1, 8)
    rms_reproj_error_px: float
    pixel_pitch_um: float = 3.45
    calibrated_at: str = ""
    source_image_count: int = 0

    @property
    def fx(self) -> float:
        return float(self.camera_matrix[0, 0])

    @property
    def fy(self) -> float:
        return float(self.camera_matrix[1, 1])

    @property
    def cx(self) -> float:
        return float(self.camera_matrix[0, 2])

    @property
    def cy(self) -> float:
        return float(self.camera_matrix[1, 2])

    @property
    def estimated_focal_mm(self) -> float:
        """Estimate physical lens focal length in mm from sensor pixel pitch (IMX273 = 3.45 um)."""
        f_px = 0.5 * (self.fx + self.fy)
        return f_px * (self.pixel_pitch_um * 1e-3)

    @property
    def fov_hv_deg(self) -> tuple[float, float]:
        """Return horizontal and vertical field of view in degrees."""
        hfov = math.degrees(2.0 * math.atan(self.image_width / (2.0 * self.fx)))
        vfov = math.degrees(2.0 * math.atan(self.image_height / (2.0 * self.fy)))
        return hfov, vfov

    def recommended_working_distance_mm(self, target_span_mm: float = 200.0, fill_ratio: float = 0.78) -> float:
        """Compute minimum optical working distance to fit target_span_mm inside vertical FOV."""
        _, vfov_deg = self.fov_hv_deg
        half_span = (target_span_mm / fill_ratio) / 2.0
        return half_span / math.tan(math.radians(vfov_deg / 2.0))


@dataclass
class CameraCalibrationReport:
    """Detailed per-view calibration diagnostics."""

    calibration: CameraCalibration
    per_view_errors_px: dict[str, float]
    flagged_outliers: list[str]


def calibrate_camera_from_detections(
    image_names: list[str],
    object_points_list: list[np.ndarray],
    image_points_list: list[np.ndarray],
    image_size: tuple[int, int],
    pixel_pitch_um: float = 3.45,
    use_rational_model: bool = False,
    outlier_threshold_px: float = 0.25,
) -> CameraCalibrationReport:
    """Run Zhang's camera calibration from pre-detected planar target correspondences."""
    if len(object_points_list) != len(image_points_list) or len(object_points_list) != len(image_names):
        raise ValueError("Mismatched counts among image_names, object_points_list, and image_points_list.")
    if len(object_points_list) < 3:
        raise ValueError(f"At least 3 valid target views are required, got {len(object_points_list)}.")

    w, h = int(image_size[0]), int(image_size[1])
    flags = cv2.CALIB_RATIONAL_MODEL if use_rational_model else 0

    obj_f32 = [np.asarray(p, dtype=np.float32).reshape(-1, 3) for p in object_points_list]
    img_f32 = [np.asarray(p, dtype=np.float32).reshape(-1, 1, 2) for p in image_points_list]

    rms, K, dist, rvecs, tvecs = cv2.calibrateCamera(obj_f32, img_f32, (w, h), None, None, flags=flags)

    per_view: dict[str, float] = {}
    flagged: list[str] = []
    for name, obj_p, img_p, rvec, tvec in zip(image_names, obj_f32, img_f32, rvecs, tvecs):
        proj, _ = cv2.projectPoints(obj_p, rvec, tvec, K, dist)
        diff = proj.reshape(-1, 2) - img_p.reshape(-1, 2)
        err = float(np.sqrt(np.mean(np.sum(diff ** 2, axis=1))))
        per_view[name] = err
        if err > outlier_threshold_px:
            flagged.append(name)

    calib = CameraCalibration(
        image_width=w,
        image_height=h,
        camera_matrix=np.asarray(K, dtype=np.float64),
        dist_coeffs=np.asarray(dist, dtype=np.float64).reshape(1, -1),
        rms_reproj_error_px=float(rms),
        pixel_pitch_um=float(pixel_pitch_um),
        calibrated_at=datetime.now().isoformat(timespec="seconds"),
        source_image_count=len(image_names),
    )
    return CameraCalibrationReport(calibration=calib, per_view_errors_px=per_view, flagged_outliers=flagged)


def undistort_points_normalized(points_xy: np.ndarray, calib: CameraCalibration) -> np.ndarray:
    """Undistort 2D pixel points (N, 2) to normalized camera rays (N, 3) = [x_n, y_n, 1]."""
    pts = np.asarray(points_xy, dtype=np.float64).reshape(-1, 2)
    if len(pts) == 0:
        return np.empty((0, 3), dtype=np.float64)

    undist = cv2.undistortPoints(pts.reshape(-1, 1, 2), calib.camera_matrix, calib.dist_coeffs)
    xy_norm = undist.reshape(-1, 2)
    return np.hstack([xy_norm, np.ones((len(xy_norm), 1), dtype=np.float64)])


def solve_board_pose(
    corners_px: np.ndarray,
    object_points_mm: np.ndarray,
    calib: CameraCalibration,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, float]:
    """Solve planar target pose (R, t_mm) and plane equation (n_cam, d_cam) + PnP RMSE (px).

    Returns:
        R_cam_board : (3, 3) rotation matrix from board frame to camera frame
        t_cam_mm    : (3,) translation vector in mm
        plane_normal: (3,) unit normal of board plane in camera frame (pointing toward camera, n_z < 0 or consistent)
        plane_d_mm  : scalar d in n^T * P + d = 0 (mm)
        reproj_rmse : PnP reprojection RMSE in pixels
    """
    obj = np.asarray(object_points_mm, dtype=np.float64).reshape(-1, 3)
    img = np.asarray(corners_px, dtype=np.float64).reshape(-1, 1, 2)

    ok, rvec, tvec = cv2.solvePnP(obj, img, calib.camera_matrix, calib.dist_coeffs, flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        raise RuntimeError("cv2.solvePnP failed to estimate calibration board pose.")

    if hasattr(cv2, "solvePnPRefineLM"):
        rvec, tvec = cv2.solvePnPRefineLM(obj, img, calib.camera_matrix, calib.dist_coeffs, rvec, tvec)

    proj, _ = cv2.projectPoints(obj, rvec, tvec, calib.camera_matrix, calib.dist_coeffs)
    diff = proj.reshape(-1, 2) - img.reshape(-1, 2)
    rmse = float(np.sqrt(np.mean(np.sum(diff ** 2, axis=1))))

    R, _ = cv2.Rodrigues(rvec)
    t_mm = tvec.reshape(3).astype(np.float64)

    # Board plane is Z_board = 0 -> normal in camera frame is 3rd column of R, passing through t_mm
    normal = R[:, 2].astype(np.float64)
    normal /= float(np.linalg.norm(normal))
    d_mm = -float(np.dot(normal, t_mm))
    # Ensure consistent orientation (d_mm < 0 so normal points away from camera origin, i.e., n^T P = -d > 0)
    if d_mm > 0:
        normal = -normal
        d_mm = -d_mm

    return R, t_mm, normal, d_mm, rmse


def save_camera_calibration(calib: CameraCalibration, output_path: str | Path) -> Path:
    """Persist CameraCalibration to YAML."""
    path = resolve_project_path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    hfov, vfov = calib.fov_hv_deg
    payload: dict[str, Any] = {
        "calibrated_at": calib.calibrated_at or datetime.now().isoformat(timespec="seconds"),
        "source_image_count": int(calib.source_image_count),
        "image_width": int(calib.image_width),
        "image_height": int(calib.image_height),
        "pixel_pitch_um": float(calib.pixel_pitch_um),
        "rms_reproj_error_px": round(float(calib.rms_reproj_error_px), 6),
        "estimated_focal_mm": round(float(calib.estimated_focal_mm), 4),
        "fov_deg": {"horizontal": round(hfov, 3), "vertical": round(vfov, 3)},
        "recommended_wd_for_200mm_target_mm": round(calib.recommended_working_distance_mm(200.0), 1),
        "camera_matrix": [[float(v) for v in row] for row in calib.camera_matrix],
        "dist_coeffs": [float(v) for v in calib.dist_coeffs.reshape(-1)],
    }
    return write_text(path, yaml.safe_dump(payload, sort_keys=False, allow_unicode=True))


def load_camera_calibration(yaml_path: str | Path) -> CameraCalibration:
    """Load CameraCalibration from YAML."""
    path = resolve_project_path(yaml_path)
    if not path.exists():
        raise FileNotFoundError(f"Camera calibration file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return CameraCalibration(
        image_width=int(data["image_width"]),
        image_height=int(data["image_height"]),
        camera_matrix=np.asarray(data["camera_matrix"], dtype=np.float64).reshape(3, 3),
        dist_coeffs=np.asarray(data["dist_coeffs"], dtype=np.float64).reshape(1, -1),
        rms_reproj_error_px=float(data.get("rms_reproj_error_px", 0.0)),
        pixel_pitch_um=float(data.get("pixel_pitch_um", 3.45)),
        calibrated_at=str(data.get("calibrated_at", "")),
        source_image_count=int(data.get("source_image_count", 0)),
    )
