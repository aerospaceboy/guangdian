"""Analytical camera-ray vs laser-plane 3D triangulation (Stage 2)."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from opto3d.calibration.camera_calib import CameraCalibration, undistort_points_normalized
from opto3d.calibration.laser_plane_calib import LaserPlaneCalibration


@dataclass
class Profile3DResult:
    """Reconstructed 3D laser profile points in the camera coordinate frame (mm)."""

    points_3d_mm: np.ndarray  # float64 (M, 3)
    source_pixels_xy: np.ndarray  # float64 (M, 2)
    triangulation_angles_deg: np.ndarray  # float64 (M,), ray-to-plane incidence angle
    rejected_count: int


def triangulate_laser_points(
    pixels_xy: np.ndarray,
    cam_calib: CameraCalibration,
    laser_calib: LaserPlaneCalibration,
    z_min_mm: float = 50.0,
    z_max_mm: float = 1200.0,
    min_ray_plane_angle_deg: float = 10.0,
) -> Profile3DResult:
    """Intersect undistorted camera rays with calibrated laser plane: lambda = -d / (n^T q)."""
    pts_2d = np.asarray(pixels_xy, dtype=np.float64).reshape(-1, 2)
    if len(pts_2d) == 0:
        return Profile3DResult(
            points_3d_mm=np.empty((0, 3), dtype=np.float64),
            source_pixels_xy=np.empty((0, 2), dtype=np.float64),
            triangulation_angles_deg=np.empty((0,), dtype=np.float64),
            rejected_count=0,
        )

    rays = undistort_points_normalized(pts_2d, cam_calib)
    ray_norms = np.linalg.norm(rays, axis=1)
    unit_rays = rays / ray_norms[:, None]

    # Angle between camera ray and laser plane = arcsin(|unit_ray . plane_normal|)
    sin_angle = np.clip(np.abs(unit_rays @ laser_calib.normal), 0.0, 1.0)
    angles_deg = np.degrees(np.arcsin(sin_angle))

    denom = rays @ laser_calib.normal
    valid_denom = (np.abs(denom) > 1e-8) & (angles_deg >= float(min_ray_plane_angle_deg))

    lam = np.zeros((len(pts_2d),), dtype=np.float64)
    lam[valid_denom] = (-laser_calib.d_mm) / denom[valid_denom]

    pts_3d = rays * lam[:, None]
    valid_depth = valid_denom & (pts_3d[:, 2] >= float(z_min_mm)) & (pts_3d[:, 2] <= float(z_max_mm))

    kept_3d = pts_3d[valid_depth]
    kept_2d = pts_2d[valid_depth]
    kept_angles = angles_deg[valid_depth]
    rejected = int(len(pts_2d) - len(kept_3d))

    return Profile3DResult(
        points_3d_mm=kept_3d,
        source_pixels_xy=kept_2d,
        triangulation_angles_deg=kept_angles,
        rejected_count=rejected,
    )


def save_points_3d_ply(points_3d_mm: np.ndarray, ply_path: str | Path) -> Path:
    """Save 3D points (mm) as a standard ASCII PLY cloud (viewable in CloudCompare / MeshLab / Open3D)."""
    pts = np.asarray(points_3d_mm, dtype=np.float64).reshape(-1, 3)
    path = Path(ply_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "ply\n"
        "format ascii 1.0\n"
        f"element vertex {len(pts)}\n"
        "property float x\n"
        "property float y\n"
        "property float z\n"
        "end_header\n"
    )
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(header)
        for x, y, z in pts:
            fh.write(f"{x:.4f} {y:.4f} {z:.4f}\n")
    return path


def save_points_3d_csv(
    points_3d_mm: np.ndarray,
    csv_path: str | Path,
    source_pixels_xy: np.ndarray | None = None,
) -> Path:
    """Save 3D reconstructed profile points to CSV."""
    pts = np.asarray(points_3d_mm, dtype=np.float64).reshape(-1, 3)
    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        if source_pixels_xy is not None and len(source_pixels_xy) == len(pts):
            writer.writerow(["x_mm", "y_mm", "z_mm", "u_px", "v_px"])
            for (x, y, z), (u, v) in zip(pts, source_pixels_xy):
                writer.writerow([f"{x:.4f}", f"{y:.4f}", f"{z:.4f}", f"{u:.4f}", f"{v:.4f}"])
        else:
            writer.writerow(["x_mm", "y_mm", "z_mm"])
            for x, y, z in pts:
                writer.writerow([f"{x:.4f}", f"{y:.4f}", f"{z:.4f}"])
    return path
