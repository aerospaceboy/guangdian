"""Stage 2 optical camera & laser-plane calibration modules."""

from opto3d.calibration.camera_calib import (
    CameraCalibration,
    CameraCalibrationReport,
    calibrate_camera_from_detections,
    load_camera_calibration,
    save_camera_calibration,
    solve_board_pose,
    undistort_points_normalized,
)
from opto3d.calibration.laser_plane_calib import (
    LaserPlaneCalibration,
    LaserPoseObservation,
    calibrate_laser_plane_from_observations,
    extract_board_laser_points_3d,
    fit_plane_ransac_svd,
    load_laser_plane_calibration,
    save_laser_plane_calibration,
)
from opto3d.calibration.target_detector import (
    TargetDetection,
    TargetSpec,
    build_target_object_points,
    detect_calibration_target,
    draw_target_detection,
    filter_points_inside_target,
)

__all__ = [
    "CameraCalibration",
    "CameraCalibrationReport",
    "LaserPlaneCalibration",
    "LaserPoseObservation",
    "TargetDetection",
    "TargetSpec",
    "build_target_object_points",
    "calibrate_camera_from_detections",
    "calibrate_laser_plane_from_observations",
    "detect_calibration_target",
    "draw_target_detection",
    "extract_board_laser_points_3d",
    "filter_points_inside_target",
    "fit_plane_ransac_svd",
    "load_camera_calibration",
    "load_laser_plane_calibration",
    "save_camera_calibration",
    "save_laser_plane_calibration",
    "solve_board_pose",
    "undistort_points_normalized",
]
