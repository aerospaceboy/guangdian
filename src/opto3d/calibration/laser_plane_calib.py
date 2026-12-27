"""Laser light-plane calibration via multi-pose board intersection + RANSAC/SVD orthogonal fitting."""

from __future__ import annotations

from dataclasses import dataclass, field
from tempfile import NamedTemporaryFile
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import yaml

from opto3d.calibration.camera_calib import (
    CameraCalibration,
    solve_board_pose,
    undistort_points_normalized,
)
from opto3d.calibration.target_detector import (
    TargetDetection,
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
    weights: np.ndarray | None = None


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
    held_out_rmse_mm: dict[str, float] = field(default_factory=dict)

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
    if not (
        np.isfinite(pts).all()
        and 0 < inlier_threshold_mm < np.inf
        and isinstance(iterations, (int, np.integer))
        and iterations > 0
    ):
        raise ValueError("Invalid points or RANSAC parameters")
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
            if cnt == n_pts:
                break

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
    detection: TargetDetection | None = None,
) -> LaserPoseObservation:
    """Recover 3D laser stripe points lying strictly on the detected calibration board plane."""
    expected = (cam_calib.image_height, cam_calib.image_width)
    if laser_off_bgr.shape != laser_on_bgr.shape or laser_off_bgr.shape[:2] != expected:
        raise ValueError(f"Calibration resolution mismatch in pose '{pose_name}'")
    det = (
        detection
        if detection is not None
        else detect_calibration_target(laser_off_bgr, target_spec)
    )
    if not det.found:
        raise ValueError(f"Calibration target not detected in pose '{pose_name}'.")

    _, _, n_b, d_b, pnp_err = solve_board_pose(
        det.corners_px, det.object_points_mm, cam_calib
    )
    if not np.isfinite(pnp_err) or pnp_err > max_pnp_reproj_error_px:
        raise ValueError(
            f"Pose '{pose_name}' PnP reprojection error {pnp_err:.3f} px exceeds limit {max_pnp_reproj_error_px:.3f} px."
        )

    laser_res = extract_laser_centerline(laser_on_bgr, laser_off_bgr, laser_cfg)
    pts_2d = laser_res.points_xy
    inside = filter_points_inside_target(
        pts_2d, det.hull_px, inner_margin_px=board_inner_margin_px
    )
    pts_in = pts_2d[inside]

    weights = None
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
        if len(pts_3d):
            weights = _photometric_weights(
                laser_off_bgr,
                laser_on_bgr,
                pts_in[valid][pos_depth],
                laser_cfg.steger_sigma,
            )

    return LaserPoseObservation(
        pose_name=pose_name,
        pnp_reproj_error_px=pnp_err,
        raw_laser_points_count=len(pts_2d),
        in_board_points_3d_mm=pts_3d,
        board_normal=n_b,
        board_d_mm=d_b,
        weights=weights,
    )


def _photometric_weights(dark, lit, pixels, sigma):
    """Downweight distorted stripes at abrupt board texture or sensor clipping.

    Only the fit uses these positive weights. All observed points still count
    towards the inlier ratio, unweighted RMS and held-out validation.
    """
    radius = max(1, min(24, int(np.ceil(2 * sigma))))
    kernel = np.ones((2 * radius + 1, 2 * radius + 1), np.uint8)
    y0, x0 = dark.shape[:2]
    x, y = np.rint(pixels).astype(int).T
    x = np.clip(x, 0, x0 - 1)
    y = np.clip(y, 0, y0 - 1)
    bg = dark if dark.ndim == 2 else cv2.extractChannel(dark, 2)
    contrast = cv2.morphologyEx(bg, cv2.MORPH_GRADIENT, kernel)[y, x].astype(float)
    red = lit[y, x] if lit.ndim == 2 else lit[y, x, 2]
    return np.maximum(
        0.02, np.where(red >= 250, 0.35, 1.0) / (1.0 + (contrast / 48.0) ** 2)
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


def _pose_groups(observations):
    independent = []
    groups = []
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
        index = next(
            (
                j
                for j, (u, q) in enumerate(independent)
                if abs(d - q) < 1.0 and abs(n @ u) >= np.cos(np.deg2rad(1.0))
            ),
            None,
        )
        if index is None:
            index = len(independent)
            independent.append((n, d))
        groups.append(index)
    return independent, np.asarray(groups, dtype=int)


def _pose_diversity(observations, min_poses):
    independent, _ = _pose_groups(observations)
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


def _balanced_fit(points, group_ids, quality, threshold, iterations):
    """Fit an orthogonal plane. Each independent pose has bounded influence."""
    normal, d, keep = fit_plane_ransac_svd(points, threshold, iterations)
    # A tiny minority of a bad pose must never get the weight of a full pose.
    total_count = np.bincount(group_ids)
    for _ in range(6):
        residual = points @ normal + d
        selected = residual[keep]
        if len(selected) < 6:
            raise ValueError("Insufficient plane consensus")
        scale = max(
            0.01, 1.4826 * float(np.median(np.abs(selected - np.median(selected))))
        )
        base = quality * keep
        normalization = np.maximum(
            np.bincount(group_ids, weights=base), total_count * 0.1
        )
        # Cauchy weights moderate the effect of coherent, biased board edges.
        w = (base / normalization[group_ids]) / (1 + (residual / (1.5 * scale)) ** 2)
        center = np.average(points, axis=0, weights=w)
        delta = points - center
        trial = np.linalg.eigh((delta.T * w) @ delta)[1][:, 0]
        if trial @ center < 0:
            trial = -trial
        nd = -float(trial @ center)
        converged = np.linalg.norm(normal - trial) < 1e-10 and abs(nd - d) < 1e-7
        normal, d = trial, nd
        keep = np.abs(points @ normal + d) <= threshold
        if converged:
            break
    if np.count_nonzero(keep) < 6:
        raise ValueError("Insufficient weighted plane consensus")
    _spatial_support(points[keep])
    return normal, d, keep


def _holdout(points, group_ids, quality, names, threshold, iterations):
    """Keep all copies of a pose out of the training set at once.

    Evaluate the best-supported 90% of the omitted measurements, allowing
    for gross background returns. Training never sees a held-out point.
    """
    scores = {}
    for g, name in names.items():
        test = group_ids == g
        train = ~test
        n, d, _ = _balanced_fit(
            points[train],
            group_ids[train],
            quality[train],
            threshold,
            min(120, iterations),
        )
        e = np.abs(points[test] @ n + d)
        count = max(1, int(np.ceil(0.90 * len(e))))
        scores[name] = float(np.sqrt(np.mean(np.partition(e, count - 1)[:count] ** 2)))
    return scores


def validate_laser_plane(
    calib, min_poses=5, min_inlier_ratio=0.90, target_plane_rmse_mm=0.10
):
    if (
        min_poses < 5
        or not 0.90 <= min_inlier_ratio <= 1
        or not 0 < target_plane_rmse_mm <= 0.1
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
    if calib.inlier_count < 10 * calib.pose_count:
        raise ValueError("Too few inliers to support the stated number of poses")
    if (
        not np.isfinite(
            [calib.p95_mm, calib.max_inlier_mm, *calib.per_pose_rmse_mm.values()]
        ).all()
        or min(calib.p95_mm, calib.max_inlier_mm, *calib.per_pose_rmse_mm.values()) < 0
    ):
        raise ValueError("Invalid laser residuals")
    if calib.held_out_rmse_mm and (
        len(calib.held_out_rmse_mm) != calib.pose_count
        or any(
            not 0 <= v <= 2 * target_plane_rmse_mm
            for v in calib.held_out_rmse_mm.values()
        )
    ):
        raise ValueError(
            "Held-out pose RMSE exceeds limit. Check board position and exposure."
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
    if len({o.pose_name for o in valid_obs}) != len(valid_obs):
        raise ValueError("Use unique pose names")
    _, group_index = _pose_groups(valid_obs)
    lengths = [len(o.in_board_points_3d_mm) for o in valid_obs]
    group_ids = np.repeat(group_index, lengths)
    weights = []
    for o, count in zip(valid_obs, lengths):
        w = np.ones(count) if o.weights is None else np.asarray(o.weights, dtype=float)
        if w.shape != (count,) or not np.all((w > 0) & (w <= 1)):
            raise ValueError("Invalid photometric weights")
        weights.append(w)
    quality = np.concatenate(weights)
    normal, d_mm, inliers = _balanced_fit(
        all_pts, group_ids, quality, inlier_threshold_mm, ransac_iterations
    )

    parts = np.split(
        inliers, np.cumsum([len(o.in_board_points_3d_mm) for o in valid_obs])[:-1]
    )
    qualified = [mask.sum() >= max(10, 0.5 * len(mask)) for mask in parts]
    supported = [o for o, good in zip(valid_obs, qualified) if good]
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

    validate_laser_plane(result, min_poses, min_inlier_ratio, target_plane_rmse_mm)
    supported_names = {
        int(g): o.pose_name
        for o, g, good in zip(valid_obs, group_index, qualified)
        if good
    }
    result.held_out_rmse_mm = _holdout(
        all_pts,
        group_ids,
        quality,
        supported_names,
        inlier_threshold_mm,
        ransac_iterations,
    )
    validate_laser_plane(result, min_poses, min_inlier_ratio, target_plane_rmse_mm)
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
    validate_laser_plane(calib, min_poses, min_inlier_ratio, target_plane_rmse_mm)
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
        "held_out_rmse_mm": dict(calib.held_out_rmse_mm),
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
    norm = float(np.linalg.norm(normal))
    if not np.isfinite(norm) or norm < 1e-9 or not np.isfinite(float(eq["d"])):
        raise ValueError(f"Invalid plane coefficients in {path.name}")
    normal /= norm
    metrics = data.get("metrics_mm", {})
    return LaserPlaneCalibration(
        laser_id=str(data.get("laser_id", "laser")),
        normal=normal,
        d_mm=float(eq["d"]) / norm,
        rmse_mm=float(metrics["rmse_mm"]),
        p95_mm=float(metrics.get("p95_mm", 0.0)),
        max_inlier_mm=float(metrics.get("max_inlier_mm", 0.0)),
        inlier_count=int(data.get("inlier_count", 0)),
        total_points=int(data.get("total_points", 0)),
        pose_count=int(data.get("pose_count", 0)),
        per_pose_rmse_mm={
            k: float(v) for k, v in data.get("per_pose_rmse_mm", {}).items()
        },
        calibrated_at=str(data.get("calibrated_at", "")),
        held_out_rmse_mm={
            k: float(v) for k, v in data.get("held_out_rmse_mm", {}).items()
        },
    )
