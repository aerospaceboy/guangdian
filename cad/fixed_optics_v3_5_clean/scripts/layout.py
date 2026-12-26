# -*- coding: utf-8 -*-
"""
Fixed optics V3.5. Assembly, fastener and access revision.
- Optical layout UNCHANGED: 4.0mm Landscape Camera (0, -200, 315) pitch=51.892 deg +
  100% Symmetric 90-deg Orthogonal Dual Lasers R=116/116 Z=326 pitch=66.438 deg (grazing +3.04 deg >= 3 deg).
- ZERO custom CNC metal parts: Base (4 staggered tiles), Deck (4 tiles), Top Brace (2 bolted halves),
  Turntable Ø190×5, Upper Hub, Dual-6001 Bearing Cartridge, Retainer, Motor Tension Bridge, 8 Pillars/Standoffs,
  and 16 Split Enclosure Channels are ALL 3D-printed PLA+/PETG fitting a 256×256mm Bambu build plate!
- Standard purchased parts retained: 3× 2020 extrusions, dual S6001-2Z bearings +
  Ø12 ground shaft + 16T/72T 3M pulleys/belt, 0.5 mm Al sheets requiring separate leakage tests, fasteners.
- Bonus backup printable 2020 half-post (A05_2020_PrintHalf, Ø8.4 core for M8 rod/carbon tube) exported as extra.
Coordinate system: Turntable top surface center = (0, 0, 0), +Y = front door, +Z = up, units = mm.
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


def bolt_ops(d, L, head, hh):
    return [cy(d, L, -L), cy(head, hh)]


al = "Al"
p = "PLA"
st = "Steel"
ref = "Ref"

# ---------------------------------------------------------------------------
# 1. ZERO-CNC BELT & SPINDLE TRANSMISSION (46mm bearing span preserved, PLA cartridge/table/bridge!)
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

# Dual stock S6001-2Z bearings: Z=-42..-34 and Z=-88..-80 (exact 46.0 mm center-to-center span preserved!)
add("T01_Bearing", "S6001-2Z 标准深沟球轴承", "Bearing", [ring(28, shaft, 8)], (0, 0, -42.0))
place("T01_Bearing", (0, 0, -88.0))

# Real purchased GCr15 Ø12×100mm shaft (Z=-105..-5; end bores use nominal thread envelope)
add("T02_Spindle", "GCr15 Ø12×100 双头 M8 内牙光轴", st, [cy(shaft, 100.0, -105.0), ("fblind","XY",-5,[(0,0)],8,12), ("fup","XY",-105,[(0,0)],8,12)], g="spin")

# 3D-Printed reinforced PLA upper flange hub (Z=-14..-5)
add(
    "T03_Hub",
    "开缝抱紧法兰 Ø12.10 / M4侧锁 / M8端压定位沉台",
    p,
    [
        ring(54, 12.10, 5, -10), ring(24, 12.10, 4, -14),
        # Twin ears extend to the lower face. Flats clear a 7 mm AF nut and low head.
        box(16, 12, 3.5, -13.5, 18, 0),
        ("rect","XY",0,18.0,30,6,28), ("rect","XY",0,18.0,30,-28,-6),
        drill(4.4, circle(19, 4, 45), -3),
        *[("polycut", -6.65, [(x+u,y+w) for u,w in circle(7.3/sqrt(3),6,30)])
          for x,y in circle(19,4,45)],
        ("fblind","XY",-5,[(0,0)],16.4,0.7),
        ("rect","XY",0,0,30,-0.8,0.8),
        facehole("XZ",29,4.4,[(22.45,-9.1)]),
    ],
    g="spin",
)

# 3D-Printed Matte-Black PLA+ Turntable Ø190×5.0 (2.5mm web + 2.5mm rim & hub, 1-piece on 256×256!)
add(
    "T04_Table",
    "3D打印哑光黑载物盘 Ø190×5(PLA+)",
    p,
    [
        cy(D, 2.5, -2.5),
        ring(D, 144, 2.5, -5.0),
        cy(58, 2.5, -5.0),
        # Shaft end flush with hub. Table carries the axial screw and pilots in the hub.
        ring(16.0, 12.5, 0.6, -5.6),
        drill(8.6, [(0,0)], 1.0),
        ("fblind", "XY", 0, [(0,0)], 16.6, 3.25),
        drill(4.4, circle(19, 4, 45), 1.0),
        ("fblind", "XY", 0.0, circle(19, 4, 45), 8.2, 2.65),
    ],
    g="spin",
)

# Real purchased 3M72-11AF-P12 flat pulley (15.0mm total thickness, Ø75 flanges, Z=-32.0..-17.0, 1.5mm clear below deck!)
add(
    "T05_Pulley",
    "实购 3M72-11AF-P12 同步轮(15mm厚)",
    al,
    [
        ring(2 * u_pul, shaft, 15.0, -32.0),
        ring(75.0, 2 * u_pul - 1.0, 2.0, -32.0),
        ring(75.0, 2 * u_pul - 1.0, 2.0, -19.0),
        drill(14.0, circle(22, 6, 0), -14.0),
    ],
    g="spin",
)

# The cylinder flange rests on T21 across its full annulus. Both are
# flat-bed prints. Keep old T07 and all axial/radial bearing datums.
add(
    "T06_Seat",
    "双6001轴承座 平底厚法兰 Ø74×7",
    p,
    [
        ring(74, 24.4, 7, -96),
        ring(44, 24.4, 55, -89),
        ("fblind", "XY", -34, [(0, 0)], 28.10, 8),
        ("fup", "XY", -96, [(0, 0)], 28.10, 16),
        drill(5.4, circle(28, 4, 45), -88),
    ],
    g="drive",
)
add("T07_Retainer", "3D打印轴承下压环(PLA+)", p, [ring(27.9, 20, 8, -96.0)])
# SCCAW-Φ12×20×8 collar envelope at Z=-104.9..-96.9 (align radial set screw with side access)
add("T17_Collar", "实购 SCCAW-Φ12×20×8 止动环", st, [ring(20, shaft, 8)], (0, 0, -104.9), "spin")
# T19 is the installed upper inner-race spacer. Print one spare per set.
add("T19_Shim","上内圈隔套 Ø15×12.3×2",p,[ring(15,12.3,2,-34)],g="spin")
add("T20_Sleeve","下内圈限位套 Ø15×12.3×8.8",p,[ring(15,12.3,8.8,-96.8)],g="spin")
# Lower static foot and cap are one piece. No hot inserts in the bearing seat.
add(
    "T21_Cap",
    "轴承座承力底环兼下压盖 Ø74×23.6×13",
    p,
    [ring(74, 23.6, 13), drill(5.4, circle(28, 4, 45), 14), facehole("YZ", 39, 6.4, [(0, 8.1)])],
    (0, 0, -109),
)
for x, y in circle(19, 4, 45):
    add("S09_Table", "台面低头 M4×8", st, bolt_ops(4, 8, 7.6, 2.4), (x, y, -2.65), "spin")

# Thread envelopes only. Check actual thread depth before fitting the M8.
add("S14_Axial","M8×10 超薄头 Ø16×3 端压螺钉",st,bolt_ops(8,10,16,3),(0,0,-3.25),"spin")
add("S15_Pinch","M4×16 侧锁螺钉 Ø7低头",st,bolt_ops(4,16,7,2.8),(22.45,6,-9.1),"spin",-90)
nut_ops = [("poly","XY",0,circle(7/sqrt(3),6,30),3.2),drill(4,[(0,0)],4)]
for x,y in circle(19,4,45):
    add("S16_Nut","M4 六角螺母 AF7×3.2",st,nut_ops,(x,y,-9.85),"spin")
place("S16_Nut",(22.45,-6,-9.1),"spin",rz=90,ry=-90)

# Home magnet at (0, 82, -8.0) flush under Ø190 rim (-5.0), Hall at -12.0 inside clip on deck (-12.5)
add("T08_HomeMark", "下表面零位磁标", "Magnet", [cy(6, 3)], (0, 82, -8.0), "spin")
add("T09_Hall", "数字霍尔开关包络", "PCB", [box(16, 9, 3.5)], (0, 82, -12.0))
add(
    "T10_HallClip",
    "霍尔可调固定片(PLA)",
    p,
    [box(44, 19, 3), pocket(16.5, 9.5, 2.5, 0, 0, 3), slot("XY", 3, [((-15, -3), (-15, 3)), ((15, -3), (15, 3))], 3.5), *[pocket(6.6,12.6,1.7,x,0,3) for x in (-15,15)]],
    (0, 82, -12.5),
)

# 42ZDT48A vendor drawing. Front face, not pilot end, is the axial datum.
# Rear shell/plug shapes are clearance assumptions, not supplier dimensions.
motor_start = len(items)
motor = cfg["motor_drawing"]
half_pitch = motor["pitch"] / 2
z_face = -38.5
z_rear = z_face - cfg["motor_L"]
z_tip = z_face + motor["extension"]
add(
    "T11_Emm42",
    "张大头 42ZDT48A 机身48 / 不含驱动板",
    "Motor",
    [
        box(motor["body_width"], motor["body_width"], cfg["motor_L"], z_rear),
        cy(motor["pilot_d"], motor["pilot_h"], z_face),
        (
            "fblind",
            "XY",
            z_face,
            grid([-half_pitch, half_pitch], [-half_pitch, half_pitch]),
            3,
            motor["thread_min"],
        ),
        drill(motor["shaft_d"], [(0, 0)], z_face + motor["pilot_h"]),
    ],
    (C, 0, 0),
)
add(
    "T18_Driver",
    "X42S 尾板与后/右双侧接头假设包络",
    "Driver",
    [box(44, 44, cfg["motor_driver"]), box(14, 20, 10, 4, 29), box(28, 14, 10, 4, 0, 29)],
    (C, 0, z_rear - cfg["motor_driver"]),
)
add(
    "T12_Axis",
    "电机 D 轴 Ø5 伸出22.5±0.5 扁位18",
    "Steel",
    [
        cy(motor["shaft_d"], motor["extension"], z_face),
        (
            "blind_rect",
            "XY",
            z_tip,
            motor["flat_height"] - motor["shaft_d"] / 2,
            4,
            -4,
            4,
            motor["flat_length"],
            True,
        ),
    ],
    (C, 0, 0),
)
add(
    "T13_Pin",
    "实购 3M16-11AF-孔5 主动轮(15mm厚)",
    al,
    [ring(2 * r_pul, 5, 15.0, -32.0), ring(20.0, 2 * r_pul - 1.0, 2.0, -32.0), ring(20.0, 2 * r_pul - 1.0, 2.0, -19.0)],
    (C, 0, 0),
)
# 3D-Printed Reinforced 6mm PLA+ Motor Tension Bridge (Z=-38.5..-32.5)
add(
    "T14_Tension",
    "3D打印加强电机张紧桥板 6mm(PLA+)",
    p,
    [
        box(74, 64, 6.0),
        slot("XY", 6.0, [((-4, 0), (4, 0))], 22.6),
        slot("XY", 6.0, [((x - 4, y), (x + 4, y)) for x, y in grid([-15.5, 15.5], [-15.5, 15.5])], 3.6),
        drill(4.5, grid([-29, 29], [-25, 25]), 6.0),
    ],
    (C, 0, -38.5),
)
# 4× stepped clearance sleeves around M4×95 steel through bolts (Z=-109..-38.5, L=70.5mm for 15mm AF pulleys!)
for x, y in grid([-29, 29], [-25, 25]):
    add("T15_Pillar", "桥板让位隔柱 L70.5 / Ø7.4腰", p, [ring(12,4.5,1.5),ring(7.4,4.5,22,1.5),ring(10,4.5,47,23.5)], (C + x, y, -109.0))
add("T16_Belt", "实购 盖茨 384-3M-9 同步带", "Belt", [("belt", u_pul, r_pul, C, 1.8, 9.0)], (0, 0, -29.0))
for x, y in grid([-15.5, 15.5], [-15.5, 15.5]):
    add(
        "S12_Motor",
        "电机超低头 M3×10 头Ø5.5×1.4",
        st,
        bolt_ops(3, 10, 5.5, 1.4),
        (C + x, y, -31.9),
        "bolt",
    )
    add("S19_MotorWasher", "电机 M3 平垫 Ø7×0.6", st,[ring(7,3.3,.6)],(C+x,y,-32.5),"bolt")

for it in items[motor_start:]:
    ox, oy = it["pos"][0], it["pos"][1]
    it["pos"][0], it["pos"][1] = float(oy), float(-ox)
    it["rz"] -= 90.0

# ---------------------------------------------------------------------------
# 2. OPTICAL LAYOUT (100% UNCHANGED FROM V3.2!)
# ---------------------------------------------------------------------------
def xy_local(p0, az, lx, ly):
    a = radians(az)
    return (float(p0[0] + lx * cos(a) - ly * sin(a)), float(p0[1] + lx * sin(a) + ly * cos(a)))


def pos_local(p0, az, lx, ly, z):
    return (*xy_local(p0, az, lx, ly), float(z))


cam_aim = np.array(cfg["camera_aim"], float)
las_aim = np.array(cfg["laser_aim"], float)
layout: dict[str, tuple[list[float], float, float, int]] = {}
for name, side_sign in [("camera", +1), ("A", -1), ("B", +1)]:
    v = np.array(cfg[name], float)
    aim = cam_aim if name == "camera" else las_aim
    yaw = degrees(atan2(v[0], -v[1]))
    pitch = cfg["camera_pitch"] if name == "camera" else cfg.get("laser_pitch", degrees(atan2(v[2] - aim[2], hypot(v[0], v[1]))))
    layout[name] = (v.tolist(), yaw, pitch, side_sign)

# ---------------------------------------------------------------------------
# 3. ZERO-CNC STAGGERED-BRICK 3D-PRINTED BASE (6mm) & DECK (3mm) + SPLIT TOP BRACE (6mm)
#    Maximum extent 241 mm; check brim before slicing.
#    Spindle and motor sit on FR and RL, connected by splice straps.
# ---------------------------------------------------------------------------
W_box, D_box = cfg["shell_sheet_xy"]  # sheet dimensions, excluding heads and feet
mx, my = cfg["box_center_xy"]  # 0, -64
W_plate, D_plate = 338.0, 378.0
xx, yy = cfg["post_X"], cfg["post_Y"]  # 50.3, -21.0
post_w = cfg["post_size"]  # 20.0


def rect_poly(center, az, w, d):
    return [xy_local(center, az, x, y) for x, y in [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]]


post_centers = []
post_anchors = []
post_cutouts = []
for name, (v, az, pitch, sgn) in layout.items():
    mc = xy_local(v, az, sgn * xx, yy)
    post_centers.append(mc)
    post_anchors.append(mc)
    post_cutouts.append((name, mc, rect_poly(mc, az, post_w + 1.4, post_w + 1.4)))

corners = grid([mx - W_plate / 2 + 12, mx + W_plate / 2 - 12], [my - D_plate / 2 + 12, my + D_plate / 2 - 12])
motor_pillars_xy = [(y, -C - x) for x, y in grid([-29, 29], [-25, 25])]
stm_xy = (-100.0, -172.0)
stm_bolts = [(stm_xy[0] + dx, stm_xy[1] + dy) for dx, dy in grid([-55, 55], [-29, 29])]

# 4 staggered 2×2 big tiles covering exact X in [-169, +169], Y in [-253, +125] (ZERO floating corners!)
# Front X-seam=-58, Rear X-seam=+72 (130mm brick stagger -> ZERO weak 4-way cross joint!)
# Every tile <= 241×169 or 227×209mm -> fits 256×256mm Bambu build plate with >=7.5mm margin!
# ZERO seam cuts through any bearing seat, motor pillar, 2020 post, STM32 bolt, foot, or standoff!
TILES = {
    "FL": (-169.0, -58.0,  -84.0,  125.0, "左前大块(激光A立柱+前左脚)"),
    "FR": ( -58.0, 169.0,  -84.0,  125.0, "右前主大块(主轴轴承座+霍尔+激光B立柱)"),
    "RL": (-169.0,  72.0, -253.0,  -84.0, "左后主大块(4电机柱+STM32+相机立柱一体)"),
    "RR": (  72.0, 169.0, -253.0,  -84.0, "右后大块(穿线口+后右脚)"),
}

# Universal 3D-Printed Splice Strap (34×18×4mm PLA+, 2× M4 holes at ±10mm -> matches V3.3 top brace!)
splice_ops = [box(34.0, 18.0, 4.0), drill(4.4, [(-10.0, 0.0), (10.0, 0.0)], 5.0)]

# Verified zero-collision splice strap placements (cx, cy, rz_deg) — ONLY 11 Base + 10 Deck + 2 Top = 23 total!
BASE_SPLICES = [
    # Front X-seam (X = -58)
    (-58.0,  95.0, 0.0), (-58.0,  15.0, 0.0), (-58.0, -52.0, 0.0),
    # Rear X-seam (X = +72)
    ( 72.0, -120.0, 0.0), ( 72.0, -172.0, 0.0), ( 72.0, -242.0, 0.0),
    # Full-width Y-seam (Y = -84) including 3 straps right across Spindle-Motor belt-tension axis!
    (-92.0, -84.0, 90.0), (-44.0, -84.0, 90.0), (0.0, -84.0, 90.0), (46.0, -84.0, 90.0), (95.0, -84.0, 90.0),
]
DECK_SPLICES = [
    # Front X-seam (X = -58, clears belt/pulley X=-37 by 4mm!)
    (-58.0,  95.0, 0.0), (-58.0,  15.0, 0.0), (-58.0, -52.0, 0.0),
    # Rear X-seam (X = +72)
    ( 72.0, -120.0, 0.0), ( 72.0, -172.0, 0.0), ( 72.0, -242.0, 0.0),
    # Full-width Y-seam (Y = -84, stays clear of belt X in [-38,+38]!)
    (-92.0, -84.0, 90.0), (-48.0, -84.0, 90.0), (48.0, -84.0, 90.0), (95.0, -84.0, 90.0),
]


def pts_in_tile(pts, x0, x1, y0, y1):
    return [(x, y) for x, y in pts if x0 + 1e-3 < x < x1 - 1e-3 and y0 + 1e-3 < y < y1 - 1e-3]


def splice_holes(splices):
    res = []
    for sx, sy, ang in splices:
        c_a, s_a = cos(radians(ang)), sin(radians(ang))
        for d in (-10.0, 10.0):
            res.append((round(sx + d * c_a, 4), round(sy + d * s_a, 4)))
    return res


base_splice_pts = splice_holes(BASE_SPLICES)
side_x = 159.0
side_y = (-102.0,85.0)
roof_y = (-218.0,85.0)
# Additional front and rear blocks use the very same P12 part as the sides.
end_anchors = [(-115.,-243.),(115.,-243.),(-85.,115.),(85.,115.)]
bottom_fix = grid([-side_x,side_x],side_y)+end_anchors
gland_fix=[(108.,-195.),(162.,-195.)]
deck_splice_pts = splice_holes(DECK_SPLICES)

# Build 4 modular 6.0mm PLA+ Base Tiles (Z = -115.0 .. -109.0)
for tname, (x0, x1, y0, y1, tdesc) in TILES.items():
    tw, td = x1 - x0, y1 - y0
    tcx, tcy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    ops = [box(tw, td, 6.0, -115.0, tcx, tcy)]
    m6_pts = pts_in_tile(post_anchors, x0, x1, y0, y1)
    if m6_pts:
        ops.append(drill(6.5, m6_pts, -107.0))
    m5_pts = pts_in_tile(corners + circle(28, 4, 45), x0, x1, y0, y1)
    if m5_pts:
        ops.append(drill(5.5, m5_pts, -107.0))
    m4_pts = pts_in_tile(motor_pillars_xy + stm_bolts + base_splice_pts, x0, x1, y0, y1)
    if m4_pts:
        ops.append(drill(4.5, m4_pts, -107.0))
    if x0 < 135.0 < x1 and y0 < -195.0 < y1:
        ops += [drill(18.0, [(135.0, -195.0)], -107.0),drill(3.5,gland_fix,-107.)]
    if tname == "RL":
        # Countersink only the rear inverted splice fastener under the driver.
        ops.append(("fblind", "XY", -109, [(0, -94)], 9.6, 1.2))
    # Solid opaque floor. Only cable exit is under a closed, side-fed baffle.
    ops.append(drill(3.5,pts_in_tile(bottom_fix,x0,x1,y0,y1),-107))
    add(f"A01_Base_{tname}", f"3D打印底板-{tdesc} 6mm(PLA+)", p, ops, g="frame")

# Build 4 modular 3.0mm PLA+ Deck Tiles (Z = -15.5 .. -12.5)
lip_bolts = circle(106, 4, 45)
hall_bolts = [(-15.0, 82.0), (15.0, 82.0)]
for tname, (x0, x1, y0, y1, tdesc) in TILES.items():
    tw, td = x1 - x0, y1 - y0
    tcx, tcy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    ops = [box(tw, td, 3.0, -15.5, tcx, tcy)]
    if x0 < 0.0 < x1 and y0 < 0.0 < y1:
        ops.append(drill(60.0, [(0.0, 0.0)], -11.0))
    if x0 < 135.0 < x1 and y0 < -195.0 < y1:
        ops += [drill(18.0, [(135.0, -195.0)], -11.0),drill(3.5,gland_fix,-11.)]
    m3_pts = pts_in_tile(hall_bolts + lip_bolts, x0, x1, y0, y1)
    if m3_pts:
        ops.append(drill(3.5, m3_pts, -11.0))
    m4_pts = pts_in_tile(corners + deck_splice_pts, x0, x1, y0, y1)
    if m4_pts:
        ops.append(drill(4.5, m4_pts, -11.0))
    for pname, (px, py), poly in post_cutouts:
        if x0 < px < x1 and y0 < py < y1:
            ops.append(("polycut", -11.0, poly))
    if tname == "RL":
        relief = cfg["x42s_recess"]
        h = relief["travel"] / 2
        ops.append(
            ("slot_up", "XY", -15.5, [((0, -C - h), (0, -C + h))], relief["width"], relief["depth"])
        )
    # Omit coaxial cutouts; retain the wiring gland only.
    add(f"A02_Deck_{tname}", f"3D打印隔板-{tdesc} 3mm(PLA+)", p, ops, g="frame")

# Place Base (top Z=-109) & Deck (bottom Z=-19.5) Splice Straps
for sx, sy, ang in BASE_SPLICES:
    add("A07_Splice", "3D打印拼块锁紧压片(PLA+)", p, splice_ops, (sx, sy, -119.0 if sx == 0 else -109.0), "frame", 0.0, ang)
for sx, sy, ang in DECK_SPLICES:
    place("A07_Splice", (sx, sy, -19.5), "frame", 0.0, ang)


# 2-Piece Bolted 6.0mm PLA+ Top Triangle Brace (split cleanly at X=0 -> each half 156×200mm!)
def offset_triangle_poly(pts_xy, delta):
    arr = np.array(pts_xy, dtype=float)
    area = 0.5 * sum(arr[i, 0] * arr[(i + 1) % 3, 1] - arr[(i + 1) % 3, 0] * arr[i, 1] for i in range(3))
    if area < 0:
        arr = arr[::-1]
    out_pts = []
    for i in range(3):
        p_prev, p_curr, p_next = arr[(i - 1) % 3], arr[i], arr[(i + 1) % 3]
        e1 = p_curr - p_prev; e1 /= np.linalg.norm(e1)
        e2 = p_next - p_curr; e2 /= np.linalg.norm(e2)
        n1, n2 = np.array([e1[1], -e1[0]]), np.array([e2[1], -e2[0]])
        v_off = np.linalg.solve(np.vstack([n1, n2]), np.array([np.dot(p_curr, n1) + delta, np.dot(p_curr, n2) + delta]))
        if delta > 0 and np.linalg.norm(v_off - p_curr) > 1.8 * delta:
            c1 = p_curr + delta * n1 + 0.55 * delta * e1
            c2 = p_curr + delta * n2 - 0.55 * delta * e2
            out_pts.append((round(float(c1[0]), 4), round(float(c1[1]), 4)))
            out_pts.append((round(float(c2[0]), 4), round(float(c2[1]), 4)))
            continue
        out_pts.append((round(float(v_off[0]), 4), round(float(v_off[1]), 4)))
    return out_pts


outer_tri = offset_triangle_poly(post_centers, +15.0)
inner_tri = offset_triangle_poly(post_centers, -13.0)

# Exact crossing of Left-to-Camera bar at X=0:
p_cam, p_lasA = np.array(post_centers[0]), np.array(post_centers[1])
t_zero = -p_lasA[0] / (p_cam[0] - p_lasA[0])
y_diag_cross = float(p_lasA[1] + t_zero * (p_cam[1] - p_lasA[1]))
ang_diag = degrees(atan2(p_cam[1] - p_lasA[1], p_cam[0] - p_lasA[0]))
y_top_cross = float(p_lasA[1])

BRACE_SPLICES = [
    (0.0, y_top_cross, 0.0),
    (0.0, y_diag_cross, ang_diag),
]
brace_splice_pts = splice_holes(BRACE_SPLICES)

# Reinforce the inside of the diagonal before notching its outside.
# The outward mouth allows fitting the brace around a connected harness.
exit_cfg = cfg["laser_exit"]
wire_end = np.array(exit_cfg["root"], float)
u = np.array([cos(radians(ang_diag)), sin(radians(ang_diag))])
n = np.array([-u[1], u[0]])
pad = [
    tuple((wire_end + u * x + n * y).tolist())
    for x, y in [(-27, -6), (27, -6), (27, 5), (13, 21), (-13, 21), (-27, 5)]
]
brace_L_ops = [
    ("poly", "XY", 357.0, outer_tri, 6.0),
    ("polycut", 365.0, inner_tri),
    ("polycut", 365.0, [(0.0, -260.0), (200.0, -260.0), (200.0, -20.0), (0.0, -20.0)]),
    drill(6.5, [pt for pt in post_anchors if pt[0] < 0], 365.0),
    drill(4.5, [pt for pt in brace_splice_pts if pt[0] < 0], 365.0),
    ("fblind","XY",363,[pt for pt in brace_splice_pts if pt[0] < 0],9,1.8),
    ("fblind","XY",363,[pt for pt in post_anchors if pt[0] < 0],12,2.5),
]
brace_R_ops = [
    ("poly", "XY", 357.0, outer_tri, 6.0),
    ("polycut", 365.0, inner_tri),
    ("polycut", 365.0, [(-200.0, -260.0), (0.0, -260.0), (0.0, -20.0), (-200.0, -20.0)]),
    drill(6.5, [pt for pt in post_anchors if pt[0] > 0], 365.0),
    drill(4.5, [pt for pt in brace_splice_pts if pt[0] > 0], 365.0),
    ("fblind","XY",363,[pt for pt in brace_splice_pts if pt[0] > 0],9,1.8),
    ("fblind","XY",363,[pt for pt in post_anchors if pt[0] > 0],12,2.5),
]
brace_L_ops.extend(
    [
        ("poly", "XY", 357.0, pad, 6.0),
        slot("XY", 365, [(tuple(exit_cfg["mouth"]), tuple(exit_cfg["root"]))], exit_cfg["width"]),
    ]
)
add("A06_Brace_L", "顶部左拉板 6mm 加强开口线槽", p, brace_L_ops, g="frame")
add("A06_Brace_R", "3D打印顶部三角拉板-右半 6mm(PLA+)", p, brace_R_ops, g="frame")
for sx, sy, ang in BRACE_SPLICES:
    place("A07_Splice", (sx, sy, 353.0), "frame", 0.0, ang)

# 4× 3D-Printed Thick-Walled PLA+ Corner Deck Standoffs around M4×115 Steel Tie Rods (Z=-109..-15.5, L=93.5)
for x, y in corners:
    add("A03_Standoff", "3D打印隔板支柱套筒 Ø14(PLA+)", p, [ring(14, 4.5, 93.5)], (x, y, -109.0), "frame")

# Anti-pinch ring on deck (Z=-12.5..-2.5, ID=193 around Ø190 table)
# Raised pads outside the wall; recesses clear existing M4 heads during vertical insertion.
lip_relief = [pt for pt in deck_splice_pts if 100 < hypot(*pt) < 111]
assert len(lip_relief)==3
add("A04_Lip","防夹环 4外耳+3避让",p,
    [ring(214,193,3),ring(202,193,10),*[cy(14,3,0,x,y) for x,y in lip_bolts],
     drill(3.6,lip_bolts,11),drill(10.6,lip_relief,11)],(0,0,-12.5),"frame")

# 3× Standard Off-The-Shelf 2020 Aluminum Extrusion Posts (20×20×466 mm, Z=-109.0..+357.0, ¥25 total, 0 CNC!)
L_post = 466.0
post2020_ops = [box(20, 20, L_post)]
for sign in (-1, 1):
    c_x = [(11, -3), (7.6, -3), (7.6, -4.4), (5.3, -4.4), (5.3, 4.4), (7.6, 4.4), (7.6, 3), (11, 3)]
    post2020_ops.append(("polycut", L_post + 1, [(sign * x, y) for x, y in c_x]))
    c_y = [(-3, 11), (-3, 7.6), (-4.4, 7.6), (-4.4, 5.3), (4.4, 5.3), (4.4, 7.6), (3, 7.6), (3, 11)]
    post2020_ops.append(("polycut", L_post + 1, [(x, sign * y) for x, y in c_y]))
post2020_ops.append(drill(5.0, [(0, 0)], L_post + 1))

for name, (v, az, pitch, sgn) in layout.items():
    add("A05_2020", f"市售2020欧标铝型材 L{int(L_post)}(中心孔Ø5攻M6)", al, post2020_ops, pos_local(v, az, sgn * xx, yy, -109.0), "frame", 0, az)
    add("S11_Anchor", "型材底端 M6×20", st, bolt_ops(4.9, 20, 10.0, 4.0), pos_local(v, az, sgn * xx, yy, -115.0), "bolt", 180, az)
    add("S13_Top", "型材顶端低头 M6×16 头Ø10.5×3", st, bolt_ops(4.9, 16, 10.5, 3), pos_local(v, az, sgn * xx, yy, 360.5), "bolt", 0, az)

# Optional 100%-Printed Backup 2020 Half-Column (L=233mm, Ø8.4 core for M8 threaded rod/carbon tube; extra=True!)
L_half = 233.0
post_print_ops = [box(20, 20, L_half)]
for sign in (-1, 1):
    c_x = [(11, -3), (7.6, -3), (7.6, -4.4), (5.3, -4.4), (5.3, 4.4), (7.6, 4.4), (7.6, 3), (11, 3)]
    post_print_ops.append(("polycut", L_half + 1, [(sign * x, y) for x, y in c_x]))
    c_y = [(-3, 11), (-3, 7.6), (-4.4, 7.6), (-4.4, 5.3), (4.4, 5.3), (4.4, 7.6), (3, 7.6), (3, 11)]
    post_print_ops.append(("polycut", L_half + 1, [(x, sign * y) for x, y in c_y]))
post_print_ops.append(drill(8.4, [(0, 0)], L_half + 1))
add("A05_2020_PrintHalf", "备用3D打印2020半段立柱 L233(内穿M8丝杆/碳管)", p, post_print_ops, extra=True)

# Conservative maximum rotating target envelope Ø169.706 × 120 mm
add("X01_Sweep", "最大旋转包络 Ø169.706 高120", "Test", [cy(cfg["target_d"], cfg["target_h"])], g="envelope")

# ---------------------------------------------------------------------------
# 4. COMPACT OPTICAL MOUNTS (100% IDENTICAL TO V3.2 — ALREADY 3D-PRINTED PLA!)
# ---------------------------------------------------------------------------
def make_fork_ops(sgn: int):
    fops = [box(66.6, 28, 7, -42, 0, -14)]
    for s in (-1, 1):
        fops.append(box(8, 58, 59, -35, s * 29.3, -2))
        fops.append(("poly", "XZ", -27, [(s * 14, -35), (s * 25.5, -35), (s * 25.5, -23)], 6))
    fops.append(box(7.0, 20, 52, -30, sgn * 36.8, -21))
    fops.append(facehole("YZ", 42, 4.5, [(0, 0)]))
    fops.append(("arc", "YZ", 42, (0, 0), 22, 16, 76, 4.6))
    slot_x = 41.0 if sgn > 0 else -25.0
    fops.append(("s2", "YZ", slot_x, [((-26, -14), (-16, -14)), ((-26, 14), (-16, 14))], 5.5, 16.0))
    return fops


fork_R_ops = make_fork_ops(+1)
fork_L_ops = make_fork_ops(-1)

ins_ops = [("fblind", "YZ", 25.1, [(0, 0), (0, 22)], 5.7, 8.3), ("fup", "YZ", -25.1, [(0, 0), (0, 22)], 5.7, 8.3)]

cam_b = cfg["body"]
hy = cam_b[1] / 2.0 - cfg["camera_hole_edge"]
hx = cfg["camera_hole_pitch"] / 2.0
cam_cage_ops = [
    box(50.0, 30.0, 6.0, -20.5),
    box(10.25, 30.0, 44.0, -14.5, 19.875),
    box(10.25, 30.0, 44.0, -14.5, -19.875),
    drill(3.4, [(-hx, hy), (hx, hy)], -13.0),
    ("fup", "XY", -20.5, [(-hx, hy), (hx, hy)], 6.2, 2.2),
] + ins_ops

L_las = cfg["laser_l"]
bore_las = cfg["laser_d"] + 0.20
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
    fk_title = "紧凑2020双耳俯仰叉(右挂)" if sgn > 0 else "紧凑2020双耳俯仰叉(左挂)"
    add(fk_key, fk_title, p, fork_R_ops if sgn > 0 else fork_L_ops, v, "optic", 0, az)

    Q = rotmat(az, 2) @ rotmat(-pitch, 0)

    def wpt(x, y, z):
        return (np.array(v) + Q @ np.array([x, y, z])).tolist()

    def mounted(k, label, mat, ops):
        add(k, label, mat, ops, v, "optic", -pitch, az)

    if name == "camera":
        mounted("P01_CamCage", "横装双侧相机架(4mm镜头)", p, cam_cage_ops)
        mounted("O01_Camera", "MV-CS016-10UC 机身(横装)", ref, [box(*cam_b, -cam_b[2] / 2), ("fup", "XY", -14.5, [(-hx, hy), (hx, hy)], 3, 3)])
        mounted(
            "O02_Lens4mm",
            "现有4mm 10MP镜头包络(待卡尺复核)",
            "Glass",
            [("bossC", "XZ", 15.0, (0, 0), 28.0, 14.0), ("bossC", "XZ", 29.0, (0, 0), 36.0, 32.0), ("bossC", "XZ", 61.0, (0, 0), cfg["lens_d"], 10.0)],
        )
        mounted("O03_USB", "USB3 弯头28mm占位", ref, [box(18, cfg["usb_plug_len"], 11, -5.5, 0, -15 - cfg["usb_plug_len"] / 2), box(12, 12, 14, -7, 12, -15 - cfg["usb_plug_len"] + 6)])
        for sx in (-hx, hx):
            add("S01_Camera6", "相机底锁 M3×6 头Ø5.5×2", st, bolt_ops(3, 6, 5.5, 2.0), wpt(sx, hy, -18.3), "bolt", 180 - pitch, az)
    else:
        mounted("P02_LaserCollar", "激光分体上夹(带滚转基准)", p, collar_ops)
        mounted("P02_LaserJaw", "激光分体下压块", p, jaw_ops)
        mounted("O04_Laser", "650nm 一字线模组 Ø12×40", "Laser", [("bossC", "XZ", -L_las / 2, (0, 0), cfg["laser_d"], L_las)])
        mounted("O05_Wire", "低矮柔性激光尾线护套", ref, [("bossC", "XZ", -L_las / 2 - 12, (0, 0), 6, 12)])
        for lx, ly in cpt_las:
            add("S02_Clamp", "激光压块 M3×18", st, bolt_ops(3, 18, 5.5, 3), wpt(lx, ly, -11), "bolt", 180 - pitch, az)
            add("S03_Bush", "M3 铜嵌件", "Brass", [ring(4.2, 3.1, 8)], wpt(lx, ly, 0.45), "bolt", -pitch, az)

    for dz in (-14, 14):
        add("S04_Slide", "滑槽螺栓 M5×20", st, bolt_ops(5, 20.0, 8.5, 4.0), pos_local(v, az, sgn * 24.7, -21.0, v[2] + dz), "bolt", 0, az, -sgn * 90)
        add(
            "S20_SlideShim",
            "滑槽调节垫 Ø8.5×5.3×0.6",
            st,
            [ring(8.5, 5.3, 0.6)],
            pos_local(v, az, sgn * 24.7, -21, v[2] + dz),
            "bolt",
            0,
            az,
            sgn * 90,
        )
        add("S10_Tnut", "2020 槽螺母 M5", st, [box(2.0, 8.2, 10.0, -5.0, 0, 0), facehole("YZ", 2, 5, [(0, 0)])], pos_local(v, az, sgn * 43.7, -21.0, v[2] + dz), "bolt", 0, az)

    for s in (-1, 1):
        for dh in (0, 22):
            add("S05_Pivot", "枢轴锁紧 M4×16", st, bolt_ops(4, 16, 8, 4), wpt(34.3 * s, 0, dh), "bolt", 0, az, s * 90)
            add("S08_Washer", "M4 垫片", st, [ring(9, 4.4, 1)], wpt(33.3 * s, 0, dh), "bolt", 0, az, s * 90)
            add("S06_Insert", "M4 铜嵌件占位", "Brass", [ring(5.6, 4, 7.8)], wpt(17.2 * s, 0, dh), "bolt", 0, az, s * 90)

# ---------------------------------------------------------------------------
# 5. ELECTRONICS & WIRING
# ---------------------------------------------------------------------------
pcb_holes=grid([-43,43],[-29,29])
add("E03_STM32", "控制板包络 100×72，板厚1.6，孔距86×58待核","PCB",
    [box(100,72,18),drill(3.5,pcb_holes,19),("fblind","XY",18,pcb_holes,8,16.4)], (stm_xy[0], stm_xy[1], -98.0), "electric")
tray_ops = [box(124, 98, 4), pocket(104, 76, 2, 0, 0, 4), slot("XY", 4, [((x, y - 8), (x, y + 8)) for x, y in grid([-55, 55], [-29, 29])], 4.4)]
for x, y in grid([-43, 43], [-29, 29]):
    tray_ops.append(cy(9, 9, 2, x, y))
tray_ops.append(("fblind","XY",11,pcb_holes,4.3,6.6))
for dx,dy in pcb_holes:
    x,y=stm_xy[0]+dx,stm_xy[1]+dy
    add("S24_PCB","控制板 M3×6 头Ø6×2",st,bolt_ops(3,6,6,2),(x,y,-96.4),"bolt")
    add("S18_SeatInsert", "托盘及走线罩 M3 嵌件 L6", "Brass", [ring(4.2, 3.1, 6)], (x, y, -104), "bolt")
add("P10_Control", "控制板可拆PLA支架", p, tray_ops, (stm_xy[0], stm_xy[1], -109.0), "electric")

add("E04_Boot", "不透光双层穿线胶套", "Seal", [ring(17.8, 10, 4)], (135, -195, -114.0), "electric")
place("E04_Boot", (135, -195, -16.0), "electric")
# Closed ends face one another; only the rear-facing side is cut.
# Full-height ribs put the bosses on the print bed, without suspended lugs.
for key,height,z,rx in (("E05_Baffle",36,-51.5,0), ("E06_Hood",27,-82,180)):
    ears=[box(12,16,height,0,x) for x in (-26,26)]
    add(key,"隔板后出线罩" if not rx else "底板后出线罩",p,[
        box(46,48,height), *ears, pocket(39,41,height-3,0,0,height),
        ("fblind","XY",height,[(-27,0),(27,0)],4.3,6.6),
        ("blind_rect","XZ",24 if rx else -24,-8,8,7,21,4,bool(rx))],
        (135,-195,z),"electric",rx)
    for x,y in gland_fix:
        place("S18_SeatInsert",(x,y,-103 if rx else -21.5),"bolt",rx)
        if rx:
            place("S23_Floor",(x,y,-115),"bolt",180)
        else:
            add(
                "S17_Cap",
                "隔板走线罩 M3×8 头Ø5.5×2.5",
                st,
                bolt_ops(3, 8, 5.5, 2.5),
                (x, y, -12.5),
                "bolt",
            )

clip_ops = [box(6, 18, 20, 0, 3), box(10, 14, 4, 0, 10.5), box(10, 14, 4, 16, 10.5), facehole("YZ", 7, 5.4, [(0, 10)])]
for name, (v, az, pitch, sgn) in layout.items():
    add("P11_Clip", "2020线缆扎带夹(PLA)", p, clip_ops, pos_local(v, az, sgn * (xx + 10.0), yy, 110.0), "electric", 0, az if sgn > 0 else az + 180)
    place("S10_Tnut",pos_local(v,az,sgn*56.9,yy,120),"bolt",rz=az)
    add("S25_Clip","理线 M5×12 头Ø8.5×4",st,bolt_ops(5,12,8.5,4),
        pos_local(v,az,sgn*67.9,yy,120),"bolt",0,az,sgn*90)
    add("S26_ClipShim","理线 M5 调节垫 Ø9×5.3×1.6",st,[ring(9,5.3,1.6)],
        pos_local(v,az,sgn*66.3,yy,120),"bolt",0,az,sgn*90)

# ---------------------------------------------------------------------------
# 6. M3 bolted shell. Side and roof coordinates are also exported as drilling tables.
H_side = 479.5
t_sh = 0.5
side_holes = [(y+d, z) for ys,z in [(side_y,-94.5),(roof_y,350)] for y in ys for d in (-5,5)]
lock_holes = [(97,183),(97,207)]
roof_holes = grid([-side_x,side_x],roof_y)+end_anchors
for sx in (-1, 1):
    holes = side_holes + (lock_holes if sx>0 else [])
    add("G01_Right" if sx>0 else "G01_Side", ("右" if sx>0 else "左")+"消光铝侧板 0.5 / Ø3.6",
        "Shade", [("boss","YZ",-.25,-D_plate/2,D_plate/2,0,H_side,.5),
                  facehole("YZ",1,3.6,[(y-my,z+115) for y,z in holes])],(sx*169.25,my,-115),"cover")
    # Same anchor block flipped for the floor. Two inserts face outward.
    for upper, ys in [(True,roof_y),(False,side_y)]:
        for y in ys:
            bottom_z = 344.5 if upper else -89
            add("P12_Corner","侧板上下连接块 M3×3孔",p,
                [box(20,24,20),("fblind","XY",20,[(0,0)],4.3,6.6),
                 ("fblind","YZ",10,[(-5,5.5),(5,5.5)],4.3,6.6)],
                (sx*side_x,y,bottom_z),"cover",0 if upper else 180,0 if sx>0 else 180)
            add("S21_ShellInsert","外罩 M3 嵌件 L6 / Ø4.2 包络","Brass",[ring(4.2,3.1,6)],
                (sx*side_x,y,358.5 if upper else -103),"cover",0 if upper else 180)
            if upper:
                add("S22_Sheet","罩板 M3×6 头Ø6×2",st,bolt_ops(3,6,6,2),(sx*side_x,y,365),"cover")
            else:
                add("S23_Floor","底座连接 M3×12",st,bolt_ops(3,12,6,2),(sx*side_x,y,-115),"cover",180)
    for y,z in holes:
        place("S21_ShellInsert",(sx*163,y,z),"cover",ry=sx*90)
        place("S22_Sheet",(sx*169.5,y,z),"cover",ry=sx*90)
# Rear is bolted; removable front uses four tool-free knobs. Key hole pair is a template.
rear_holes,door_holes=[],[]
key_holes=[(122.5,195),(129.5,195)]
for x,y in end_anchors:
    sign=1 if y>0 else -1
    for upper in (True,False):
        place("P12_Corner",(x,y,344.5 if upper else -89),"cover",0 if upper else 180,90*sign)
        place("S21_ShellInsert",(x,y,358.5 if upper else -103),"cover",0 if upper else 180)
        if upper:
            place("S22_Sheet",(x,y,365),"cover")
        else:
            place("S23_Floor",(x,y,-115),"cover",180)
        z=350 if upper else -94.5
        for delta in ((5 if x>0 else -5,) if sign>0 else (-5,5)):
            xc=x+delta
            (door_holes if sign>0 else rear_holes).append((xc,z))
            place("S21_ShellInsert",(xc,y+sign*4,z),"cover",-sign*90)
            if sign>0:
                add("G10_Knob","前门手拧 M3×6 头Ø12×6",st,bolt_ops(3,6,12,6),(xc,y+10.5,z),"cover",-90)
            else:
                place("S22_Sheet",(xc,y-10.5,z),"cover",90)
for key,wall,coords,material in (("G02_Rear",-253.25,rear_holes,"Shade"),
                                ("G03_Door",125.25,door_holes+key_holes,"Door")):
    add(key,"后盖消光铝板 0.5" if wall<0 else "手拧门消光铝板 0.5",material,
        [("boss","XZ",-.25,-W_box/2,W_box/2,0,H_side,.5),
         facehole("XZ",1,3.6,[(x,z+115) for x,z in coords])],(0,wall,-115),"cover")
add("G04_Roof", "消光铝顶盖 0.5mm(激光安全)", "Shade", [box(W_box,D_box,t_sh),drill(3.6,[(x,y-my) for x,y in roof_holes],1)], (mx, my, 364.5), "cover")

# 3D-Printed Split PLA Corner & Mid-Panel Stiffener Channels (L=187.8mm each -> fits 256×256!)
ret_ops = [("boss", "XZ", -1.5, -13, 0, 0, 187.8, 1.5), ("boss", "YZ", -1.5, -13, 0, 0, 187.8, 1.5)]
for sx in (-1, 1):
    for sy in (-1, 1):
        az_c = {(1, 1): 0, (-1, 1): 90, (-1, -1): 180, (1, -1): 270}[(sx, sy)]
        add("G05_Return", "3D打印分体遮光护角条 L188(PLA)", p, ret_ops, (mx + sx * (W_plate / 2), my + sy * (D_plate / 2), -12.5), "cover", 0, az_c)
        place("G05_Return", (mx + sx * (W_plate / 2), my + sy * (D_plate / 2), 175.5), "cover", 0, az_c)
        foot_xy = (sx*138,my+sy*158)
        add("G06_Foot","低矮减振脚垫 4.5mm","Seal",[cy(26,4.5)],(*foot_xy,-127),"frame")
        add("A08_Riser","脚垫增高块 Ø28×7.5 双面固定",p,[cy(28,7.5)],(*foot_xy,-122.5),"frame")

for sx_m, sy_m, ang_m in [(W_plate / 2, my, 0), (-W_plate / 2, my, 180), (mx, my + D_plate / 2, 0), (mx, my - D_plate / 2, 180)]:
    place("G05_Return", (sx_m, sy_m, -12.5), "cover", 0, ang_m)
    place("G05_Return", (sx_m, sy_m, 175.5), "cover", 0, ang_m)

# G07/G08 are mounting envelopes. Drill G09 / door to the actual part template only.
add("G07_Interlock", "门联锁包络 24×18×40 / 背装孔距20待核", "Switch",
    [box(24,18,40),("fup","XZ",-9,[(0,10),(0,30)],3,6)], (126,102,175),"cover")
add("G08_Key","门联锁触发舌包络 / 孔距7待核","Ins",
    [box(14,14,14),("fblind","XZ",7,[(-3.5,7),(3.5,7)],3,6)], (126,118,188),"cover")
add("G09_Support","联锁侧板角座 M3 调整槽",p,
    [box(16,26,46),box(24,9,46,0,-20,-8.5),box(15,18,46,0,15.5),
     ("fblind","YZ",23,[(0,11),(0,35)],4.3,6.6),
     slot("XZ",-3,[((-20,10),(-20,16)),((-20,30),(-20,36))],3.5)],(146,97,172),"cover")
for x,z in key_holes:
    place("S22_Sheet",(x,125.5,z),"cover",-90)
for z in (185,205):
    add("S27_Switch","联锁背装 M3×14 头Ø6×2",st,bolt_ops(3,14,6,2),(126,84,z),"cover",90)

# ---------------------------------------------------------------------------
# 7. STANDALONE PHYSICAL TEST SPECIMENS
# ---------------------------------------------------------------------------
add(
    "X02_HoleSlotGauge",
    "极限孔槽实物校验试块 Ø80×120(PLA)",
    p,
    [
        cy(80, 120, 0),
        ("fblind", "XY", 120, [(0, 0), (20, 0)], 15.0, 5.0),
        pocket(15.0, 15.0, 5.0, -20.0, 0.0, 120.0),
        pocket(20.0, 15.0, 5.0, 0.0, 22.0, 120.0),
    ],
    extra=True,
)
add(
    "X03_FreeformTest",
    "多台阶双峰谷校验试块 Ø90×100(PLA)",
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

# 8. Fastener stacks. Threaded pairs use nominal smooth envelopes.
# Seat through-bolts from below. Washer OD10 clears the OD44 body.
for x,y in circle(28,4,45):
    add("B01_Seat", "轴承座 M5×35 低头 Ø9×3.5", st, bolt_ops(5, 35, 9, 3.5), (x, y, -115), "bolt", 180)
    add("B01_Washer", "M5 平垫 Ø10×5.3×1", st, [ring(10, 5.3, 1)], (x, y, -89), "bolt")
    add(
        "B01_Nut",
        "M5 防松螺母 AF8×5",
        st,
        [("poly", "XY", 0, circle(8 / sqrt(3), 6, 30), 5), drill(5, [(0, 0)], 6)],
        (x, y, -88),
        "bolt",
    )

# Standard M4 with 7 mm AF through nut. Do not count a blind thread as a nut.
def m4_stack(pt,z,length,top,down=False,head=2.4):
    x,y = pt
    add(f"B04_M4x{length}",f"M4×{length} 低头 Ø8×{head:g}",st,bolt_ops(4,length,8,head),
        (x,y,z),"bolt",0 if down else 180)
    place("S16_Nut",(x,y,top-3.2 if down else top),"bolt")

for pt in motor_pillars_xy:
    m4_stack(pt,-115,95,-32.5)
for pt in corners:
    m4_stack(pt,-115,115,-12.5)
for pt in base_splice_pts:
    if pt[0] == 0:
        m4_stack(pt, -110.2 if pt[1] == -94 else -109, 14, -119, True, 2)
    else:
        m4_stack(pt,-115,16,-105)
for pt in deck_splice_pts:
    m4_stack(pt,-12.5,12,-19.5,True)
for pt in brace_splice_pts:
    m4_stack(pt,361.2,14,353,True,2)
for pt in stm_bolts:
    m4_stack(pt,-115,16,-105)

for x,y in lip_bolts+hall_bolts:
    hall=(x,y) in hall_bolts
    length=8 if hall else 10
    add(f"B05_M3x{length}",("霍尔" if hall else "防夹环")+f" M3×{length} 头Ø5.5×2",st,
        bolt_ops(3,length,5.5,2),(x,y,-11.2 if hall else -9.5),"bolt")
    add("B05_Nut","M3 六角螺母 AF5.5×2.4",st,
        [("poly","XY",0,circle(5.5/sqrt(3),6,30),2.4),drill(3,[(0,0)],3)],(x,y,-17.9),"bolt")
