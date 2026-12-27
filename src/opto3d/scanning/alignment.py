"""Practical V3.5 calibration from stationary triplets and an eccentric flat cylinder.

The cylinder diameter and height are estimated solely for consistency checks.
Only the measured platform and trajectories enter the spindle fit.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import numpy as np
import cv2

from opto3d.calibration.axis_calib import AxisCalibration, calibrate_axis, transverse
from opto3d.camera.frame_counter import follows
from opto3d.calibration.camera_calib import load_camera_calibration
from opto3d.calibration.laser_plane_calib import (
    calibrate_laser_plane_from_observations,
    extract_board_laser_points_3d,
    fit_plane_ransac_svd,
)
from opto3d.calibration.target_detector import TargetSpec, detect_calibration_target
from opto3d.laser import LaserExtractionConfig
from opto3d.reconstruction.fusion import Profile
from opto3d.utils.config_loader import load_yaml_config
from opto3d.utils.image_io import load_image
from opto3d.utils.atomic import write_json
from .calibrations import LASERS, check_axis, validate_camera
from .manifest import reconstruct


class RejectedPose(ValueError):
    """The pictures were acquired correctly but the pose cannot be used."""


def triplet_paths(root):
    return sorted(p.parent for p in Path(root).glob("*/triplet.json"))


def load_triplet(folder):
    folder = Path(folder)
    info = json.loads((folder / "triplet.json").read_text("utf8"))
    seq = info.get("frame_numbers", [])
    names = ("off.bmp", "a.bmp", "b.bmp")
    hashes = info.get("images_sha256")
    if info.get("status") != "complete" or len(seq) != 3 or len(set(seq)) != 3:
        raise ValueError("该工位的三帧不完整")
    if hashes is not None or info.get("acquisition_algorithm") == "E6":
        if (
            not isinstance(hashes, dict)
            or set(hashes) != set(names)
            or not all(isinstance(v, str) and len(v) == 64 for v in hashes.values())
            or not all(follows(a, b) for a, b in zip([None, *seq], seq))
        ):
            raise ValueError("标定工位的文件校验或帧号不完整")
        return tuple(load_image(folder / name, expected_sha256=hashes[name]) for name in names)
    return tuple(load_image(folder / name) for name in names)


def _pose_model(configuration):
    cfg = load_yaml_config(Path(configuration) / "calib_stage2.yaml")
    camera = load_camera_calibration(Path(configuration) / "calib_camera.yaml")
    validate_camera(camera)
    spec = TargetSpec.from_dict(cfg)
    stripe = LaserExtractionConfig.from_dict(
        load_yaml_config(Path(configuration) / "laser_stage1.yaml")
    )
    limits = cfg["laser_plane_calibration"]
    return camera, spec, stripe, limits


def _inspect_pose(name, images, model):
    camera, spec, stripe, limits = model
    off, a, b = images
    detection = detect_calibration_target(off, spec)
    if not detection.found:
        raise ValueError("未识别到完整标定板，请检查暗场照明、曝光和视野")
    group = [
        extract_board_laser_points_3d(
            name,
            off,
            image,
            spec,
            camera,
            stripe,
            float(limits["board_inner_margin_px"]),
            float(limits["max_pnp_reproj_error_px"]),
            detection=detection,
        )
        for image in [a, b]
    ]
    if min(len(o.in_board_points_3d_mm) for o in group) < 10:
        raise ValueError("板内有效光条不足 10 点，请检查两路激光和曝光")
    return group


def check_pose(triplet, configuration):
    group = _inspect_pose(
        "current", (triplet.dark, triplet.left, triplet.right), _pose_model(configuration)
    )
    return group[0].pnp_reproj_error_px, [len(o.in_board_points_3d_mm) for o in group]


def fit_planes(root, configuration, check=lambda: None, progress=lambda *args: None):
    """Fit both channels, never activate a half-finished pair."""
    root = Path(root)
    model = _pose_model(configuration)
    limits = model[-1]
    poses = triplet_paths(root)
    minimum = max(5, int(limits["min_poses"]))
    if len(poses) < minimum:
        raise ValueError(f"当前仅有 {len(poses)} 组，请采集至少 {minimum} 个不同高度或倾角")
    observations = {k: [] for k in LASERS}
    diagnostics = {}
    serials = set()
    for i, folder in enumerate(poses):
        check()
        progress("planes", i + 1, len(poses))
        try:
            off, a, b = load_triplet(folder)
            serials.add(json.loads((folder / "triplet.json").read_text("utf8"))["serial"])
            group = _inspect_pose(folder.name, (off, a, b), model)
            diagnostics[folder.name] = dict(
                pnp_px=group[0].pnp_reproj_error_px,
                points=[len(o.in_board_points_3d_mm) for o in group],
            )
            for k, obs in zip(LASERS, group):
                observations[k].append(obs)
        except (ValueError, RuntimeError, cv2.error, KeyError, OSError) as exc:
            diagnostics[folder.name] = {"rejected": str(exc)}
    check()
    write_json(root / "observations.json", diagnostics)
    if len(serials) != 1:
        raise ValueError("各组相机编号不一致或无法读取")
    if len(observations[LASERS[0]]) < minimum:
        raise ValueError(
            f"仅 {len(observations[LASERS[0]])} 组同时识别棋盘和双激光，请复查 observations.json"
        )
    return {
        k: calibrate_laser_plane_from_observations(
            k,
            observations[k],
            float(limits["ransac_inlier_threshold_mm"]),
            int(limits["ransac_iterations"]),
            minimum,
            max(0.9, float(limits["min_inlier_ratio"])),
            min(0.1, float(limits["target_plane_rmse_mm"])),
        )
        for k in LASERS
    }


def empty_platform(folder, rig):
    dark, left, right = load_triplet(folder)
    return reconstruct(0, left, right, dark, rig)


def _support_plane(profiles):
    if len(profiles) != 2 or {p.laser_id for p in profiles} != set(LASERS):
        raise ValueError("需要独立空盘的两条光线")
    first, second = [np.asarray(p.points_mm, float) for p in profiles]
    all_points = np.vstack([first, second])
    if not np.isfinite(all_points).all() or min(len(first), len(second)) < 40:
        raise ValueError("空盘两路有效点不足")
    normal, d, mask = fit_plane_ransac_svd(all_points, 0.35, 300)
    if min(mask[: len(first)].mean(), mask[len(first) :].mean()) < 0.70:
        raise ValueError("空盘有过多非盘面回波，移开工件并检查环境反光")
    plane = all_points[mask]
    singular = np.linalg.svd(plane - plane.mean(0), compute_uv=False) / np.sqrt(len(plane))
    if singular[1] < 8 or abs(d) < 10:
        raise ValueError("空盘回波跨度不足，请检查两路激光和标定")
    # fit_plane_ransac_svd uses d<0. Surface heights increase towards the camera.
    return -normal, float(d), plane


def _edge_points(points, diff, camera):
    """Estimate the two ends of a laser stripe on a flat calibration face.

    Ridge points near a silhouette bend in image space. Fit the straight
    interior in 3D, reproject and locate the half-amplitude crossings instead
    of truncating the line at the last Hessian response on each side.
    """
    keep = np.ones(len(points), dtype=bool)
    if len(points) < 16 or not np.isfinite(points).all():
        raise ValueError("weak cylinder top")
    for _ in range(4):
        if keep.sum() < 16:
            raise ValueError("insufficient straight top segment")
        anchor = points[keep].mean(0)
        direction = np.linalg.svd(points[keep] - anchor, full_matrices=False)[2][0]
        t = (points - anchor) @ direction
        distances = np.linalg.norm(points - anchor - t[:, None] * direction, axis=1)
        keep = distances <= max(0.12, 4 * np.median(distances))
    if keep.sum() < 16:
        raise ValueError("fragmented calibration chord")
    ordered = np.sort(t[keep])
    lo, hi = ordered[0], ordered[-1]
    if hi - lo < 8 or np.max(np.diff(ordered)) > 1.4:
        raise ValueError("short or discontinuous top face")
    ends = []
    for guess, sign in ((lo, -1), (hi, 1)):
        params = guess + sign * np.arange(-min(5, (hi - lo) * 0.35), 4, 0.02)
        ray = anchor + params[:, None] * direction
        uv = cv2.projectPoints(
            ray, np.zeros(3), np.zeros(3), camera.camera_matrix, camera.dist_coeffs
        )[0].astype(np.float32)
        if (uv < 1).any() or (uv >= [diff.shape[1] - 1, diff.shape[0] - 1]).any():
            raise ValueError("chord leaves camera field")
        response = cv2.remap(diff, uv, None, cv2.INTER_LINEAR).ravel()
        plateau = float(np.median(response[: len(response) // 3]))
        if plateau < 22:
            raise ValueError("weak endpoint")
        half = 0.5 * plateau
        crossings = np.flatnonzero((response[:-1] >= half) & (response[1:] < half))
        if not len(crossings):
            raise ValueError("no supported light-to-dark crossing")
        i = crossings[np.argmin(abs(params[crossings] - guess))]
        u = (response[i] - half) / (response[i] - response[i + 1])
        edge = params[i] + (params[i + 1] - params[i]) * u
        ends.append(anchor + edge * direction)
    return np.asarray(ends)


@dataclass
class ChordProfile(Profile):
    ends: np.ndarray


class CylinderProbe:
    """Extract two small edge points while the original image is in memory."""

    def __init__(self, empty, camera):
        self.n, self.z0, _ = _support_plane(empty)
        self.camera = camera

    def __call__(self, angle, laser, xyz, diff):
        z = xyz @ self.n - self.z0
        mask = (z >= 5) & (z <= 120)
        peak = np.argmax(np.bincount(np.rint(z[mask] * 2).astype(int), minlength=241)) / 2
        try:
            endpoints = _edge_points(xyz[mask & (abs(z - peak) < 2.5)], diff, self.camera)
        except ValueError:
            # Keep the failed angle for coverage accounting, never invent its edges.
            endpoints = np.empty((0, 3))
        return ChordProfile(angle, laser, xyz, endpoints)


def _chord(points):
    """Return a supported line segment on the top face in table-plane coordinates."""
    if len(points) < 16:
        raise ValueError("insufficient top support")
    center = points[:, :2].mean(axis=0)
    _, _, v = np.linalg.svd(points[:, :2] - center, full_matrices=False)
    direction = v[0]
    t = (points[:, :2] - center) @ direction
    order = np.argsort(t)
    runs = np.split(order, np.flatnonzero(np.diff(t[order]) > 1.4) + 1)
    ids = max(runs, key=len)
    length = t[ids[-1]] - t[ids[0]]
    if length < 8 or len(ids) < 16:
        raise ValueError("short or fragmented chord")
    mid = center + direction * (t[ids[0]] + t[ids[-1]]) / 2
    return direction, mid, length, points[ids]


def _center(channels, top_z):
    # The centre lies on BOTH perpendicular bisectors. Do not average the
    # chord midpoints: neither laser generally passes through the cylinder axis.
    chords = []
    for points, ends in channels:
        if ends is not None:
            if len(ends) != 2 or np.max(abs(ends[:, 2] - top_z)) > 2:
                raise ValueError("missing or inconsistent edge signal")
            v = ends[1, :2] - ends[0, :2]
            length = np.linalg.norm(v)
            if length < 8:
                raise ValueError("short chord")
            chords.append((v / length, ends[:, :2].mean(axis=0), length, ends))
            continue
        local = points[np.abs(points[:, 2] - top_z) < 2.0]
        if len(local) < 16:
            raise ValueError("no top face")
        z = np.median(local[:, 2])
        chords.append(_chord(local[np.abs(local[:, 2] - z) < 0.8]))
    mat = np.stack([d for d, *_ in chords])
    if abs(np.linalg.det(mat)) < 0.2:
        raise ValueError("parallel chords")
    xy = np.linalg.solve(mat, [d @ mid for d, mid, *_ in chords])
    radii = [np.hypot(length / 2, np.linalg.norm(xy - mid)) for _, mid, length, _ in chords]
    if abs(radii[0] - radii[1]) > 1.0 or not 8 <= min(radii) <= 70:
        raise ValueError("inconsistent top radius")
    top = np.vstack([q[-1] for q in chords])
    design = np.c_[top[:, :2] - xy, np.ones(len(top))]
    c = np.linalg.lstsq(design, top[:, 2], rcond=None)[0]
    if np.sqrt(np.mean((design @ c - top[:, 2]) ** 2)) > 0.25:
        raise ValueError("not a flat top")
    return np.r_[xy, c[-1]], float(np.mean(radii))


@dataclass
class AxisFit:
    axis: AxisCalibration
    angles: np.ndarray
    centers: np.ndarray
    platform: np.ndarray
    radius: float
    rejected: int

    def save_observations(self, file, *, origin=None):
        meta = {} if origin is None else {"origin_json": json.dumps(origin, allow_nan=False)}
        np.savez_compressed(
            file,
            angles_deg=self.angles,
            tracks_mm=self.centers,
            platform_mm=self.platform,
            **meta,
        )


def fit_cylinder(profiles, empty, check=lambda: None):
    """Use one turn of an offset cylinder covering the spindle and both laser lines."""
    n, z0, platform = _support_plane(empty)
    x = transverse(n)
    basis = np.array([x, np.cross(n, x), n])
    origin = platform.mean(0)
    pairs = {}
    histogram = np.zeros(241, dtype=np.int64)
    for p in profiles:
        check()
        group = pairs.setdefault(float(p.angle_deg), {})
        if p.laser_id in group or p.laser_id not in LASERS:
            raise ValueError("圆柱标定有重复角度或通道错误")
        q = (np.asarray(p.points_mm) - origin) @ basis.T
        if not np.isfinite(q).all():
            raise ValueError("圆柱标定坐标无效")
        raised = q[(q[:, 2] >= 5) & (q[:, 2] <= 120)]
        histogram += np.bincount(np.rint(raised[:, 2] * 2).astype(int), minlength=len(histogram))
        ends = (p.ends - origin) @ basis.T if isinstance(p, ChordProfile) else None
        group[p.laser_id] = (raised, ends)
    if len(pairs) < 12 or not histogram.max():
        raise ValueError("需至少 12 组双路角度和清晰的圆柱顶面")
    top_z = np.argmax(histogram) / 2
    good = []
    for angle, group in sorted(pairs.items()):
        check()
        if len(group) != 2:
            continue
        try:
            center, radius = _center([group[k] for k in LASERS], top_z)
        except (ValueError, np.linalg.LinAlgError):
            continue
        good.append((angle, origin + center @ basis, radius))
    if len(good) < max(12, 0.8 * len(pairs)):
        raise ValueError(
            f"仅 {len(good)}/{len(pairs)} 个工位识别到双弦。请用平顶圆柱，偏心放置且覆盖转轴"
        )
    angles, centers, radii = map(np.asarray, zip(*good))
    # Robust harmonic residual filter before the nonlinear rotation fit.
    t = np.deg2rad(angles)
    design = np.c_[np.ones(len(t)), np.cos(t), np.sin(t)]
    accepted = np.abs(radii - np.median(radii)) < 0.7
    for _ in range(2):
        if accepted.sum() < max(12, 0.8 * len(pairs)):
            raise ValueError("圆柱半径或中心轨迹不稳定，检查固定和转动")
        prediction = design @ np.linalg.lstsq(design[accepted], centers[accepted], rcond=None)[0]
        accepted &= np.linalg.norm(centers - prediction, axis=1) < 0.7
    if accepted.sum() < max(12, 0.8 * len(pairs)):
        raise ValueError("偏心圆柱轨迹离群过多")
    angles = angles[accepted]
    centers = centers[accepted]
    axis = calibrate_axis(angles, centers, platform, toward_camera=True)
    check_axis(axis)
    return AxisFit(
        axis,
        angles,
        centers,
        platform,
        float(np.median(radii[accepted])),
        len(pairs) - len(angles),
    )
