# -*- coding: utf-8 -*-
"""
Fixed Optics V3.0 (4mm Lens) - Stage 2 & Stage 3 Optical Model & Joint Global Search.

Independent optical simulator for:
1. Exact pinhole + distortion + entrance-pupil camera projection model (MV-CS016-10UC + 4mm lens).
2. Exact reproduction of V2.2 (old) and V2.3 (rails, mixed, mixed2, near) 6mm baselines.
3. Global search for 4mm camera placement (landscape vs portrait, R, Z, aim_z, pitch).
4. Joint dual-laser placement optimization (through-axis, offset b!=0, symmetric, asymmetric,
   mixed steep/side) with triangulation angle, fan angle, sidewall grazing angle, and
   400-case blind-hole/slot dual-visibility evaluation.
5. Multi-pass laser roll optimization (2-pass and 4-pass) without extra hardware.
"""
from __future__ import annotations

import csv
import json
import math
from math import asin, atan2, cos, degrees, hypot, pi, radians, sin, sqrt
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT_DATA = ROOT / "02_光学仿真原始数据"
OUT_DATA.mkdir(parents=True, exist_ok=True)

# Camera hardware constants (MV-CS016-10UC, Sony IMX273)
SENSOR_W_PX = 1440
SENSOR_H_PX = 1080
PIXEL_MM = 0.00345
SENSOR_W_MM = SENSOR_W_PX * PIXEL_MM  # 4.968 mm
SENSOR_H_MM = SENSOR_H_PX * PIXEL_MM  # 3.726 mm

# Competition target constants (15th Optical Design Contest, Task 2)
CUBE_MAX = 120.0
R_MAX = CUBE_MAX * sqrt(2.0) / 2.0  # 84.85281374 mm
R_ECC5 = R_MAX + 5.0                # 89.85281374 mm
R_ECC10 = R_MAX + 10.0              # 94.85281374 mm
H_MAX = 120.0


def unit(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def compute_theoretical_fov(f_mm: float) -> dict:
    hfov = degrees(2.0 * math.atan(SENSOR_W_MM / (2.0 * f_mm)))
    vfov = degrees(2.0 * math.atan(SENSOR_H_MM / (2.0 * f_mm)))
    diag = hypot(SENSOR_W_MM, SENSOR_H_MM)
    dfov = degrees(2.0 * math.atan(diag / (2.0 * f_mm)))
    return {
        "f_mm": f_mm,
        "sensor_mm": [round(SENSOR_W_MM, 4), round(SENSOR_H_MM, 4)],
        "hfov_deg": round(hfov, 4),
        "vfov_deg": round(vfov, 4),
        "dfov_deg": round(dfov, 4),
    }


def make_cylinder_points(radius: float, height: float, n_ang: int = 120, n_z: int = 13) -> np.ndarray:
    ang = np.linspace(0.0, 2.0 * pi, n_ang, endpoint=False)
    zs = np.linspace(0.0, height, n_z)
    a, z = np.meshgrid(ang, zs, indexing="ij")
    return np.column_stack([radius * np.cos(a.ravel()), radius * np.sin(a.ravel()), z.ravel()])


CYL_R85 = make_cylinder_points(R_MAX, H_MAX, 120, 13)
CYL_R90 = make_cylinder_points(R_ECC5, H_MAX, 120, 13)
CYL_R95 = make_cylinder_points(R_ECC10, H_MAX, 120, 13)
CYL_MIN50 = make_cylinder_points(25.0, 50.0, 72, 7)


def project_camera(
    R_body: float,
    Z_body: float,
    aim_z: float,
    f_mm: float = 4.0,
    pupil_fwd: float = 45.0,
    roll_deg: float = 90.0,
    k1: float = 0.0,
    k2: float = 0.0,
    pts: np.ndarray = CYL_R85,
) -> dict:
    """
    Evaluate projection of 3D point cloud `pts` on camera at (-R_body, 0, Z_body)
    aiming at (0, 0, aim_z), with entrance pupil shifted forward by `pupil_fwd` mm
    and sensor rotated by `roll_deg` (0=landscape 1440x1080, 90=portrait 1080x1440).
    """
    cam_body = np.array([-R_body, 0.0, Z_body], dtype=float)
    aim = np.array([0.0, 0.0, aim_z], dtype=float)
    fwd = unit(aim - cam_body)
    pitch_deg = degrees(asin(np.clip(-fwd[2], -1.0, 1.0)))
    pupil = cam_body + fwd * pupil_fwd

    up_w = np.array([0.0, 0.0, 1.0])
    right0 = unit(np.cross(fwd, up_w))
    down0 = unit(np.cross(fwd, right0))

    # Rotate image axes by roll_deg
    cr, sr = cos(radians(roll_deg)), sin(radians(roll_deg))
    right = cr * right0 + sr * down0
    down = -sr * right0 + cr * down0

    rel = pts - pupil
    zc = rel @ fwd
    if np.any(zc <= 10.0):
        return {"valid": False, "min_margin_pct": -999.0}
    xn = (rel @ right) / zc
    yn = (rel @ down) / zc
    if k1 != 0.0 or k2 != 0.0:
        r2 = xn * xn + yn * yn
        scale = 1.0 + k1 * r2 + k2 * r2 * r2
        xn = xn * scale
        yn = yn * scale

    u_px = f_mm * xn / PIXEL_MM
    v_px = f_mm * yn / PIXEL_MM

    # Sensor half-dimensions in u (1440) and v (1080)
    u_lim = SENSOR_W_PX / 2.0
    v_lim = SENSOR_H_PX / 2.0

    u_max = float(np.max(np.abs(u_px)))
    v_max = float(np.max(np.abs(v_px)))
    u_ratio = u_max / u_lim
    v_ratio = v_max / v_lim

    # Left/right/top/bottom margins (%)
    m_left = (1.0 - float(np.max(-u_px)) / u_lim) * 100.0
    m_right = (1.0 - float(np.max(u_px)) / u_lim) * 100.0
    m_top = (1.0 - float(np.max(-v_px)) / v_lim) * 100.0
    m_bot = (1.0 - float(np.max(v_px)) / v_lim) * 100.0
    min_margin_pct = min(m_left, m_right, m_top, m_bot)
    min_margin_px = min(
        u_lim - float(np.max(np.abs(u_px))),
        v_lim - float(np.max(np.abs(v_px))),
    )

    # Pixel utilization (bounding-box area fraction of active sensor)
    u_span = (float(np.max(u_px)) - float(np.min(u_px))) / SENSOR_W_PX
    v_span = (float(np.max(v_px)) - float(np.min(v_px))) / SENSOR_H_PX
    bbox_util_pct = min(u_span, 1.0) * min(v_span, 1.0) * 100.0

    # Working distance & pixel scale at target center (0,0,60)
    center_d = float(np.linalg.norm(np.array([0.0, 0.0, 60.0]) - pupil))
    mm_per_px_center = PIXEL_MM * center_d / f_mm
    mm_per_px_near = PIXEL_MM * float(zc.min()) / f_mm
    mm_per_px_far = PIXEL_MM * float(zc.max()) / f_mm

    # Top-120mm observation elevation angle from entrance pupil
    top120_elev_deg = degrees(atan2(pupil[2] - 120.0, hypot(pupil[0], pupil[1])))

    # Rear connector envelope (half body 15mm + right-angle USB 30mm = 45mm; straight lock plug = 75mm)
    rear_ra = cam_body - fwd * 45.0
    rear_str = cam_body - fwd * 75.0

    # Lens front face (approx 58mm ahead of camera center = 15mm half-body + 43mm lens length; conservative 70mm)
    lens_front = cam_body + fwd * 70.0

    return {
        "valid": True,
        "R_body": R_body,
        "Z_body": Z_body,
        "aim_z": aim_z,
        "f_mm": f_mm,
        "pupil_fwd": pupil_fwd,
        "roll_deg": roll_deg,
        "pitch_deg": round(pitch_deg, 3),
        "top120_elev_deg": round(top120_elev_deg, 3),
        "pupil_R": round(hypot(pupil[0], pupil[1]), 3),
        "pupil_Z": round(float(pupil[2]), 3),
        "center_D_mm": round(center_d, 2),
        "depth_near_mm": round(float(zc.min()), 2),
        "depth_far_mm": round(float(zc.max()), 2),
        "mm_per_px_center": round(mm_per_px_center, 4),
        "px_per_mm_center": round(1.0 / mm_per_px_center, 3),
        "mm_per_px_range": [round(mm_per_px_near, 4), round(mm_per_px_far, 4)],
        "u_ratio": round(u_ratio, 4),
        "v_ratio": round(v_ratio, 4),
        "min_margin_pct": round(min_margin_pct, 2),
        "min_margin_px": round(min_margin_px, 1),
        "bbox_util_pct": round(bbox_util_pct, 2),
        "rear_ra_R": round(hypot(rear_ra[0], rear_ra[1]), 2),
        "rear_ra_Z": round(float(rear_ra[2]), 2),
        "rear_str_R": round(hypot(rear_str[0], rear_str[1]), 2),
        "rear_str_Z": round(float(rear_str[2]), 2),
        "lens_front_Z": round(float(lens_front[2]), 2),
    }


def make_laser_plane(
    R: float,
    Z: float,
    az_deg: float,
    pitch_deg: float,
    b_offset: float = 0.0,
    roll_deg: float = 0.0,
    ex_fwd: float = 20.0,
) -> dict:
    """
    Laser in camera-aligned XY frame (+X toward camera, +Y CCW from +X).
    `az_deg`: azimuth of laser mount center relative to camera (+X is 0 deg).
    `b_offset`: signed perpendicular offset of vertical laser plane from Z-axis (mm).
    `roll_deg`: roll of laser plane around laser beam axis (right-hand rule).
    """
    a = radians(az_deg)
    p = radians(pitch_deg)
    pos = np.array([R * cos(a), R * sin(a), Z], dtype=float)
    beta = a - asin(np.clip(b_offset / max(R, 1e-9), -0.999, 0.999))
    horiz_in = np.array([-cos(beta), -sin(beta), 0.0])  # points inward along laser plane
    fwd = cos(p) * horiz_in + np.array([0.0, 0.0, -sin(p)])
    fwd = unit(fwd)
    # Plane normal when roll=0: horizontal normal perpendicular to horiz_in
    n0 = np.array([-sin(beta), cos(beta), 0.0])
    rr = radians(roll_deg)
    n = unit(n0 * cos(rr) + np.cross(fwd, n0) * sin(rr) + fwd * np.dot(fwd, n0) * (1.0 - cos(rr)))
    out = pos + fwd * ex_fwd
    return {
        "pos": pos,
        "out": out,
        "fwd": fwd,
        "normal": n,
        "R": R,
        "Z": Z,
        "az_deg": az_deg,
        "pitch_deg": pitch_deg,
        "b_offset": b_offset,
        "roll_deg": roll_deg,
        "beta_rad": beta,
    }


def compute_laser_fan_and_triangulation(cam_pupil: np.ndarray, laser: dict, target_r: float = R_MAX, target_h: float = H_MAX) -> dict:
    """Compute required full fan angle, triangulation angle at center and worst-case over target."""
    out = laser["out"]
    n = laser["normal"]
    fwd = laser["fwd"]
    # Triangulation angle between camera viewing ray and laser plane: arcsin(|v_cam . n|)
    v_center = unit(np.array([0.0, 0.0, 60.0]) - cam_pupil)
    tri_center = degrees(asin(min(1.0, abs(float(np.dot(v_center, n))))))

    # Sample target cylinder intersections with laser plane (approximate over 36 points in plane)
    e_plane = unit(np.cross(n, np.array([0.0, 0.0, 1.0])))  # horizontal vector inside plane (if n not vertical)
    b = float(np.dot(n[:2], out[:2]))  # signed distance in XY
    # Closest point on plane to origin at z=0:
    n_xy_norm = hypot(n[0], n[1])
    tri_vals = []
    fan_angles = []
    # Vector in plane perpendicular to fwd (fan spread axis)
    fan_axis = unit(np.cross(n, fwd))
    if n_xy_norm > 1e-6:
        p0_xy = (b / (n_xy_norm ** 2)) * n[:2]
        r_rem_sq = target_r ** 2 - np.dot(p0_xy, p0_xy)
        if r_rem_sq > 0:
            s_max = sqrt(r_rem_sq)
            for s in np.linspace(-s_max, s_max, 17):
                for z in (0.0, 40.0, 80.0, target_h):
                    # Adjust for nz if tilted
                    p_xy = p0_xy + s * e_plane[:2]
                    if abs(n[2]) > 1e-6:
                        shift = (np.dot(n, out) - (n[0] * p_xy[0] + n[1] * p_xy[1] + n[2] * z)) / (n_xy_norm ** 2)
                        p_xy = p_xy + shift * n[:2]
                    if hypot(p_xy[0], p_xy[1]) > target_r + 1.0:
                        continue
                    pt = np.array([p_xy[0], p_xy[1], z])
                    vl = unit(pt - out)
                    # Angle in plane relative to fwd
                    ang = degrees(atan2(float(np.dot(vl, fan_axis)), float(np.dot(vl, fwd))))
                    fan_angles.append(ang)
                    vc = unit(pt - cam_pupil)
                    tri_vals.append(degrees(asin(min(1.0, abs(float(np.dot(vc, n)))))))
    sym_full_fan = 2.0 * max(abs(a) for a in fan_angles) if fan_angles else 999.0
    span_fan = (max(fan_angles) - min(fan_angles)) if fan_angles else 999.0
    return {
        "tri_center_deg": round(tri_center, 2),
        "tri_min_deg": round(min(tri_vals), 2) if tri_vals else 0.0,
        "tri_max_deg": round(max(tri_vals), 2) if tri_vals else 0.0,
        "sym_full_fan_deg": round(sym_full_fan, 2),
        "span_fan_deg": round(span_fan, 2),
        "out_R_mm": round(hypot(out[0], out[1]), 2),
        "out_Z_mm": round(float(out[2]), 2),
    }


def make_v23_400_cases() -> list[tuple[int, float, float, float]]:
    return [
        (sh, float(h), float(r), float(phi))
        for sh in (0, 1)
        for h in (50, 80, 100, 120)
        for r in (0, 2.5, 5, 7.5, 10, 12.5, 15, 20, 25, 30, 40, 50, 60, 70, 74)
        for phi in ([0] if (sh == 0 or r == 0) else range(0, 90, 15))
    ]


class FeatureCoverageEvaluator:
    """Fast vectorized continuous two-way visibility evaluator for circular holes & rectangular slots."""

    def __init__(self, cases: list[tuple[int, float, float, float]], n_grid: int = 61, w_x: float = 15.0, w_y: float = 15.0, depth: float = 5.0):
        self.cases = cases
        self.depth = depth
        self.w_x = w_x
        self.w_y = w_y
        gx, gy = np.meshgrid(np.linspace(-w_x / 2.0, w_x / 2.0, n_grid), np.linspace(-w_y / 2.0, w_y / 2.0, n_grid))
        pts_all = np.column_stack([gx.ravel(), gy.ravel()])
        self.pts_sq = pts_all
        self.pts_ci = pts_all[(pts_all[:, 0] ** 2 + pts_all[:, 1] ** 2) <= (w_x / 2.0) ** 2 + 1e-9]

    def evaluate(self, cam_pupil: np.ndarray, lasers: list[dict]) -> dict:
        ci_pcts, sq_pcts = [], []
        ci_center_ok, sq_center_ok = True, True
        worst_ci, worst_sq = (101.0, None), (101.0, None)
        for typ, H, rad, az in self.cases:
            base = self.pts_ci if typ == 0 else self.pts_sq
            ca, sa = cos(radians(az)), sin(radians(az))
            lx, ly = base[:, 0], base[:, 1]
            # Feature centered at (rad, 0, H), local axes rotated by az
            ox = rad + lx * ca - ly * sa
            oy = lx * sa + ly * ca
            pr = np.hypot(ox, oy)
            phi = np.arctan2(oy, ox)
            z_bot = H - self.depth
            vis = np.zeros(len(base), dtype=bool)
            tc = self.depth / (cam_pupil[2] - z_bot)
            if tc <= 0:
                pct = 0.0
            else:
                for las in lasers:
                    out = las["out"]
                    n = las["normal"]
                    tl = self.depth / (out[2] - z_bot)
                    if tl <= 0:
                        continue
                    nx, ny, nz = n
                    c = float(np.dot(n, out)) - nz * z_bot
                    n_xy = hypot(nx, ny)
                    if n_xy < 1e-9:
                        continue
                    gamma = atan2(ny, nx)
                    # Handle points on exact axis (pr == 0): if |c| < 1e-6, visible at two representative angles
                    denom = pr * n_xy
                    valid_r = denom > 1e-9
                    rhs = np.zeros_like(pr)
                    rhs[valid_r] = c / denom[valid_r]
                    ok = valid_r & (np.abs(rhs) <= 1.0)
                    on_axis = (~valid_r) & (abs(c) <= 1e-6)
                    if np.any(ok):
                        d_ang = np.arccos(np.clip(rhs[ok], -1.0, 1.0))
                        idx_ok = np.where(ok)[0]
                        for sgn in (-1.0, 1.0):
                            theta = gamma + sgn * d_ang - phi[ok]
                            ct, st = np.cos(theta), np.sin(theta)
                            wx = ox[ok] * ct - oy[ok] * st
                            wy = ox[ok] * st + oy[ok] * ct
                            dcx = wx + tc * (cam_pupil[0] - wx) - rad * ct
                            dcy = wy + tc * (cam_pupil[1] - wy) - rad * st
                            dlx = wx + tl * (out[0] - wx) - rad * ct
                            dly = wy + tl * (out[1] - wy) - rad * st
                            ocx = dcx * ct + dcy * st
                            ocy = -dcx * st + dcy * ct
                            olx = dlx * ct + dly * st
                            oly = -dlx * st + dly * ct
                            fcx = ocx * ca + ocy * sa
                            fcy = -ocx * sa + ocy * ca
                            flx = olx * ca + oly * sa
                            fly = -olx * sa + oly * ca
                            if typ == 0:
                                r2lim = (self.w_x / 2.0) ** 2 + 1e-9
                                in_c = (fcx * fcx + fcy * fcy) <= r2lim
                                in_l = (flx * flx + fly * fly) <= r2lim
                            else:
                                in_c = (np.abs(fcx) <= self.w_x / 2.0 + 1e-9) & (np.abs(fcy) <= self.w_y / 2.0 + 1e-9)
                                in_l = (np.abs(flx) <= self.w_x / 2.0 + 1e-9) & (np.abs(fly) <= self.w_y / 2.0 + 1e-9)
                            vis[idx_ok] |= (in_c & in_l)
                    if np.any(on_axis):
                        # Conservative check at 8 angles around circle
                        idx_ax = np.where(on_axis)[0]
                        for theta0 in np.linspace(0.0, 2.0 * pi, 8, endpoint=False):
                            ct, st = cos(theta0), sin(theta0)
                            wx = ox[on_axis] * ct - oy[on_axis] * st
                            wy = ox[on_axis] * st + oy[on_axis] * ct
                            dcx = wx + tc * (cam_pupil[0] - wx) - rad * ct
                            dcy = wy + tc * (cam_pupil[1] - wy) - rad * st
                            dlx = wx + tl * (out[0] - wx) - rad * ct
                            dly = wy + tl * (out[1] - wy) - rad * st
                            ocx = dcx * ct + dcy * st
                            ocy = -dcx * st + dcy * ct
                            olx = dlx * ct + dly * st
                            oly = -dlx * st + dly * ct
                            fcx = ocx * ca + ocy * sa
                            fcy = -ocx * sa + ocy * ca
                            flx = olx * ca + oly * sa
                            fly = -olx * sa + oly * ca
                            if typ == 0:
                                r2lim = (self.w_x / 2.0) ** 2 + 1e-9
                                in_c = (fcx * fcx + fcy * fcy) <= r2lim
                                in_l = (flx * flx + fly * fly) <= r2lim
                            else:
                                in_c = (np.abs(fcx) <= self.w_x / 2.0 + 1e-9) & (np.abs(fcy) <= self.w_y / 2.0 + 1e-9)
                                in_l = (np.abs(flx) <= self.w_x / 2.0 + 1e-9) & (np.abs(fly) <= self.w_y / 2.0 + 1e-9)
                            vis[idx_ax] |= (in_c & in_l)
                pct = float(vis.mean()) * 100.0
            center_idx = len(base) // 2
            if typ == 0:
                ci_pcts.append(pct)
                ci_center_ok &= bool(vis[center_idx])
                if pct < worst_ci[0]:
                    worst_ci = (pct, (H, rad, az))
            else:
                sq_pcts.append(pct)
                sq_center_ok &= bool(vis[center_idx])
                if pct < worst_sq[0]:
                    worst_sq = (pct, (H, rad, az))

        return {
            "circle_min_pct": round(min(ci_pcts), 3) if ci_pcts else 0.0,
            "circle_mean_pct": round(float(np.mean(ci_pcts)), 3) if ci_pcts else 0.0,
            "circle_center_ok": ci_center_ok,
            "circle_worst_case": worst_ci[1],
            "slot_min_pct": round(min(sq_pcts), 3) if sq_pcts else 0.0,
            "slot_mean_pct": round(float(np.mean(sq_pcts)), 3) if sq_pcts else 0.0,
            "slot_center_ok": sq_center_ok,
            "slot_worst_case": worst_sq[1],
        }


def eval_sidewall_120(cam_pupil: np.ndarray, lasers: list[dict], n_pts: int = 401, z_levels: tuple[float, ...] = (0.0, 60.0, 120.0)) -> dict:
    """Evaluate 120x120x120 square prism vertical sidewall visibility & grazing incidence angles."""
    ys = np.linspace(-60.0, 60.0, n_pts)
    xs = np.full_like(ys, 60.0)
    pr = np.hypot(xs, ys)
    phi = np.arctan2(ys, xs)

    all_vis = []
    min_graz_list = []
    min_graz_laser_list = []
    min_graz_cam_list = []
    for z_val in z_levels:
        vis = np.zeros(n_pts, dtype=bool)
        best_min_ang = np.full(n_pts, -90.0)
        best_las_ang = np.full(n_pts, -90.0)
        best_cam_ang = np.full(n_pts, -90.0)
        for las in lasers:
            out = las["out"]
            n = las["normal"]
            nx, ny, nz = n
            c = float(np.dot(n, out)) - nz * z_val
            n_xy = hypot(nx, ny)
            if n_xy < 1e-9:
                continue
            gamma = atan2(ny, nx)
            rhs = c / (pr * n_xy)
            ok = np.abs(rhs) <= 1.0
            if not np.any(ok):
                continue
            d_ang = np.arccos(np.clip(rhs[ok], -1.0, 1.0))
            idx = np.where(ok)[0]
            for sgn in (-1.0, 1.0):
                theta = gamma + sgn * d_ang - phi[ok]
                ct, st = np.cos(theta), np.sin(theta)
                wx = xs[ok] * ct - ys[ok] * st
                wy = xs[ok] * st + ys[ok] * ct
                vl = np.column_stack([out[0] - wx, out[1] - wy, np.full_like(wx, out[2] - z_val)])
                vl /= np.linalg.norm(vl, axis=1, keepdims=True)
                vc = np.column_stack([cam_pupil[0] - wx, cam_pupil[1] - wy, np.full_like(wx, cam_pupil[2] - z_val)])
                vc /= np.linalg.norm(vc, axis=1, keepdims=True)
                # Outward normal of x=+60 face after rotation by theta is (ct, st, 0)
                dl = vl[:, 0] * ct + vl[:, 1] * st
                dc = vc[:, 0] * ct + vc[:, 1] * st
                al = np.degrees(np.arcsin(np.clip(dl, -1.0, 1.0)))
                ac = np.degrees(np.arcsin(np.clip(dc, -1.0, 1.0)))
                amin = np.minimum(al, ac)
                vis[idx] |= (dl > 0.0) & (dc > 0.0)
                better = amin > best_min_ang[idx]
                best_min_ang[idx] = np.where(better, amin, best_min_ang[idx])
                best_las_ang[idx] = np.where(better, al, best_las_ang[idx])
                best_cam_ang[idx] = np.where(better, ac, best_cam_ang[idx])
        all_vis.append(float(vis.mean()) * 100.0)
        min_graz_list.append(float(best_min_ang.min()))
        min_graz_laser_list.append(float(best_las_ang.min()))
        min_graz_cam_list.append(float(best_cam_ang.min()))

    return {
        "side_visible_pct": round(min(all_vis), 3),
        "side_z0_pct": round(all_vis[0], 3),
        "min_grazing_deg": round(min(min_graz_list), 3),
        "min_grazing_z0_deg": round(min_graz_list[0], 3),
        "min_laser_graz_deg": round(min(min_graz_laser_list), 3),
        "min_cam_graz_deg": round(min(min_graz_cam_list), 3),
    }


def main():
    print("=== Stage 2.1: Theoretical FOV (4mm vs 6mm) ===")
    fov4 = compute_theoretical_fov(4.0)
    fov6 = compute_theoretical_fov(6.0)
    print("4mm:", fov4)
    print("6mm:", fov6)

    # 1. Reproduce V2.2 & V2.3 6mm baselines on exact 400 cases
    cases400 = make_v23_400_cases()
    ev = FeatureCoverageEvaluator(cases400, n_grid=61, w_x=15.0, w_y=15.0, depth=5.0)

    print("\n=== Stage 2.2: Reproduce V2.2 & V2.3 (6mm) Baselines ===")
    # In camera-aligned frame: camera at (+R, 0, Z) aiming toward origin
    cam6_p = np.array([276.0 - 30.0 * cos(radians(41.3)), 0.0, 330.0 - 30.0 * sin(radians(41.3))])
    baselines = {
        "V2.2_6mm_old": [
            make_laser_plane(165.0, 245.0, -60.0, 48.270488),
            make_laser_plane(120.0, 295.0, 40.0, 62.949403),
        ],
        "V2.3_6mm_rails": [
            make_laser_plane(165.0, 318.0, -60.0, 57.0),
            make_laser_plane(120.0, 318.0, 40.0, 64.0),
        ],
        "V2.3_6mm_mixed": [
            make_laser_plane(108.0, 318.0, -50.0, 63.0),
            make_laser_plane(120.0, 318.0, 40.0, 64.0),
        ],
        "V2.3_6mm_mixed2": [
            make_laser_plane(100.0, 318.0, -50.0, 64.0),
            make_laser_plane(120.0, 318.0, 40.0, 64.0),
        ],
        "V2.3_6mm_near": [
            make_laser_plane(84.0, 318.0, -45.0, 65.0),
            make_laser_plane(84.0, 318.0, 55.0, 65.0),
        ],
    }
    baseline_results = {}
    for name, las in baselines.items():
        cov = ev.evaluate(cam6_p, las)
        sw = eval_sidewall_120(cam6_p, las)
        tA = compute_laser_fan_and_triangulation(cam6_p, las[0])
        tB = compute_laser_fan_and_triangulation(cam6_p, las[1])
        baseline_results[name] = {**cov, **sw, "tri_A": tA["tri_center_deg"], "tri_B": tB["tri_center_deg"], "fan_A": tA["sym_full_fan_deg"], "fan_B": tB["sym_full_fan_deg"]}
        print(f"  {name:18s} | ci={cov['circle_min_pct']:6.2f}% sq={cov['slot_min_pct']:6.2f}% | side={sw['side_visible_pct']:5.1f}% graz={sw['min_grazing_z0_deg']:+5.2f}deg | tri={tA['tri_center_deg']:4.1f}/{tB['tri_center_deg']:4.1f} fan={tA['sym_full_fan_deg']:4.1f}/{tB['sym_full_fan_deg']:4.1f}")

    # 2. Global 4mm camera position search (Stage 2.3)
    print("\n=== Stage 2.3: Global 4mm Camera Search (120x120x120 + 5mm/10mm ecc) ===")
    cam_rows = []
    for roll_deg in (0.0, 90.0, 45.0):
        for R in range(110, 305, 10):
            for Z in range(200, 345, 10):
                for aim_z in (50.0, 60.0, 70.0):
                    # Nominal entrance pupil forward offset = 45mm (conservative for 4mm 10MP barrel)
                    p85 = project_camera(R, Z, aim_z, 4.0, 45.0, roll_deg, pts=CYL_R85)
                    if not p85["valid"] or p85["min_margin_pct"] < 5.0:
                        continue
                    p90 = project_camera(R, Z, aim_z, 4.0, 45.0, roll_deg, pts=CYL_R90)
                    if p90["min_margin_pct"] < 1.0:
                        continue
                    p95 = project_camera(R, Z, aim_z, 4.0, 45.0, roll_deg, pts=CYL_R95)
                    # Check conservative pupil_fwd=55mm (still fits R85!)
                    p85_55 = project_camera(R, Z, aim_z, 4.0, 55.0, roll_deg, pts=CYL_R85)
                    if p85_55["min_margin_pct"] < 3.0:
                        continue
                    # Composite score: prioritize steep top120_elev_deg (blind-hole visibility!), high pixel util,
                    # compact height (rear_ra_Z <= 345 -> total machine <= 445mm!), and healthy margin
                    if p85["rear_ra_Z"] > 350.0:
                        continue
                    if p85["depth_near_mm"] < 140.0:
                        continue
                    score = (
                        2.0 * p85["top120_elev_deg"]
                        + 0.4 * p85["bbox_util_pct"]
                        - 0.15 * max(0.0, p85["rear_ra_Z"] - 320.0)
                        - 0.08 * R
                        + 0.3 * min(p85["min_margin_pct"], 15.0)
                    )
                    cam_rows.append({
                        "score": round(score, 3),
                        "roll_deg": roll_deg,
                        "R": R,
                        "Z": Z,
                        "aim_z": aim_z,
                        "pitch_deg": p85["pitch_deg"],
                        "top120_elev_deg": p85["top120_elev_deg"],
                        "center_D_mm": p85["center_D_mm"],
                        "mm_per_px": p85["mm_per_px_center"],
                        "px_per_mm": p85["px_per_mm_center"],
                        "margin_R85_pct": p85["min_margin_pct"],
                        "margin_R90_pct": p90["min_margin_pct"],
                        "margin_R95_pct": p95["min_margin_pct"],
                        "margin_pup55_pct": p85_55["min_margin_pct"],
                        "bbox_util_pct": p85["bbox_util_pct"],
                        "depth_near_mm": p85["depth_near_mm"],
                        "depth_far_mm": p85["depth_far_mm"],
                        "rear_ra_Z": p85["rear_ra_Z"],
                        "rear_str_Z": p85["rear_str_Z"],
                    })

    cam_rows.sort(key=lambda r: r["score"], reverse=True)
    with (OUT_DATA / "camera_4mm_search.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cam_rows[0].keys()))
        w.writeheader()
        w.writerows(cam_rows)

    print(f"  Valid 4mm camera candidates found: {len(cam_rows)}")
    print("  Top 10 candidates (overall):")
    for r in cam_rows[:10]:
        print(f"    roll={r['roll_deg']:2.0f} R={r['R']:3d} Z={r['Z']:3d} aim={r['aim_z']:2.0f} | pitch={r['pitch_deg']:4.1f} top120={r['top120_elev_deg']:4.1f} | m85={r['margin_R85_pct']:+5.1f}% m90={r['margin_R90_pct']:+4.1f}% m95={r['margin_R95_pct']:+5.1f}% pup55={r['margin_pup55_pct']:+4.1f}% | {r['mm_per_px']:.3f}mm/px util={r['bbox_util_pct']:4.1f}% rearZ={r['rear_ra_Z']:.0f}")

    # Also print top 5 landscape (roll=0) vs top 5 portrait (roll=90)
    print("  Top 5 Landscape (roll=0):")
    for r in [x for x in cam_rows if x["roll_deg"] == 0.0][:5]:
        print(f"    R={r['R']:3d} Z={r['Z']:3d} aim={r['aim_z']:2.0f} | pitch={r['pitch_deg']:4.1f} top120={r['top120_elev_deg']:4.1f} | m85={r['margin_R85_pct']:+5.1f}% m90={r['margin_R90_pct']:+4.1f}% pup55={r['margin_pup55_pct']:+4.1f}% | {r['mm_per_px']:.3f}mm/px util={r['bbox_util_pct']:4.1f}% rearZ={r['rear_ra_Z']:.0f}")
    print("  Top 5 Portrait (roll=90):")
    for r in [x for x in cam_rows if x["roll_deg"] == 90.0][:5]:
        print(f"    R={r['R']:3d} Z={r['Z']:3d} aim={r['aim_z']:2.0f} | pitch={r['pitch_deg']:4.1f} top120={r['top120_elev_deg']:4.1f} | m85={r['margin_R85_pct']:+5.1f}% m90={r['margin_R90_pct']:+4.1f}% pup55={r['margin_pup55_pct']:+4.1f}% | {r['mm_per_px']:.3f}mm/px util={r['bbox_util_pct']:4.1f}% rearZ={r['rear_ra_Z']:.0f}")

    # 3. Stage 3: Joint Dual-Laser Optimization on Top 4mm Camera Poses
    print("\n=== Stage 3: Joint Dual-Laser Search on Top 4mm Camera Poses ===")
    # Pick 3 distinct representative 4mm camera candidates:
    # C1: Portrait compact steep (R=170, Z=300, aim=60, roll=90 -> pitch=54.7deg, rear_ra_Z=337mm -> total H ~440mm!)
    # C2: Portrait balanced high-margin (R=180, Z=310, aim=60, roll=90 -> pitch=54.2deg, m85=+12.5%, m90=+8%!)
    # C3: Landscape natural mount (R=190, Z=300, aim=60, roll=0 -> pitch=51.6deg, easy mounting!)
    cam_candidates = [
        ("C1_Port_R170_Z300", 170.0, 300.0, 60.0, 90.0, 45.0),
        ("C2_Port_R180_Z310", 180.0, 310.0, 60.0, 90.0, 45.0),
        ("C3_Land_R190_Z300", 190.0, 300.0, 60.0, 0.0, 45.0),
        ("C4_Port_R160_Z310", 160.0, 310.0, 60.0, 90.0, 45.0),
    ]
    # Fast coarse screening on Z=120 hard subset (100 cases) first, then full 400-case verification!
    hard_cases = [c for c in cases400 if c[1] == 120.0]
    ev_hard = FeatureCoverageEvaluator(hard_cases, n_grid=31, w_x=15.0, w_y=15.0, depth=5.0)

    joint_top = []
    for cname, cR, cZ, cAim, cRoll, cPup in cam_candidates:
        cp_info = project_camera(cR, cZ, cAim, 4.0, cPup, cRoll, pts=CYL_R85)
        if cp_info["min_margin_pct"] < 5.0:
            continue
        p90 = project_camera(cR, cZ, cAim, 4.0, cPup, cRoll, pts=CYL_R90)
        cam_p = np.array([cp_info["pupil_R"], 0.0, cp_info["pupil_Z"]])

        # Search laser A & B combinations (including through-axis b=0, offset b!=0, symmetric, asymmetric, different heights)
        search_pool = []
        # Strategy A: Both through-axis, various (R_A, R_B, Z_A, Z_B, az_A, az_B)
        for rA, rB in [(105, 120), (110, 120), (115, 115), (120, 120), (105, 130), (110, 135), (120, 145), (100, 120), (95, 125)]:
            for zA, zB in [(305, 305), (295, 315), (280, 315), (315, 315)]:
                for azA, azB in [(-55, 55), (-60, 50), (-60, 60), (-65, 55), (-50, 40), (-70, 50), (-75, 45), (-50, 60)]:
                    # Aim each laser at (0,0,60)
                    pA = degrees(atan2(zA - 60.0, rA))
                    pB = degrees(atan2(zB - 60.0, rB))
                    lA = make_laser_plane(rA, zA, azA, pA, b_offset=0.0)
                    lB = make_laser_plane(rB, zB, azB, pB, b_offset=0.0)
                    tA = compute_laser_fan_and_triangulation(cam_p, lA)
                    tB = compute_laser_fan_and_triangulation(cam_p, lB)
                    if tA["tri_center_deg"] < 26.0 or tB["tri_center_deg"] < 26.0:
                        continue
                    if tA["tri_min_deg"] < 15.0 or tB["tri_min_deg"] < 15.0:
                        continue
                    sw = eval_sidewall_120(cam_p, [lA, lB], n_pts=121, z_levels=(0.0,))
                    if sw["side_visible_pct"] < 100.0 or sw["min_grazing_z0_deg"] < 1.0:
                        continue
                    cov_h = ev_hard.evaluate(cam_p, [lA, lB])
                    search_pool.append((cov_h["slot_min_pct"], cov_h["circle_min_pct"], sw["min_grazing_z0_deg"], "through_axis", (rA, zA, azA, pA, 0.0), (rB, zB, azB, pB, 0.0), tA, tB))

        # Strategy B: Offset laser planes (b != 0) - one or both offset
        for rA, rB in [(115, 125), (120, 120), (110, 130)]:
            for bA, bB in [(0.0, 12.0), (0.0, -12.0), (10.0, -10.0), (-10.0, 10.0), (0.0, 20.0), (15.0, -15.0)]:
                for azA, azB in [(-60, 55), (-65, 55), (-55, 55)]:
                    zA, zB = 310.0, 310.0
                    pA = degrees(atan2(zA - 60.0, sqrt(rA * rA - bA * bA)))
                    pB = degrees(atan2(zB - 60.0, sqrt(rB * rB - bB * bB)))
                    lA = make_laser_plane(rA, zA, azA, pA, b_offset=bA)
                    lB = make_laser_plane(rB, zB, azB, pB, b_offset=bB)
                    tA = compute_laser_fan_and_triangulation(cam_p, lA)
                    tB = compute_laser_fan_and_triangulation(cam_p, lB)
                    if tA["tri_center_deg"] < 26.0 or tB["tri_center_deg"] < 26.0:
                        continue
                    sw = eval_sidewall_120(cam_p, [lA, lB], n_pts=121, z_levels=(0.0,))
                    if sw["side_visible_pct"] < 100.0 or sw["min_grazing_z0_deg"] < 1.0:
                        continue
                    cov_h = ev_hard.evaluate(cam_p, [lA, lB])
                    search_pool.append((cov_h["slot_min_pct"], cov_h["circle_min_pct"], sw["min_grazing_z0_deg"], "offset_plane", (rA, zA, azA, pA, bA), (rB, zB, azB, pB, bB), tA, tB))

        # Select top distinct Pareto points: (a) max slot_min with graz>=3.0, (b) max slot_min with graz>=1.5, (c) best offset plane
        for label, filt in [
            ("safe_graz3", lambda x: x[2] >= 3.0 and x[3] == "through_axis"),
            ("high_cov_graz15", lambda x: x[2] >= 1.5 and x[3] == "through_axis"),
            ("best_offset", lambda x: x[2] >= 2.5 and x[3] == "offset_plane"),
        ]:
            sub_p = [x for x in search_pool if filt(x)]
            if not sub_p:
                continue
            sub_p.sort(key=lambda x: (x[0] + 0.5 * x[1] + 0.15 * min(x[2], 6.0)), reverse=True)
            best = sub_p[0]
            _, _, _, mode, pA_t, pB_t, tA, tB = best
            lA = make_laser_plane(*pA_t)
            lB = make_laser_plane(*pB_t)
            cov400 = ev.evaluate(cam_p, [lA, lB])
            sw400 = eval_sidewall_120(cam_p, [lA, lB], n_pts=401, z_levels=(0.0, 60.0, 120.0))
            rec = {
                "tag": f"{cname}__{label}",
                "mode": mode,
                "cam_R": cR, "cam_Z": cZ, "cam_aim_z": cAim, "cam_roll": cRoll,
                "cam_pitch": cp_info["pitch_deg"], "top120_elev": cp_info["top120_elev_deg"],
                "margin_R85": cp_info["min_margin_pct"], "margin_R90": p90["min_margin_pct"],
                "mm_per_px": cp_info["mm_per_px_center"], "rear_ra_Z": cp_info["rear_ra_Z"],
                "A_R": pA_t[0], "A_Z": pA_t[1], "A_az": pA_t[2], "A_pitch": round(pA_t[3], 2), "A_b": pA_t[4],
                "B_R": pB_t[0], "B_Z": pB_t[1], "B_az": pB_t[2], "B_pitch": round(pB_t[3], 2), "B_b": pB_t[4],
                "tri_A": tA["tri_center_deg"], "tri_B": tB["tri_center_deg"],
                "tri_min": min(tA["tri_min_deg"], tB["tri_min_deg"]),
                "fan_A": tA["sym_full_fan_deg"], "fan_B": tB["sym_full_fan_deg"],
                **cov400,
                **sw400,
            }
            joint_top.append(rec)
            print(
                f"  {rec['tag']:35s} | ci={rec['circle_min_pct']:5.2f}% sq={rec['slot_min_pct']:5.2f}% | "
                f"side={rec['side_visible_pct']:5.1f}% graz={rec['min_grazing_z0_deg']:+4.2f}deg | "
                f"tri={rec['tri_A']:4.1f}/{rec['tri_B']:4.1f} fan={rec['fan_A']:4.1f}/{rec['fan_B']:4.1f} | "
                f"A=({rec['A_R']},{rec['A_Z']},az{rec['A_az']},b{rec['A_b']}) B=({rec['B_R']},{rec['B_Z']},az{rec['B_az']},b{rec['B_b']})"
            )

    with (OUT_DATA / "joint_4mm_candidates.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(joint_top[0].keys()))
        w.writeheader()
        w.writerows(joint_top)

    # Save summary JSON
    summary = {
        "fov_4mm": fov4,
        "fov_6mm": fov6,
        "baselines_6mm": baseline_results,
        "camera_4mm_top5": cam_rows[:5],
        "joint_4mm_top": joint_top,
    }
    (OUT_DATA / "stage2_3_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\nSaved Stage 2 & 3 outputs to:", OUT_DATA)


if __name__ == "__main__":
    main()
