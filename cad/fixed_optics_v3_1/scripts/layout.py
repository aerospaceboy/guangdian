# -*- coding: utf-8 -*-
"""
Fixed Optics V3.1 (4.0mm Landscape Lens + 2020 Lightweight Frame + Symmetric Dual Lasers).
Coordinate system: Turntable top surface center = (0, 0, 0), +Y = front door, +Z = up, units = mm.
Pure NumPy geometry (no shapely dependency).
"""
from __future__ import annotations

import json
import math
import os
import sys
from math import atan2, cos, degrees, hypot, pi, radians, sin, sqrt
from pathlib import Path
import numpy as np

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "engine"))
os.chdir(R)

cfg = json.loads((R / "parameters.json").read_text(encoding="utf-8"))

spec: dict[str, dict] = {}
items: list[dict] = []


def add(k, title, mat, ops, pos=(0, 0, 0), g="drive", rx=0.0, rz=0.0, ry=0.0, extra=False):
    if k not in spec:
        spec[k] = dict(title=title, mat=mat, ops=ops)
    if not extra:
        place(k, pos, g, rx, rz, ry)


def place(k, pos=(0, 0, 0), g="drive", rx=0.0, rz=0.0, ry=0.0):
    items.append(dict(k=k, pos=[float(v) for v in pos], g=g, rx=float(rx), ry=float(ry), rz=float(rz)))


def box(w, d, h, z=0, x=0, y=0):
    return ("b", w, d, h, (x, y), z)


def cy(d, h, z=0, x=0, y=0):
    return ("c", d, h, (x, y), z)


def ring(d, i, h, z=0):
    return ("r", d, i, h, (0, 0), z)


def grid(xs, ys):
    return [(x, y) for x in xs for y in ys]


def circle(r, n, a=0):
    return [(r * cos(radians(a + 360 * i / n)), r * sin(radians(a + 360 * i / n))) for i in range(n)]


def drill(d, pts, z):
    return ("h", d, pts, z)


def slot(plane, off, coords, w):
    return ("s", plane, off, coords, w)


def facehole(plane, off, d, pts):
    return ("f", plane, off, pts, d)


def pocket(w, d, depth, x, y, z):
    return ("p", w, d, depth, (x, y), z)


def rotmat(a, axis):
    s, c = sin(radians(a)), cos(radians(a))
    return [
        np.array([[1, 0, 0], [0, c, -s], [0, s, c]]),
        np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]),
        np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]),
    ][axis]


def orient(M):
    return (
        degrees(atan2(M[2, 1], M[2, 2])),
        degrees(atan2(M[1, 0], M[0, 0])),
        degrees(atan2(-M[2, 0], hypot(M[2, 1], M[2, 2]))),
    )


def bolt_ops(d, L, head, hh):
    return [cy(d, L, -L), cy(head, hh)]


al = "Al"
p = "PLA"
st = "Steel"
ref = "Ref"

# ---------------------------------------------------------------------------
# 1. BELT & SPINDLE TRANSMISSION (motor along -Y at (0, -C))
# ---------------------------------------------------------------------------
D = cfg["table_d"]
shaft = cfg["shaft"]
P_belt = cfg["pitch"]
Z1 = cfg["teeth1"]
Z2 = cfg["teeth2"]
r_pul = P_belt * Z1 / (2 * pi)
u_pul = P_belt * Z2 / (2 * pi)


def beltlength(c):
    return 2 * sqrt(c * c - (u_pul - r_pul) ** 2) + pi * (u_pul + r_pul) + 2 * (u_pul - r_pul) * math.asin((u_pul - r_pul) / c)


lo, hi = 80.0, 170.0
for _ in range(60):
    mid = 0.5 * (lo + hi)
    if beltlength(mid) < cfg["belt"]:
        lo = mid
    else:
        hi = mid
C = round(mid, 5)  # 123.08445 mm

# Bearings (dual 6001: ID12 OD28 H8, 46mm center span: Z=-40..-32 and Z=-86..-78)
add("T01_Bearing", "6001 支承轴承包络", "Bearing", [ring(28, shaft, 8)], (0, 0, -40))
place("T01_Bearing", (0, 0, -86))

# Precision Ø12 stepped spindle (Z=-94..-5, shoulder Ø17 at Z=-32..-29)
add("T02_Spindle", "精磨主轴及定位轴肩", st, [cy(shaft, 89, -94), cy(17, 3, -32)], g="spin")

# Upper flange hub (Z=-14..-5)
add("T03_Hub", "上法兰盘", al, [ring(54, shaft, 5, -10), drill(4.4, circle(20, 4, 45), -4), ring(26, shaft, 4, -14)], g="spin")

# Lightened matte-black aluminum turntable Ø190×5 (pocketed underside ring between Ø64 and Ø136!)
add(
    "T04_Table",
    "轻量化哑光载物盘 Ø190×5",
    "BlackAl",
    [
        cy(D, 2.5, -2.5),
        ring(D, 138, 2.5, -5.0),
        cy(64, 2.5, -5.0),
        drill(4.4, circle(20, 4, 45), 1.0),
        ("fblind", "XY", 0.0, circle(20, 4, 45), 8.2, 2.5),
    ],
    g="spin",
)

# 72T driven pulley (Z=-27..-15, hub Z=-29..-27)
add("T05_Pulley", "72T 从动同步轮 节径包络", al, [ring(2 * u_pul, shaft, 12, -27), ring(24, shaft, 2, -29), ring(24, shaft, 1, -15)], g="spin")

# Lightened dual-bearing cartridge (Z=-109..-32, flange Z=-109..-98, outer Ø42, flange Ø74)
add(
    "T06_Seat",
    "轻量化双轴承座",
    al,
    [
        ring(42, 20, 66, -98),
        ("fblind", "XY", -32, [(0, 0)], 28, 8),
        ("fup", "XY", -98, [(0, 0)], 28, 20),
        ring(74, 34, 11, -109),
        drill(5.4, circle(29, 4, 45), -96),
    ],
    g="drive",
)
add("T07_Retainer", "轴承下压环", al, [ring(27.9, 20, 8, -94)])
add("T17_Collar", "主轴下限位夹环", st, [ring(19, shaft, 6)], (0, 0, -94), "spin")
for x, y in circle(20, 4, 45):
    add("S09_Table", "台面低头 M4×8", st, bolt_ops(4, 8, 7.6, 2.4), (x, y, -2.5), "spin")

# Home magnet on table underside (+Y front, R=78, under Ø190/138 rim at Z=-5) & Hall sensor on deck (-12.5)
add("T08_HomeMark", "下表面零位磁标", "Magnet", [cy(6, 3)], (0, 78, -8), "spin")
add("T09_Hall", "数字霍尔开关包络", "PCB", [box(16, 9, 3.5)], (0, 78, -11.95))
add(
    "T10_HallClip",
    "霍尔可调固定片",
    p,
    [box(44, 19, 3), pocket(16.5, 9.5, 2.5, 0, 0, 3), slot("XY", 3, [((-15, -3), (-15, 3)), ((15, -3), (15, 3))], 3.5)],
    (0, 78, -12.5),
)

# Motor sub-assembly built along +X at (C, 0), then rotated -90 deg around Z -> lands at (0, -C)!
motor_ops_items_start = len(items)
add(
    "T11_Emm42",
    "张大头 42 Emm_V5.0 机身暂定",
    "Motor",
    [
        box(42, 42, cfg["motor_L"], -32 - cfg["motor_L"]),
        cy(22, 2, -32),
        ("fblind", "XY", -32, grid([-15.5, 15.5], [-15.5, 15.5]), 3, 4),
        drill(5, [(0, 0)], -30),
    ],
    (C, 0, 0),
)
add(
    "T18_Driver",
    "Emm V5.0 尾板与侧插包络",
    "Driver",
    [box(44, 44, cfg["motor_driver"]), box(14, 20, 10, 4, 29)],
    (C, 0, -32 - cfg["motor_L"] - cfg["motor_driver"]),
)
add("T12_Axis", "电机轴参考", st, [cy(5, 17.5, -32)], (C, 0, 0))
add("T13_Pin", "16T 主动同步轮节径包络", al, [ring(2 * r_pul, 5, 12, -27), ring(13, 5, 3, -30)], (C, 0, 0))
add(
    "T14_Tension",
    "电机张紧桥板",
    al,
    [
        box(72, 64, 4),
        slot("XY", 4, [((-4, 0), (4, 0))], 22.6),
        slot("XY", 4, [((x - 4, y), (x + 4, y)) for x, y in grid([-15.5, 15.5], [-15.5, 15.5])], 3.6),
        drill(4.5, grid([-29, 29], [-25, 25]), 4),
    ],
    (C, 0, -32),
)
for x, y in grid([-29, 29], [-25, 25]):
    add("T15_Pillar", "桥板隔柱", al, [ring(10, 4.3, 77)], (C + x, y, -109))
add("T16_Belt", "3M 同步带外包络", "Belt", [("belt", u_pul, r_pul, C, 1.8, 9)], (0, 0, -24.7))
for x, y in grid([-15.5, 15.5], [-15.5, 15.5]):
    add("S12_Motor", "电机锁紧 M3×8", st, bolt_ops(3, 8, 5.5, 2.8), (C + x, y, -28), "bolt")

# Rotate entire motor/belt branch by -90 deg around Z so motor sits cleanly at (0, -C)!
for it in items[motor_ops_items_start:]:
    ox, oy = it["pos"][0], it["pos"][1]
    it["pos"][0], it["pos"][1] = float(oy), float(-ox)
    it["rz"] -= 90.0

# ---------------------------------------------------------------------------
# 2. OPTICAL LAYOUT (4.0mm Landscape Camera at (0,-168,290), Symmetric Dual Lasers at ±55 deg)
# ---------------------------------------------------------------------------
def xy_local(p0, az, lx, ly):
    a = radians(az)
    return (float(p0[0] + lx * cos(a) - ly * sin(a)), float(p0[1] + lx * sin(a) + ly * cos(a)))


def pos_local(p0, az, lx, ly, z):
    return (*xy_local(p0, az, lx, ly), float(z))


cam_aim = np.array(cfg["camera_aim"], float)
las_aim = np.array(cfg["laser_aim"], float)
layout: dict[str, tuple[list[float], float, float, int]] = {}
# side_sign: +1 means 2020 post at local +post_X; -1 means mirrored at local -post_X
for name, side_sign in [("camera", +1), ("A", -1), ("B", +1)]:
    v = np.array(cfg[name], float)
    aim = cam_aim if name == "camera" else las_aim
    yaw = degrees(atan2(v[0], -v[1]))
    pitch = cfg["camera_pitch"] if name == "camera" else cfg.get("laser_pitch", degrees(atan2(v[2] - aim[2], hypot(v[0], v[1]))))
    layout[name] = (v.tolist(), yaw, pitch, side_sign)

# ---------------------------------------------------------------------------
# 3. LIGHTWEIGHT FRAME (340 x 364 x 448 mm): 2020 Posts + Lightened Al Plates + Top Brace
# ---------------------------------------------------------------------------
W_box, D_box = cfg["frame_xyz"][0], cfg["frame_xyz"][1]  # 340, 364
mx, my = cfg["box_center_xy"]  # 0, -56
W_plate, D_plate = W_box - 2.0, D_box - 2.0  # 338, 362
xx, yy = cfg["post_X"], cfg["post_Y"]  # 50.3, -12.0
post_w = cfg["post_size"]  # 20.0

def rect_poly(center, az, w, d):
    return [xy_local(center, az, x, y) for x, y in [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]]


post_centers = []
post_anchors = []
deck_ops = [
    box(W_plate, D_plate, 1.5, -14.0, mx, my),
    drill(35, [(0, 0)], -11),
    drill(3.4, [(-15, 78), (15, 78)], -11),
    drill(3.5, circle(102, 4, 45), -11),
    drill(18, [(135, -195)], -11),
]
for name, (v, az, pitch, sgn) in layout.items():
    mc = xy_local(v, az, sgn * xx, yy)
    post_centers.append(mc)
    post_anchors.append(mc)
    deck_ops.append(("polycut", -11, rect_poly(mc, az, post_w + 1.4, post_w + 1.4)))

# Lightening cutouts on deck (clear of all 3 posts and wiring boot)
deck_cutouts = [(-115, -172, 52), (115, -135, 42), (-125, 78, 38), (125, 78, 38)]
for cx, cy_c, cd in deck_cutouts:
    deck_ops.append(drill(cd, [(cx, cy_c)], -11))

corners = grid([mx - W_plate / 2 + 12, mx + W_plate / 2 - 12], [my - D_plate / 2 + 12, my + D_plate / 2 - 12])
deck_ops.append(drill(4.5, corners, -11))

# Base plate (3mm Al, Z=-112..-109) with structural weight-relief holes
motor_pillars_xy = [(y, -C - x) for x, y in grid([-29, 29], [-25, 25])]  # rotated -90 deg!
stm_xy = (-100.0, -172.0)
base_ops = [
    box(W_plate, D_plate, 3.0, -112.0, mx, my),
    drill(5.5, post_anchors + corners + circle(29, 4, 45), -107),
    drill(4.5, motor_pillars_xy, -107),
    drill(18, [(135, -195)], -107),
    drill(4.4, [(stm_xy[0] + dx, stm_xy[1] + dy) for dx, dy in grid([-55, 55], [-29, 29])], -107),
    # Structured lightening holes in low-stress zones (completely clear of posts, motor & STM32)
    drill(56, [(-105, 58), (105, 58)], -107),
    drill(46, [(98, -125)], -107),
    drill(38, [(-92, -102)], -107),
]
add("A01_Base", "轻量化镂空铝底板 338×378×3", al, base_ops, g="frame")
add("A02_Deck", "轻量化传动盖板 338×378×1.5", al, deck_ops, g="frame")

# Top triangular closed tie brace (pure-NumPy offset triangle connecting all 3 2020 posts at Z=322..325!)
def offset_triangle_poly(pts_xy, delta):
    """Outward (delta>0) or inward (delta<0) mitered polygon offset for CCW triangle."""
    arr = np.array(pts_xy, dtype=float)
    # Ensure CCW order
    area = 0.5 * sum(arr[i, 0] * arr[(i + 1) % 3, 1] - arr[(i + 1) % 3, 0] * arr[i, 1] for i in range(3))
    if area < 0:
        arr = arr[::-1]
    out_pts = []
    for i in range(3):
        p_prev = arr[(i - 1) % 3]
        p_curr = arr[i]
        p_next = arr[(i + 1) % 3]
        e1 = p_curr - p_prev; e1 /= np.linalg.norm(e1)
        e2 = p_next - p_curr; e2 /= np.linalg.norm(e2)
        # Outward normals for CCW polygon: (ey, -ex)
        n1 = np.array([e1[1], -e1[0]])
        n2 = np.array([e2[1], -e2[0]])
        # Line1: x . n1 = (p_curr + delta*n1) . n1
        # Line2: x . n2 = (p_curr + delta*n2) . n2
        A_m = np.vstack([n1, n2])
        b_v = np.array([np.dot(p_curr, n1) + delta, np.dot(p_curr, n2) + delta])
        v_off = np.linalg.solve(A_m, b_v)
        # Clip extreme miter if delta > 0
        if delta > 0:
            v_rel = v_off - p_curr
            if np.linalg.norm(v_rel) > 1.8 * delta:
                # Chamfer vertex into 2 points!
                mid_n = (n1 + n2); mid_n /= np.linalg.norm(mid_n)
                c1 = p_curr + delta * n1 + 0.55 * delta * e1
                c2 = p_curr + delta * n2 - 0.55 * delta * e2
                out_pts.append((round(float(c1[0]), 4), round(float(c1[1]), 4)))
                out_pts.append((round(float(c2[0]), 4), round(float(c2[1]), 4)))
                continue
        out_pts.append((round(float(v_off[0]), 4), round(float(v_off[1]), 4)))
    return out_pts


outer_tri = offset_triangle_poly(post_centers, +16.0)
inner_tri = offset_triangle_poly(post_centers, -14.0)
add(
    "A06_Brace",
    "顶部三角闭合拉板 3mm",
    al,
    [("poly", "XY", 351.0, outer_tri, 3.0), ("polycut", 355.0, inner_tri), drill(5.5, post_anchors, 355.0)],
    g="frame",
)

# 4 corner deck standoffs (Z=-109..-14, L=95mm)
for x, y in corners:
    add("A03_Standoff", "防护隔板支柱", al, [ring(12, 4.5, 95.0)], (x, y, -109.0), "frame")

# Anti-pinch ring on deck (Z=-12.5..-2.5, ID=193 around Ø190 table -> 1.5mm safe radial gap)
add("A04_Lip", "防夹环 侧隙1.5", p, [ring(214, 193, 3), ring(202, 193, 10), drill(3.4, circle(102, 4, 45), 4)], (0, 0, -12.5), "frame")

# 3x 2020 Standard Aluminum Extrusion Posts (20x20x460 mm, Z=-109..+351)
L_post = 460.0
post2020_ops = [box(20, 20, L_post)]
for sign in (-1, 1):
    # X-face T-slots (6mm opening, 5.3mm inner depth vs ±4.4mm width -> solid corner webs!)
    c_x = [(11, -3), (7.6, -3), (7.6, -4.4), (5.3, -4.4), (5.3, 4.4), (7.6, 4.4), (7.6, 3), (11, 3)]
    post2020_ops.append(("polycut", L_post + 1, [(sign * x, y) for x, y in c_x]))
    # Y-face T-slots
    c_y = [(-3, 11), (-3, 7.6), (-4.4, 7.6), (-4.4, 5.3), (4.4, 5.3), (4.4, 7.6), (3, 7.6), (3, 11)]
    post2020_ops.append(("polycut", L_post + 1, [(x, sign * y) for x, y in c_y]))
post2020_ops.append(drill(4.3, [(0, 0)], L_post + 1))

for name, (v, az, pitch, sgn) in layout.items():
    add("A05_2020", f"2020 欧标铝型材 L{int(L_post)}", al, post2020_ops, pos_local(v, az, sgn * xx, yy, -109.0), "frame", 0, az)
    # Bottom & top M5×16 end-tap bolts
    add("S11_Anchor", "型材底端 M5×16", st, bolt_ops(4.2, 16, 8.5, 4), pos_local(v, az, sgn * xx, yy, -112.0), "bolt", 180, az)
    add("S13_Top", "型材顶端 M5×16", st, bolt_ops(4.2, 16, 8.5, 4), pos_local(v, az, sgn * xx, yy, 354.0), "bolt", 0, az)

# Conservative maximum rotating target envelope Ø169.706 × 120 mm
add("X01_Sweep", "最大旋转包络 Ø169.706 高120", "Test", [cy(cfg["target_d"], cfg["target_h"])], g="envelope")

# ---------------------------------------------------------------------------
# 4. OPTICAL MOUNTS (ALL PLA): 2020 Dual-Ear Fork (R & L) + Landscape Camera Cage + Split Laser Clamps
# ---------------------------------------------------------------------------
def make_fork_ops(sgn: int):
    """Dual-ear gusseted fork attaching to 2020 extrusion at X = sgn * 50.3, Y = -21."""
    fops = [box(66.6, 28, 7, -42, 0, -14)]
    for s in (-1, 1):
        fops.append(box(8, 58, 66, -35, s * 29.3, -2))
        fops.append(("poly", "XZ", -27, [(s * 14, -35), (s * 25.5, -35), (s * 25.5, -23)], 6))
    # Side mounting pad contacting 2020 post face at X = sgn * 40.3 (Y in [-31, -11], clear of pivot washer at Y=0!)
    fops.append(box(7.0, 20, 60, -30, sgn * 36.8, -21))
    # Pivot M4 through-hole + lock arc slot (radius=22, angles 18..76 deg -> covers pitch 14..72 deg!)
    fops.append(facehole("YZ", 42, 4.5, [(0, 0)]))
    fops.append(("arc", "YZ", 42, (0, 0), 22, 18, 76, 4.6))
    # 2x M5 micro-adjust slots onto 2020 T-slot (Y=-21, Z=-18 & +18), cut cleanly through cheek + side pad!
    slot_x = 41.0 if sgn > 0 else -25.0
    fops.append(("s2", "YZ", slot_x, [((-26, -18), (-16, -18)), ((-26, 18), (-16, 18))], 5.5, 16.0))
    return fops


fork_R_ops = make_fork_ops(+1)
fork_L_ops = make_fork_ops(-1)

# Brass M4 insert pockets on both sides of mounted cradles (pivot at Z=0, lock at Z=+22)
ins_ops = [("fblind", "YZ", 25.1, [(0, 0), (0, 22)], 5.7, 8.3), ("fup", "YZ", -25.1, [(0, 0), (0, 22)], 5.7, 8.3)]

# Landscape Camera Cage (P01_CamCage): MV-CS016-10UC body 29×30×29 sits upright, 2x M3×8 from BOTTOM plate (6mm thick -> 2mm safe engagement!)
cam_b = cfg["body"]  # [29, 30, 29]
hy = cam_b[1] / 2.0 - cfg["camera_hole_edge"]  # 12.75 mm forward of center
hx = cfg["camera_hole_pitch"] / 2.0            # ±10.0 mm
cam_cage_ops = [
    box(50.0, 30.0, 6.0, -20.5),          # bottom 6mm mounting plate (Z=-20.5..-14.5)
    box(10.25, 30.0, 44.0, -14.5, 19.875),
    box(10.25, 30.0, 44.0, -14.5, -19.875),
    # 2x M3 through-holes + counterbore from bottom (-20.5 upward) into camera bottom M3 holes!
    drill(3.4, [(-hx, hy), (hx, hy)], -13.0),
    ("fup", "XY", -20.5, [(-hx, hy), (hx, hy)], 6.2, 2.2),
] + ins_ops

# Split Laser Collar + Jaw (with ±12/±24 deg roll index notches on outer collar rim!)
L_las = cfg["laser_l"]
bore_las = cfg["laser_d"] + 0.20  # 12.20 mm FDM-friendly split clamp bore
cpt_las = grid([-10, 10], [-7, 7])
collar_ops = [
    box(50, 26, 11.6, 0.4),
    box(10, 26, 39, -10, -20),
    box(10, 26, 39, -10, 20),
    facehole("XZ", 14, bore_las, [(0, 0)]),
    ("fup", "XY", 0.35, cpt_las, 4.3, 9),
] + ins_ops
jaw_ops = [box(29, 26, 10.6, -11), facehole("XZ", 14, bore_las, [(0, 0)]), drill(3.4, cpt_las, 1)]

for name, (v, az, pitch, sgn) in layout.items():
    fk_key = "P03_Fork2020_R" if sgn > 0 else "P03_Fork2020_L"
    fk_title = "2020双耳带筋俯仰叉(右挂)" if sgn > 0 else "2020双耳带筋俯仰叉(左挂)"
    add(fk_key, fk_title, p, fork_R_ops if sgn > 0 else fork_L_ops, v, "optic", 0, az)

    Q = rotmat(az, 2) @ rotmat(-pitch, 0)

    def wpt(x, y, z):
        return (np.array(v) + Q @ np.array([x, y, z])).tolist()

    def mounted(k, label, mat, ops):
        add(k, label, mat, ops, v, "optic", -pitch, az)

    if name == "camera":
        mounted("P01_CamCage", "横装双侧相机架(4mm镜头)", p, cam_cage_ops)
        mounted(
            "O01_Camera",
            "MV-CS016-10UC 机身(横装)",
            ref,
            [box(*cam_b, -cam_b[2] / 2), ("fup", "XY", -14.5, [(-hx, hy), (hx, hy)], 3, 3)],
        )
        # Tentative parameterized 4.0mm 10MP 1/1.8" lens placeholder (stepped neck + main barrel + front flare)
        mounted(
            "O02_Lens4mm",
            "现有4mm 10MP镜头包络(待卡尺复核)",
            "Glass",
            [
                ("bossC", "XZ", 15.0, (0, 0), 28.0, 14.0),
                ("bossC", "XZ", 29.0, (0, 0), 36.0, 32.0),
                ("bossC", "XZ", 61.0, (0, 0), cfg["lens_d"], 10.0),
            ],
        )
        # Right-angle USB3.0 plug placeholder behind camera body
        mounted("O03_USB", "USB3 弯头28mm占位", ref, [box(18, cfg["usb_plug_len"], 11, -5.5, 0, -15 - cfg["usb_plug_len"] / 2), box(12, 12, 14, -7, 12, -15 - cfg["usb_plug_len"] + 6)])
        # 2x M3x8 low-head screws from bottom of cage into camera bottom M3 holes (6mm plate -> 2mm engagement!)
        for sx in (-hx, hx):
            add("S01_M3_8", "相机底锁 M3×8", st, bolt_ops(3, 8, 5.5, 2.0), wpt(sx, hy, -20.5), "bolt", 180 - pitch, az)
    else:
        mounted("P02_LaserCollar", "激光分体上夹(带滚转基准)", p, collar_ops)
        mounted("P02_LaserJaw", "激光分体下压块", p, jaw_ops)
        mounted("O04_Laser", "650nm 一字线模组 Ø12×40", "Laser", [("bossC", "XZ", -L_las / 2, (0, 0), cfg["laser_d"], L_las)])
        mounted("O05_Wire", "激光尾线护套", ref, [("bossC", "XZ", -L_las / 2 - 18, (0, 0), 6, 18)])
        for lx, ly in cpt_las:
            add("S02_Clamp", "激光压块 M3×18", st, bolt_ops(3, 18, 5.5, 3), wpt(lx, ly, -11), "bolt", 180 - pitch, az)
            add("S03_Bush", "M3 铜嵌件", "Brass", [ring(4.2, 3.1, 8)], wpt(lx, ly, 0.45), "bolt", -pitch, az)

    # 2x M5×18.5 bolts + 2020 T-nuts (seated cleanly at X=sgn*43.85 inside [42.7,45.0] T-slot cavity!)
    for dz in (-18, 18):
        add("S04_Slide", "滑槽螺栓 M5×18", st, bolt_ops(5, 18.0, 8.5, 4.0), pos_local(v, az, sgn * 25.3, -21.0, v[2] + dz), "bolt", 0, az, -sgn * 90)
        add("S10_Tnut", "2020 槽螺母 M5", st, [box(2.0, 8.2, 10.0, -5.0, 0, 0), facehole("YZ", 2, 5, [(0, 0)])], pos_local(v, az, sgn * 43.85, -21.0, v[2] + dz), "bolt", 0, az)

    # 4x M4×16 pivot & pitch-lock bolts + washers + brass inserts
    for s in (-1, 1):
        for dh in (0, 22):
            add("S05_Pivot", "枢轴锁紧 M4×16", st, bolt_ops(4, 16, 8, 4), wpt(34.3 * s, 0, dh), "bolt", 0, az, s * 90)
            add("S08_Washer", "M4 垫片", st, [ring(9, 4.4, 1)], wpt(33.3 * s, 0, dh), "bolt", 0, az, s * 90)
            add("S06_Insert", "M4 铜嵌件占位", "Brass", [ring(5.6, 4, 7.8)], wpt(17.2 * s, 0, dh), "bolt", 0, az, s * 90)

# ---------------------------------------------------------------------------
# 5. ELECTRONICS & WIRING (STM32 tray, light-tight baffle, post cable clips)
# ---------------------------------------------------------------------------
add("E03_STM32", "STM32 控制板占位", "PCB", [box(100, 72, 18)], (stm_xy[0], stm_xy[1], -98.0), "electric")
tray_ops = [box(124, 98, 4), pocket(104, 76, 2, 0, 0, 4), slot("XY", 4, [((x, y - 8), (x, y + 8)) for x, y in grid([-55, 55], [-29, 29])], 4.4)]
for x, y in grid([-43, 43], [-29, 29]):
    tray_ops.append(cy(9, 9, 2, x, y))
tray_ops.append(drill(3.3, grid([-43, 43], [-29, 29]), 12))
add("P10_Control", "控制板可拆PLA支架", p, tray_ops, (stm_xy[0], stm_xy[1], -109.0), "electric")

add("E04_Boot", "不透光双层穿线胶套", "Seal", [ring(17.8, 10, 4)], (135, -195, -113.0), "electric")
place("E04_Boot", (135, -195, -14.0), "electric")
add("E05_Baffle", "错位走线遮光盒", p, [box(50, 58, 36), pocket(43, 51, 33, 0, 0, 36), ("rect", "XZ", 30, -8, 8, 10, 24)], (135, -195, -50.0), "electric")

# Cable tie clips on outside of 2020 posts
clip_ops = [box(6, 18, 20, 0, 3), box(10, 14, 4, 0, 10.5), box(10, 14, 4, 16, 10.5), facehole("YZ", 7, 5.4, [(0, 10)])]
for name, (v, az, pitch, sgn) in layout.items():
    add("P11_Clip", "2020线缆扎带夹", p, clip_ops, pos_local(v, az, sgn * (xx + 10.0), yy, 110.0), "electric", 0, az if sgn > 0 else az + 180)

# ---------------------------------------------------------------------------
# 6. OPAQUE LASER-SAFE ENCLOSURE (0.8mm Matte-Black Al, 340×380×477 mm)
# ---------------------------------------------------------------------------
H_side = 470.2  # Z = -112.0 to +358.2
t_sh = 0.8
for sx in (-1, 1):
    add("G01_Side", "侧面消光铝遮光板 0.8mm", "Shade", [("boss", "YZ", -t_sh / 2, -D_plate / 2, D_plate / 2, 0, H_side, t_sh)], (mx + sx * (W_plate / 2 + t_sh / 2), my, -112.0), "cover")
add("G02_Rear", "背面消光铝板 0.8mm", "Shade", [("boss", "XZ", -t_sh / 2, -W_box / 2, W_box / 2, 0, H_side, t_sh)], (mx, my - D_plate / 2 - t_sh / 2, -112.0), "cover")
add("G03_Door", "前快拆消光遮光门 0.8mm", "Door", [("boss", "XZ", -t_sh / 2, -W_box / 2, W_box / 2, 0, H_side, t_sh)], (mx, my + D_plate / 2 + t_sh / 2, -112.0), "cover")
add("G04_Roof", "消光铝顶盖 0.8mm", "Shade", [box(W_box, D_box, t_sh)], (mx, my, 358.2), "cover")

for sx in (-1, 1):
    for sy in (-1, 1):
        az_c = {(1, 1): 0, (-1, 1): 90, (-1, -1): 180, (1, -1): 270}[(sx, sy)]
        add("G05_Return", "折边遮光护角", "Shade", [("boss", "XZ", -1, -13, 0, 0, 370.0, 1), ("boss", "YZ", -1, -13, 0, 0, 370.0, 1)], (mx + sx * (W_plate / 2), my + sy * (D_plate / 2), -12.0), "cover", 0, az_c)
        add("G06_Foot", "防滑减振脚垫", "Seal", [cy(26, 6)], (mx + sx * (W_plate / 2 - 24), my + sy * (D_plate / 2 - 24), -118.0), "frame")
        add("P12_Corner", "顶罩内角连接块", p, [box(18, 18, 12), drill(3.4, [(0, 0)], 12), facehole("YZ", 10, 3.3, [(0, 4)])], (mx + sx * (W_plate / 2 - 11), my + sy * (D_plate / 2 - 11), 346.0), "cover", 0, az_c)

# Door safety interlock (upper front-right corner, completely clear of turntable & R=85 envelope!)
add("G07_Interlock", "门联锁强制断开开关", "Switch", [box(24, 18, 40)], (126, 102, 175), "cover")
add("G08_Key", "门联锁触发舌", "Ins", [box(14, 14, 14)], (126, 118, 188), "cover")
add("G09_Support", "联锁固定PLA角座", p, [box(16, 26, 46), box(24, 6, 46, 0, -20, -10)], (146, 97, 172), "cover")
for lx in (-105, 105):
    for lz in (-65, 225):
        add("G10_Latch", "快拆门压扣", "Switch", [box(22, 12, 26)], (lx, 118, lz), "cover")

# ---------------------------------------------------------------------------
# 7. STANDALONE PHYSICAL TEST SPECIMENS (NOT in main machine assembly -> extra=True)
# ---------------------------------------------------------------------------
# X02_HoleSlotGauge: Ø80×120 extreme B-class test block (Ø15×5 center hole, Ø15×5 ecc-20 hole, 15×15×5 ecc-20 slot, step cut)
add(
    "X02_HoleSlotGauge",
    "极限孔槽实物校验试块 Ø80×120",
    p,
    [
        cy(80, 120, 0),
        ("fblind", "XY", 120, [(0, 0), (20, 0)], 15.0, 5.0),
        pocket(15.0, 15.0, 5.0, -20.0, 0.0, 120.0),
        pocket(20.0, 15.0, 5.0, 0.0, 22.0, 120.0),
    ],
    extra=True,
)

# X03_FreeformStepTest: Multi-tier stepped dome / peak-valley calibration specimen (Ø90×100, printable without supports)
add(
    "X03_FreeformTest",
    "多台阶双峰谷校验试块 Ø90×100",
    p,
    [
        cy(90, 45, 0),
        cy(64, 20, 45, 0, 0),
        cy(32, 35, 65, -18, 0),
        cy(28, 30, 65, 18, 0),
        ("fblind", "XY", 65, [(0, 0)], 18.0, 8.0),
    ],
    extra=True,
)

