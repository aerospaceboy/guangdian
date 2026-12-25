"""Laser light-plane calibration via multi-pose board intersection + RANSAC/SVD orthogonal fitting."""

from __future__ import annotations

from dataclasses import dataclass
from tempfile import NamedTemporaryFile
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from opto3d.calibration.camera_calib import (
    CameraCalibration,
    solve_board_pose,
    undistort_points_normalized,
)
from opto3d.calibration.target_detector import (
    TargetSpec,
    detect_calibration_target,
    filter_points_inside_target,
)
from opto3d.laser.extractor import LaserExtractionConfig, extract_laser_centerline
from opto3d.utils.config_loader import resolve_project_path


@dataclass
class LaserPoseObservation:
    """3D laser points recovered on one calibration target pose."""

    pose_name: str
    pnp_reproj_error_px: float
    raw_laser_points_count: int
    in_board_points_3d_mm: np.ndarray  # float64 (M, 3)
    board_normal: np.ndarray
    board_d_mm: float


@dataclass
class LaserPlaneCalibration:
    """Calibrated 3D laser light plane in the camera coordinate frame: n^T * P + d = 0 (mm)."""

    laser_id: str
    normal: np.ndarray  # unit vector (3,), oriented consistently with d_mm < 0
    d_mm: float
    rmse_mm: float
    p95_mm: float
    max_inlier_mm: float
    inlier_count: int
    total_points: int
    pose_count: int
    per_pose_rmse_mm: dict[str, float]
    calibrated_at: str = ""

    @property
    def abcd(self) -> tuple[float, float, float, float]:
        return (
            float(self.normal[0]),
            float(self.normal[1]),
            float(self.normal[2]),
            float(self.d_mm),
        )


def _fit_plane_svd(points_3d: np.ndarray) -> tuple[np.ndarray, float]:
    """Orthogonal least-squares plane fit n^T P + d = 0 with ||n|| = 1."""
    centroid = np.mean(points_3d, axis=0)
    centered = points_3d - centroid
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    normal = vt[-1].astype(np.float64)
    normal /= float(np.linalg.norm(normal))
    d = -float(np.dot(normal, centroid))
    # Canonical orientation: ensure d < 0 (normal points away from camera origin toward plane)
    if d > 0.0:
        normal = -normal
        d = -d
    return normal, d


def fit_plane_ransac_svd(
    points_3d_mm: np.ndarray,
    inlier_threshold_mm: float = 0.25,
    iterations: int = 800,
    seed: int = 42,
) -> tuple[np.ndarray, float, np.ndarray]:
    """Robustly fit a 3D plane using RANSAC followed by SVD refinement on all inliers."""
    pts = np.asarray(points_3d_mm, dtype=np.float64).reshape(-1, 3)
    n_pts = len(pts)
    if n_pts < 6:
        raise ValueError(
            f"At least 6 non-collinear 3D points are required for plane fitting, got {n_pts}."
        )

    rng = np.random.default_rng(seed)
    best_inliers = np.ones((n_pts,), dtype=bool)
    best_count = 0

    for _ in range(int(iterations)):
        idx = rng.choice(n_pts, size=3, replace=False)
        p0, p1, p2 = pts[idx[0]], pts[idx[1]], pts[idx[2]]
        n = np.cross(p1 - p0, p2 - p0)
        norm = float(np.linalg.norm(n))
        if norm < 1e-6:
            continue
        n /= norm
        d = -float(np.dot(n, p0))
        dists = np.abs(pts @ n + d)
        inliers = dists <= float(inlier_threshold_mm)
        cnt = int(np.count_nonzero(inliers))
        if cnt > best_count:
            best_count = cnt
            best_inliers = inliers

    if best_count < 6:
        raise ValueError(
            "No non-collinear RANSAC consensus. Check pose and depth diversity."
        )

    normal, d = _fit_plane_svd(pts[best_inliers])
    # One final re-selection + refinement pass
    refined_inliers = np.abs(pts @ normal + d) <= float(inlier_threshold_mm)
    if int(np.count_nonzero(refined_inliers)) >= 6:
        normal, d = _fit_plane_svd(pts[refined_inliers])
        best_inliers = refined_inliers

    best_inliers = np.abs(pts @ normal + d) <= inlier_threshold_mm
    if np.count_nonzero(best_inliers) < 6:
        raise ValueError("Insufficient consensus after SVD refinement")
    _spatial_support(pts[best_inliers])
    return normal, d, best_inliers


def extract_board_laser_points_3d(
    pose_name: str,
    laser_off_bgr: np.ndarray,
    laser_on_bgr: np.ndarray,
    target_spec: TargetSpec,
    cam_calib: CameraCalibration,
    laser_cfg: LaserExtractionConfig,
    board_inner_margin_px: float = 8.0,
    max_pnp_reproj_error_px: float = 0.40,
) -> LaserPoseObservation:
    """Recover 3D laser stripe points lying strictly on the detected calibration board plane."""
    det = detect_calibration_target(laser_off_bgr, target_spec)
    if not det.found:
        raise ValueError(f"Calibration target not detected in pose '{pose_name}'.")

    _, _, n_b, d_b, pnp_err = solve_board_pose(
        det.corners_px, det.object_points_mm, cam_calib
    )
    if pnp_err > max_pnp_reproj_error_px:
        raise ValueError(
            f"Pose '{pose_name}' PnP reprojection error {pnp_err:.3f} px exceeds limit {max_pnp_reproj_error_px:.3f} px."
        )

    laser_res = extract_laser_centerline(laser_on_bgr, laser_off_bgr, laser_cfg)
    pts_2d = laser_res.points_xy
    inside = filter_points_inside_target(
        pts_2d, det.hull_px, inner_margin_px=board_inner_margin_px
    )
    pts_in = pts_2d[inside]

    if len(pts_in) == 0:
        pts_3d = np.empty((0, 3), dtype=np.float64)
    else:
        rays = undistort_points_normalized(pts_in, cam_calib)
        denom = rays @ n_b
        valid = np.abs(denom) > 1e-6
        rays = rays[valid]
        lam = (-d_b) / denom[valid]
        pos_depth = lam > 10.0
        pts_3d = rays[pos_depth] * lam[pos_depth, None]

    return LaserPoseObservation(
        pose_name=pose_name,
        pnp_reproj_error_px=pnp_err,
        raw_laser_points_count=len(pts_2d),
        in_board_points_3d_mm=pts_3d,
        board_normal=n_b,
        board_d_mm=d_b,
    )


def _spatial_support(points):
    # Normalize singular values by sqrt(N) so duplicating points cannot improve support.
    sigma = np.linalg.svd(points - points.mean(axis=0), compute_uv=False) / np.sqrt(
        len(points)
    )
    if sigma[1] < max(1.0, 0.01 * sigma[0]):
        raise ValueError(
            f"Near-collinear inliers: sigma2={sigma[1]:.3f} mm; vary target poses"
        )
    return float(sigma[1])


def _pose_diversity(observations, min_poses):
    independent = []
    for o in observations:
        n = np.asarray(o.board_normal, dtype=float).reshape(3)
        norm = np.linalg.norm(n)
        if (
            norm < 1e-9
            or not np.isfinite([*n, o.board_d_mm, o.pnp_reproj_error_px]).all()
        ):
            raise ValueError("Invalid calibration board plane")
        n = n / norm
        d = abs(o.board_d_mm / norm)
        # A board may flip its normal when detected in the opposite corner order.
        if all(
            abs(d - q) >= 1.0 or abs(n @ u) < np.cos(np.deg2rad(1.0))
            for u, q in independent
        ):
            independent.append((n, d))
    if len(independent) < min_poses:
        raise ValueError(
            f"Insufficient distinct board poses: {len(independent)} < {min_poses}"
        )
    normals, depths = zip(*independent)
    tilt = np.degrees(
        np.arccos(
            np.clip(np.min(np.abs(np.array(normals) @ np.array(normals).T)), 0, 1)
        )
    )
    if np.ptp(depths) < 10 and tilt < 5:
        raise ValueError(
            "Board coverage needs at least 10 mm depth range or 5 degrees tilt"
        )
    return len(independent)


def _accept(calib, min_poses, min_inlier_ratio, target_plane_rmse_mm):
    if (
        min_poses < 3
        or not 0.90 <= min_inlier_ratio <= 1
        or not 0 < target_plane_rmse_mm < np.inf
    ):
        raise ValueError("Invalid laser calibration thresholds")
    if calib.pose_count < min_poses:
        raise ValueError(f"Pose count {calib.pose_count} < {min_poses}")
    ratio = calib.inlier_count / max(calib.total_points, 1)
    if not min_inlier_ratio <= ratio <= 1:
        raise ValueError(f"Inlier ratio {ratio:.4f} below {min_inlier_ratio:.4f}")
    if not 0 <= calib.rmse_mm <= target_plane_rmse_mm:
        raise ValueError(
            f"Plane RMSE {calib.rmse_mm:.5f} exceeds {target_plane_rmse_mm} mm"
        )
    if (
        not np.isfinite(calib.abcd).all()
        or not np.isclose(np.linalg.norm(calib.normal), 1)
        or abs(calib.d_mm) < 1e-6
    ):
        raise ValueError("Invalid laser plane or plane through the camera center")


def calibrate_laser_plane_from_observations(
    laser_id: str,
    observations: list[LaserPoseObservation],
    inlier_threshold_mm: float = 0.25,
    ransac_iterations: int = 800,
    min_poses: int = 5,
    min_inlier_ratio: float = 0.90,
    target_plane_rmse_mm: float = 0.10,
) -> LaserPlaneCalibration:
    """Fit a single 3D laser light plane across multiple non-coplanar target poses."""
    valid_obs = [o for o in observations if len(o.in_board_points_3d_mm) >= 10]
    if len(valid_obs) < min_poses or len({o.pose_name for o in valid_obs}) < min_poses:
        raise ValueError(
            f"Need at least {min_poses} named poses with >=10 stripe points"
        )
    all_pts = np.vstack([o.in_board_points_3d_mm for o in valid_obs])
    if not np.isfinite(all_pts).all():
        raise ValueError("Non-finite laser coordinates")
    _spatial_support(all_pts)
    normal, d_mm, inliers = fit_plane_ransac_svd(
        all_pts,
        inlier_threshold_mm=inlier_threshold_mm,
        iterations=ransac_iterations,
    )

    parts = np.split(
        inliers, np.cumsum([len(o.in_board_points_3d_mm) for o in valid_obs])[:-1]
    )
    supported = [o for o, mask in zip(valid_obs, parts) if mask.sum() >= 10]
    distinct = _pose_diversity(supported, min_poses)
    inlier_dists = np.abs(all_pts[inliers] @ normal + d_mm)
    rmse_mm = float(np.sqrt(np.mean(inlier_dists**2)))
    p95_mm = float(np.percentile(inlier_dists, 95))
    max_inlier_mm = float(np.max(inlier_dists))

    per_pose_rmse: dict[str, float] = {}
    for o in valid_obs:
        d_pose = np.abs(o.in_board_points_3d_mm @ normal + d_mm)
        per_pose_rmse[o.pose_name] = float(np.sqrt(np.mean(d_pose**2)))

    result = LaserPlaneCalibration(
        laser_id=laser_id,
        normal=normal,
        d_mm=float(d_mm),
        rmse_mm=rmse_mm,
        p95_mm=p95_mm,
        max_inlier_mm=max_inlier_mm,
        inlier_count=int(np.count_nonzero(inliers)),
        total_points=int(len(all_pts)),
        pose_count=distinct,
        per_pose_rmse_mm=per_pose_rmse,
        calibrated_at=datetime.now().isoformat(timespec="seconds"),
    )

    _accept(result, min_poses, min_inlier_ratio, target_plane_rmse_mm)
    return result


def save_laser_plane_calibration(
    calib: LaserPlaneCalibration,
    output_path: str | Path,
    *,
    min_poses=5,
    min_inlier_ratio=0.9,
    target_plane_rmse_mm=0.1,
) -> Path:
    """Check acceptance and atomically replace the calibration YAML."""
    _accept(calib, min_poses, min_inlier_ratio, target_plane_rmse_mm)
    path = resolve_project_path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    a, b, c, d = calib.abcd
    payload: dict[str, Any] = {
        "laser_id": calib.laser_id,
        "calibrated_at": calib.calibrated_at
        or datetime.now().isoformat(timespec="seconds"),
        "plane_equation_mm": {"a": a, "b": b, "c": c, "d": d},
        "metrics_mm": {
            "rmse_mm": round(calib.rmse_mm, 5),
            "p95_mm": round(calib.p95_mm, 5),
            "max_inlier_mm": round(calib.max_inlier_mm, 5),
        },
        "inlier_count": int(calib.inlier_count),
        "total_points": int(calib.total_points),
        "inlier_ratio": round(calib.inlier_count / max(calib.total_points, 1), 4),
        "pose_count": int(calib.pose_count),
        "per_pose_rmse_mm": {k: round(v, 5) for k, v in calib.per_pose_rmse_mm.items()},
    }
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as fh:
        tmp = Path(fh.name)
    try:
        tmp.write_text(
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
            encoding="utf8",
        )
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def load_laser_plane_calibration(yaml_path: str | Path) -> LaserPlaneCalibration:
    """Load LaserPlaneCalibration from YAML."""
    path = resolve_project_path(yaml_path)
    if not path.exists():
        raise FileNotFoundError(f"Laser plane calibration file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    eq = data["plane_equation_mm"]
    normal = np.asarray([eq["a"], eq["b"], eq["c"]], dtype=np.float64)
    normal /= float(np.linalg.norm(normal))
    metrics = data.get("metrics_mm", {})
    return LaserPlaneCalibration(
        laser_id=str(data.get("laser_id", "laser")),
        normal=normal,
        d_mm=float(eq["d"]),
        rmse_mm=float(metrics.get("rmse_mm", 0.0)),
        p95_mm=float(metrics.get("p95_mm", 0.0)),
        max_inlier_mm=float(metrics.get("max_inlier_mm", 0.0)),
        inlier_count=int(data.get("inlier_count", 0)),
        total_points=int(data.get("total_points", 0)),
        pose_count=int(data.get("pose_count", 0)),
        per_pose_rmse_mm={
            k: float(v) for k, v in data.get("per_pose_rmse_mm", {}).items()
        },
        calibrated_at=str(data.get("calibrated_at", "")),
    )
