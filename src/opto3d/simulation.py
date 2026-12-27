"""Ideal top-surface simulator. Projects and triangulates before any fusion.

No access to the shape or truth from the reconstruction pipeline.
"""

from opto3d.utils.config_loader import project_root
import json
import numpy as np
import cv2
from opto3d.calibration.axis_calib import AxisCalibration, unit
from opto3d.calibration.camera_calib import load_camera_calibration
from opto3d.motion.emm_v5 import MockTurntable
from opto3d.calibration.axis_calib import calibrate_axis
from opto3d.calibration.laser_plane_calib import (
    LaserPoseObservation,
    calibrate_laser_plane_from_observations,
)
from opto3d.reconstruction.triangulation import triangulate_laser_points
from opto3d.reconstruction.fusion import Profile
from opto3d.station import specimens

ROOT = project_root()
TRUTHS = {
    "A_cylinder": np.pi * 40**2 * 65,
    "A_cube": 80**3,
    "A_cone": np.pi * 45**2 * 90 / 3,
    "B_pockets": 80**2 * 70 - (np.pi * 7.5**2 + 15**2) * 5,
    "B_through": np.pi * (44**2 - 8**2) * 55,
    "C_freeform": np.pi * 43**2 * 55,
}
ALL_TARGETS = {**TRUTHS, **specimens.VOLUMES}


def surface(case, x, y):
    if case in specimens.VOLUMES:
        return specimens.upper_surface(case, x, y)
    r = np.hypot(x, y)
    if case == "A_cylinder":
        return np.where(r < 40, 65.0, 0.0)
    if case == "A_cube":
        return np.where(np.maximum(np.abs(x), np.abs(y)) < 40, 80.0, 0.0)
    if case == "A_cone":
        return np.maximum(90 - 2 * r, 0.0)
    if case == "B_pockets":
        pits = (np.hypot(x - 16, y - 6) < 7.5) | (
            np.maximum(abs(x + 16), abs(y + 6)) < 7.5
        )
        return 70.0 * (np.maximum(abs(x), abs(y)) < 40) - 5.0 * pits
    if case == "B_through":
        # Explicit returns at the base of the hole, separate from occlusion tests.
        return np.where((r < 44) & (np.hypot(x - 14, y + 5) >= 8), 55.0, 0.0)
    if case == "C_freeform":
        # Both waves integrate to zero by odd symmetry over a circular disk.
        return np.where(
            r < 43, 55 + 12 * np.sin(x / 10) * np.cos(y / 12) + 8 * np.sin(y / 8), 0.0
        )
    raise ValueError(case)


def geometry():
    cfg = json.loads(
        (ROOT / "cad/fixed_optics_v3_5_clean/parameters.json").read_text("utf8")
    )
    camera = load_camera_calibration(ROOT / "config/calib_camera.yaml")
    body = np.array(cfg["camera"])
    look = unit(np.array(cfg["camera_aim"]) - body)
    right = unit(np.cross(look, [0, 0, 1]))
    rot = np.stack((right, np.cross(look, right), look))
    pupil = body + cfg["pupil_fwd_nominal"] * look
    center = -rot @ pupil
    normal = rot[:, 2]
    axis = AxisCalibration(normal, center, normal, float(normal @ center))
    return cfg, camera, rot, pupil, axis


def scan(case, step=0.25, noise_px=0.01, *, check=None):
    if case not in ALL_TARGETS or not np.isfinite(step) or not 0.025 <= step <= 360:
        raise ValueError("Invalid simulation case or angle")
    cfg, camera, rot, pupil, axis = geometry()
    rng = np.random.default_rng(2027)
    frames = []
    # Calibrate independently of target geometry and scan noise.
    jig = np.random.default_rng(826)
    a = np.arange(0, 360, 15)
    tracks = np.c_[
        30 * np.cos(np.deg2rad(a)), 30 * np.sin(np.deg2rad(a)), np.full(len(a), 25.0)
    ]
    base = jig.uniform([-45, -45, 0], [45, 45, 0], (128, 3))

    def observe(p):
        return (p - pupil) @ rot.T + jig.normal(0, 0.003, p.shape)

    fitted = calibrate_axis(a, observe(tracks), observe(base))
    motor = MockTurntable()
    motor.home()
    angles = []
    for _ in range(round(360 / step)):
        angles.append(motor.angle_deg)
        motor.move(step)
    if not np.isclose(motor.angle_deg, 360):
        raise ValueError("Step must divide one turn")
    angles = np.array(angles)
    for name in ("A", "B"):
        laser = np.array(cfg[name])
        direction = unit([*laser[:2], 0])
        observations = []
        for z_ref in range(0, 121, 15):
            stripe = np.linspace(-55, 55, 121)[:, None] * direction + [0, 0, z_ref]
            observations.append(
                LaserPoseObservation(
                    str(z_ref),
                    0,
                    len(stripe),
                    observe(stripe),
                    axis.n,
                    -axis.z0 - z_ref,
                )
            )
        plane = calibrate_laser_plane_from_observations(name, observations)
        # 0.20 mm nominal pitch, with per-view phase to avoid radial aliasing.
        for start in range(0, len(angles), 64):
            if check:
                check()
            a = angles[start : start + 64]
            rad = np.deg2rad(a)[:, None]
            r = np.arange(-60, 60, 0.2)[None, :] + rng.uniform(0, 0.2, (len(a), 1))
            wx, wy = r * direction[0], r * direction[1]
            x = wx * np.cos(rad) + wy * np.sin(rad)
            y = -wx * np.sin(rad) + wy * np.cos(rad)
            z = surface(case, x, y)
            keep = np.ones_like(z, bool)
            if case in specimens.VOLUMES:
                out = (
                    laser
                    + unit(np.array(cfg["laser_aim"]) - laser) * cfg["laser_l"] / 2
                )
                keep &= specimens.observed(case, x, y, z, rad, out, pupil)
            if case == "B_pockets":
                # Both paths must clear the aperture at the mouth.
                out = (
                    laser
                    + unit(np.array(cfg["laser_aim"]) - laser) * cfg["laser_l"] / 2
                )
                for origin in (out, pupil):
                    t = 5 / (origin[2] - 65)
                    u = wx + t * (origin[0] - wx)
                    v = wy + t * (origin[1] - wy)
                    qx = u * np.cos(rad) + v * np.sin(rad)
                    qy = -u * np.sin(rad) + v * np.cos(rad)
                    keep &= (z != 65) | (surface(case, qx, qy) == 65)
            world = np.stack([wx, wy, z], axis=-1)[keep]
            p = (world - pupil) @ rot.T
            uv = cv2.projectPoints(
                p, np.zeros(3), np.zeros(3), camera.camera_matrix, camera.dist_coeffs
            )[0].reshape(-1, 2)
            uv += rng.normal(0, noise_px, uv.shape)
            if not ((uv >= 0) & (uv < [camera.image_width, camera.image_height])).all():
                raise RuntimeError("Outside calibrated field")
            cloud = triangulate_laser_points(uv, camera, plane)
            assert not cloud.rejected_count
            chunks = np.split(cloud.points_3d_mm, keep.sum(axis=1).cumsum()[:-1])
            frames.extend(Profile(float(t), name, xyz) for t, xyz in zip(a, chunks))
    return frames, fitted
