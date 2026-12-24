"""Synthetic ground-truth unit tests for Stage 2 calibration and single-profile 3D triangulation.

NOTE: These tests strictly use mathematically synthesized pinhole + distortion projections
to validate algorithm correctness. They do NOT replace physical calibration with real images.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opto3d.calibration.camera_calib import (
    CameraCalibration,
    calibrate_camera_from_detections,
    load_camera_calibration,
    save_camera_calibration,
    solve_board_pose,
)
from opto3d.calibration.laser_plane_calib import (
    LaserPoseObservation,
    calibrate_laser_plane_from_observations,
    load_laser_plane_calibration,
    save_laser_plane_calibration,
)
from opto3d.calibration.target_detector import (
    TargetSpec,
    build_target_object_points,
    detect_calibration_target,
    filter_points_inside_target,
)
from opto3d.reconstruction.triangulation import save_points_3d_csv, save_points_3d_ply, triangulate_laser_points


def _ground_truth_camera() -> CameraCalibration:
    """Exact synthetic MV-CS016-10UC (1440x1080, IMX273 3.45 um) + 8.0 mm lens."""
    f_px = 8.0 / 0.00345  # ~2318.84 px
    K = np.array([[f_px, 0.0, 722.5], [0.0, f_px, 538.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    dist = np.array([[-0.11, 0.045, 0.0008, -0.0005, 0.0]], dtype=np.float64)
    return CameraCalibration(
        image_width=1440,
        image_height=1080,
        camera_matrix=K,
        dist_coeffs=dist,
        rms_reproj_error_px=0.0,
        pixel_pitch_um=3.45,
    )


def _render_synthetic_chessboard_image(spec: TargetSpec) -> np.ndarray:
    """Render a crisp synthetic fronto-parallel chessboard image for detector verification."""
    sq = 44
    n_cols_sq = spec.cols + 1
    n_rows_sq = spec.rows + 1
    margin = 60
    h = n_rows_sq * sq + 2 * margin
    w = n_cols_sq * sq + 2 * margin
    img = np.full((h, w), 230, dtype=np.uint8)
    for r in range(n_rows_sq):
        for c in range(n_cols_sq):
            if (r + c) % 2 == 0:
                y0, x0 = margin + r * sq, margin + c * sq
                img[y0 : y0 + sq, x0 : x0 + sq] = 25
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def test_target_detector_and_hull_filter() -> None:
    spec = TargetSpec(pattern="chessboard", cols=9, rows=6, square_size_mm=10.0)
    img = _render_synthetic_chessboard_image(spec)
    det = detect_calibration_target(img, spec)
    assert det.found
    assert det.corners_px.shape == (54, 1, 2)
    assert det.object_points_mm.shape == (54, 3)

    # Center of image is strictly inside board; corner (10, 10) is strictly outside
    test_pts = np.array([[img.shape[1] / 2.0, img.shape[0] / 2.0], [10.0, 10.0]], dtype=np.float64)
    mask = filter_points_inside_target(test_pts, det.hull_px, inner_margin_px=5.0)
    assert bool(mask[0]) is True
    assert bool(mask[1]) is False


def test_stage2_full_synthetic_pipeline_camera_laser_and_step_height(tmp_path: Path) -> None:
    gt_cam = _ground_truth_camera()
    spec = TargetSpec(pattern="chessboard", cols=9, rows=6, square_size_mm=12.0)
    obj_pts = build_target_object_points(spec)
    board_center = obj_pts.mean(axis=0)
    obj_centered = (obj_pts - board_center).astype(np.float32)

    rng = np.random.default_rng(2027)

    # 1. Synthesize 18 diverse 3D board poses -> verify Zhang camera calibration
    names: list[str] = []
    obj_list: list[np.ndarray] = []
    img_list: list[np.ndarray] = []
    for idx in range(18):
        rx = rng.uniform(-0.45, 0.45)
        ry = rng.uniform(-0.45, 0.45)
        rz = rng.uniform(-0.35, 0.35)
        rvec = np.array([rx, ry, rz], dtype=np.float64)
        tvec = np.array([rng.uniform(-45.0, 45.0), rng.uniform(-35.0, 35.0), rng.uniform(280.0, 440.0)], dtype=np.float64)

        proj, _ = cv2.projectPoints(obj_centered, rvec, tvec, gt_cam.camera_matrix, gt_cam.dist_coeffs)
        proj_noisy = proj.reshape(-1, 2) + rng.normal(0.0, 0.03, size=(len(obj_centered), 2))
        names.append(f"sim_{idx:02d}.png")
        obj_list.append(obj_centered)
        img_list.append(proj_noisy.reshape(-1, 1, 2).astype(np.float32))

    report = calibrate_camera_from_detections(
        image_names=names,
        object_points_list=obj_list,
        image_points_list=img_list,
        image_size=(gt_cam.image_width, gt_cam.image_height),
        pixel_pitch_um=3.45,
    )
    cal = report.calibration
    assert cal.rms_reproj_error_px < 0.08
    assert abs(cal.estimated_focal_mm - 8.0) < 0.08
    assert abs(cal.cx - gt_cam.cx) < 2.0
    assert abs(cal.cy - gt_cam.cy) < 2.0

    cam_yaml = save_camera_calibration(cal, tmp_path / "calib_camera.yaml")
    cal_loaded = load_camera_calibration(cam_yaml)
    assert np.allclose(cal_loaded.camera_matrix, cal.camera_matrix)
    assert np.allclose(cal_loaded.dist_coeffs, cal.dist_coeffs)

    # 2. Synthesize known ground-truth 3D laser plane + 8 board poses + 5% outliers -> verify RANSAC+SVD plane fit
    gt_n = np.array([0.55, 0.12, 0.8264986], dtype=np.float64)
    gt_n /= np.linalg.norm(gt_n)
    gt_d = -260.0  # Passes ~314 mm in front of camera

    observations: list[LaserPoseObservation] = []
    for p_idx in range(8):
        rvec = np.array([rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), rng.uniform(-0.2, 0.2)], dtype=np.float64)
        tvec = np.array([rng.uniform(-25.0, 25.0), rng.uniform(-20.0, 20.0), 270.0 + p_idx * 22.0], dtype=np.float64)
        R_b, _ = cv2.Rodrigues(rvec)

        # Solve board pose via PnP from projected corners
        proj_c, _ = cv2.projectPoints(obj_centered, rvec, tvec, gt_cam.camera_matrix, gt_cam.dist_coeffs)
        _, _, n_b, d_b, pnp_err = solve_board_pose(proj_c, obj_centered, cal_loaded)
        assert pnp_err < 0.15

        # Intersect gt laser plane with gt board plane to generate 60 exact 3D points along their line of intersection
        n_b_gt = R_b[:, 2]
        d_b_gt = -float(np.dot(n_b_gt, tvec))
        line_dir = np.cross(gt_n, n_b_gt)
        line_dir /= np.linalg.norm(line_dir)
        # Find one point on both planes closest to tvec
        A_sys = np.vstack([gt_n, n_b_gt, line_dir])
        b_sys = np.array([-gt_d, -d_b_gt, float(np.dot(line_dir, tvec))])
        p_line0 = np.linalg.solve(A_sys, b_sys)

        s_vals = np.linspace(-45.0, 45.0, 60)
        pts_3d = p_line0[None, :] + s_vals[:, None] * line_dir[None, :]
        # Add realistic sub-0.02mm measurement jitter + 3 gross outliers per pose
        pts_3d += rng.normal(0.0, 0.015, size=pts_3d.shape)
        pts_3d[:3] += 6.0 * gt_n  # 6 mm gross outlier spike (tests RANSAC rejection!)

        observations.append(
            LaserPoseObservation(
                pose_name=f"pose_{p_idx:02d}",
                pnp_reproj_error_px=pnp_err,
                raw_laser_points_count=len(pts_3d),
                in_board_points_3d_mm=pts_3d,
                board_normal=n_b,
                board_d_mm=d_b,
            )
        )

    plane_cal = calibrate_laser_plane_from_observations(
        "laser_a", observations, inlier_threshold_mm=0.20, ransac_iterations=600
    )
    angle_err_deg = math.degrees(math.acos(np.clip(abs(float(np.dot(plane_cal.normal, gt_n))), 0.0, 1.0)))
    assert angle_err_deg < 0.02, f"Laser plane normal error {angle_err_deg:.4f} deg too large"
    assert abs(plane_cal.d_mm - gt_d) < 0.08, f"Laser plane d error {abs(plane_cal.d_mm - gt_d):.4f} mm too large"
    assert plane_cal.rmse_mm < 0.03

    lp_yaml = save_laser_plane_calibration(plane_cal, tmp_path / "calib_laser_a.yaml")
    lp_loaded = load_laser_plane_calibration(lp_yaml)

    # 3. Single-profile 3D triangulation of a known 25.000 mm step block -> verify real millimeter accuracy
    # Build two parallel Z-planes separated by exactly 25.000 mm along camera Z, intersected by gt laser plane
    z_low, z_high = 330.0, 305.0  # step height = 25.000 mm
    y_low = np.linspace(-30.0, -5.0, 40)
    y_high = np.linspace(5.0, 30.0, 40)
    x_low = -(gt_n[1] * y_low + gt_n[2] * z_low + gt_d) / gt_n[0]
    x_high = -(gt_n[1] * y_high + gt_n[2] * z_high + gt_d) / gt_n[0]

    gt_pts_low = np.column_stack([x_low, y_low, np.full_like(y_low, z_low)])
    gt_pts_high = np.column_stack([x_high, y_high, np.full_like(y_high, z_high)])
    gt_profile = np.vstack([gt_pts_low, gt_pts_high])

    proj_prof, _ = cv2.projectPoints(gt_profile, np.zeros(3), np.zeros(3), gt_cam.camera_matrix, gt_cam.dist_coeffs)
    px_noisy = proj_prof.reshape(-1, 2) + rng.normal(0.0, 0.10, size=(len(gt_profile), 2))

    tri_res = triangulate_laser_points(px_noisy, cal_loaded, lp_loaded)
    assert len(tri_res.points_3d_mm) == len(gt_profile)

    rec_z_low = float(np.mean(tri_res.points_3d_mm[:40, 2]))
    rec_z_high = float(np.mean(tri_res.points_3d_mm[40:, 2]))
    measured_step_mm = rec_z_low - rec_z_high
    assert abs(measured_step_mm - 25.0) < 0.08, f"Step height measured {measured_step_mm:.4f} mm vs 25.000 mm"

    ply_path = save_points_3d_ply(tri_res.points_3d_mm, tmp_path / "step_profile.ply")
    csv_path = save_points_3d_csv(tri_res.points_3d_mm, tmp_path / "step_profile.csv", tri_res.source_pixels_xy)
    assert ply_path.exists() and "element vertex 80" in ply_path.read_text(encoding="utf-8")
    assert csv_path.exists()
