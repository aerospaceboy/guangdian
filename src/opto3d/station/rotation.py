"""Independent optical rotation check using a rigid, asymmetric five-tag square.

The observations are angles of the moving target in images. Commanded pulses
and motor status are deliberately excluded from the pose estimator.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from opto3d.utils.atomic import write_json
from opto3d.utils.image_io import save_lossless_image

TAGS = {31: (-34, -34), 32: (34, -34), 33: (34, 34), 34: (-34, 34), 35: (0, 0)}
SIDE = 30.0
CARD = 116
ANGLES = (5, 15)
FINE_STEPS = (0.25, 0.5, 1.0)


def tag_dictionary():
    return cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)


def tag_bitmap(tag, pixels=480):
    return cv2.aruco.generateImageMarker(tag_dictionary(), tag, pixels)


def corners(tag):
    q = SIDE / 2
    xy = np.array([[-q, -q], [q, -q], [q, q], [-q, q]]) + TAGS[tag]
    return np.c_[xy, np.zeros(4)]


@dataclass
class Pose:
    rotation: np.ndarray
    origin: np.ndarray
    error_px: float
    counts: int
    marks: dict


class AngleCamera:
    def __init__(self, intrinsics):
        self.k = intrinsics
        params = cv2.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        params.cornerRefinementWinSize = 5
        params.cornerRefinementMaxIterations = 45
        params.cornerRefinementMinAccuracy = 0.01
        self.detector = cv2.aruco.ArucoDetector(tag_dictionary(), params)

    def detect(self, image):
        if image.shape[:2] != (self.k.image_height, self.k.image_width):
            raise ValueError("角度标靶图像与内参分辨率不符")
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        points, ids, _ = self.detector.detectMarkers(gray)
        seen = {}
        if ids is not None:
            for tag, pts in zip(ids.ravel(), points):
                tag = int(tag)
                if tag not in TAGS:
                    continue
                if tag in seen:
                    raise ValueError("画面中角度标记重号")
                seen[tag] = pts.reshape(4, 2).astype(float)
        if len(set(seen) - {35}) < 3:
            raise ValueError("至少需要三个外侧标记。检查角度标靶、照明和相机曝光")
        obj = np.vstack([corners(k) for k in seen])
        uv = np.vstack(list(seen.values()))
        ok, r, t = cv2.solvePnP(
            obj, uv, self.k.camera_matrix, self.k.dist_coeffs, flags=cv2.SOLVEPNP_ITERATIVE
        )
        if not ok or t[2, 0] <= 0:
            raise ValueError("角度标靶姿态不可用")
        projection = cv2.projectPoints(obj, r, t, self.k.camera_matrix, self.k.dist_coeffs)[
            0
        ].reshape(-1, 2)
        rmse = float(np.sqrt(np.mean(np.sum((projection - uv) ** 2, axis=1))))
        if not 0 <= rmse <= 0.8:
            raise ValueError(f"角度标靶重投影误差 {rmse:.2f} px 超限，请检查靶面和焦点")
        return Pose(cv2.Rodrigues(r)[0], t.ravel(), rmse, len(seen), seen)


def annotate(image, pose):
    out = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR) if image.ndim == 2 else image.copy()
    for k, coords in pose.marks.items():
        q = np.rint(coords).astype(np.int32)
        cv2.polylines(out, [q], True, (45, 224, 125), 2, cv2.LINE_AA)
        cv2.circle(out, tuple(q[0]), 4, (10, 155, 255), -1, cv2.LINE_AA)
        cv2.putText(
            out, str(k), tuple(q[0] - [0, 8]), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (26, 143, 92), 2
        )
    return out


def difference(first, second):
    """Signed in-plane rotation about the face normal pointing at the camera."""
    relative = first.rotation.T @ second.rotation
    if relative[2, 2] < np.cos(np.deg2rad(4)):
        raise ValueError("靶面倾角变化超过 4°，请检查固定或重新装夹")
    return float(
        np.rad2deg(np.arctan2(relative[0, 1] - relative[1, 0], relative[0, 0] + relative[1, 1]))
    )


def summary(rows, step, cycles, sign):
    fine = step in FINE_STEPS
    n = 8 if fine else int(360 / step)
    if len(rows) != 2 * cycles * n or sign not in (-1, 1):
        raise ValueError("回转观测不完整")
    err = np.array([q["error_deg"] for q in rows])
    if fine:
        err = err.reshape(cycles, 2, n).transpose(1, 0, 2)
        aligned = np.stack((err[0, :, :-1], err[1, :, :-1][:, ::-1]))
        closures = err[1, :, -1].reshape(1, cycles)
    else:
        err = err.reshape(2, cycles, n)
        aligned = np.roll(err, 1, axis=2)
        aligned[1] = aligned[1][:, (-np.arange(n)) % n]
        closures = np.array([q["lap_error_deg"] for q in rows]).reshape(2, cycles, n)[:, :, -1]
    # Align the 0..360 trajectory and compare the same nominal angle.
    repeat = np.ptp(aligned, axis=1)
    forward_reverse = aligned[0].mean(0) - aligned[1].mean(0)
    values = dict(
        test="short_return" if fine else "full_turn",
        step_deg=step,
        cycles_per_direction=cycles,
        command_rotation_sign=sign,
        stations=len(rows),
        closure_deg=closures.tolist(),
        peak_closure_deg=float(np.abs(closures).max()),
        peak_step_error_deg=max(abs(r["step_error_deg"]) for r in rows),
        peak_position_error_deg=float(np.abs(err).max()),
        position_rms_deg=float(np.sqrt(np.mean(err**2))),
        repeatability_range_deg=float(repeat.max()),
        directional_difference_deg=float(np.max(np.abs(forward_reverse))),
        peak_fit_px=max(r["reprojection_px"] for r in rows),
    )
    values["warnings"] = []
    for k, limit, label in (
        ("peak_closure_deg", 0.10 if fine else 0.20, "往返残差" if fine else "单圈闭合"),
        ("peak_step_error_deg", 0.08 if fine else 0.25, "步进偏差"),
        ("repeatability_range_deg", 0.20, "同向重复性"),
        ("directional_difference_deg", 0.30, "正反向差异"),
    ):
        if values[k] > limit:
            values["warnings"].append(f"{label}超过试用复核值 {limit:.2f}°")
    return values


def check_rotation(
    camera,
    ctl,
    calib,
    folder,
    *,
    step=15,
    cycles=2,
    progress=lambda *_: None,
    preview=lambda *_: None,
    simulation=False,
):
    """Measure forward and reverse turns. No laser, homing, auto-retry or forced return."""
    if isinstance(step, bool) or step not in ANGLES + FINE_STEPS or cycles not in (2, 3):
        raise ValueError("请选择可用的步距和重复次数")
    fine = step in FINE_STEPS
    lap_size = 8 if fine else int(360 / step)
    check = ctl.cancel.check
    check()
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    meta = {
        "synthetic": bool(simulation),
        "status": "incomplete",
        "step_deg": step,
        "cycles_per_direction": cycles,
        "method": "independent five-tag optical observation",
        "camera": camera.serial,
    }
    info = folder / "rotation.json"
    write_json(info, meta)
    temp = folder / "incomplete.csv"
    started = monotonic()
    detector = AngleCamera(calib)
    rows = []
    sign = None

    def observe():
        check()
        img = camera.frame().image_bgr
        first = detector.detect(img)
        check()
        frame = camera.frame().image_bgr
        pose = detector.detect(frame)
        if abs(difference(first, pose)) > 0.12:
            raise ValueError("连续双帧角度差超过 0.12°，台面未稳定")
        overlay = annotate(frame, pose)
        preview(overlay)
        return frame, pose

    try:
        img, initial = observe()
        save_lossless_image(img, folder / "start.png")
        prev = initial
        total = 2 * cycles * lap_size
        target = 0
        measured = 0.0
        with temp.open("x", encoding="utf-8-sig", newline="") as f:
            writer = None
            plan = [(sign, lap) for sign in (1, -1) for lap in range(1, cycles + 1)]
            if fine:
                plan.sort(key=lambda q: q[1])
            for direction, lap in plan:
                lap_zero = measured
                for i in range(1, lap_size + 1):
                    check()
                    ctl.jog(direction * step)
                    if not simulation:
                        ctl.cancel.event.wait(0.080)
                    check()
                    img, pose = observe()
                    delta = difference(prev, pose)
                    if sign is None:
                        sign = 1 if delta > 0 else -1
                    delta *= sign
                    if abs(delta - direction * step) > (
                        max(0.13, step * 0.4) if fine else max(1.0, step * 0.20)
                    ):
                        raise ValueError(
                            f"指令 {direction*step:+g}°，图像变化 {delta:+.3f}°。已停止，请检查打滑或堵转"
                        )
                    target += direction * step
                    # Relative rotations accumulate tiny tilt errors. Unwrap the
                    # observed absolute phase using the preceding observation.
                    phase = sign * difference(initial, pose)
                    measured = phase + 360 * round((measured + delta - phase) / 360)
                    row = dict(
                        direction=direction,
                        lap=lap,
                        index=i,
                        target_deg=target,
                        measured_deg=measured,
                        error_deg=measured - target,
                        step_error_deg=delta - direction * step,
                        lap_error_deg=measured - lap_zero - direction * step * i,
                        reprojection_px=pose.error_px,
                        markers=pose.counts,
                    )
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=list(row))
                        writer.writeheader()
                    writer.writerow(row)
                    f.flush()
                    rows.append(row)
                    if i == lap_size:
                        save_lossless_image(img, folder / f"lap_{direction:+d}_{lap}.png")
                    prev = pose
                    progress("rotation", len(rows), total)
        check()
        metrics = summary(rows, step, cycles, sign)
        meta.update(metrics, status="complete", elapsed_s=monotonic() - started)
        temp.replace(folder / "rotation.csv")
        write_json(info, meta)
        return meta
    except BaseException as exc:
        meta.update(status="interrupted", observed=len(rows), error=str(exc))
        write_json(info, meta)
        raise
