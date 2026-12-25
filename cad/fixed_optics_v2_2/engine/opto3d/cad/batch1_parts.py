"""Batch 1 parametric 3D-printable mechanical parts for Opto3D (v0.1-proto).

All dimensions are loaded from config/mech_params_batch1.yaml (mm / deg)
and converted strictly to SolidWorks internal SI units via ParametricPartBuilder.
"""

from __future__ import annotations

import math
from typing import Any

from opto3d.cad.part_builder import ParametricPartBuilder


def build_cam_2040_base(builder: ParametricPartBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Part 1A: MV-CS016-10UC 2040 extrusion base bracket with dual pitch ears & gussets."""
    tol = params["fdm_tolerances"]
    ext = params["extrusion_2040"]
    cm = params["camera_mount"]

    bx = float(cm["base_length_x_mm"])
    by = float(cm["base_width_y_mm"])
    bz = float(cm["base_thickness_mm"])
    rib_w = float(ext["slot_opening_width_mm"]) - float(tol["slot_rib_clearance_mm"])
    rib_h = float(ext["rib_height_mm"])
    slot_y = float(ext["slot_center_pitch_mm"]) / 2.0  # +/- 10 mm
    m5_d = float(ext["fastener_bolt_d_mm"]) + float(tol["through_hole_clearance_mm"])
    travel = float(cm["micro_adjust_travel_mm"])

    ear_t = float(cm["ear_thickness_mm"])
    ear_span = float(cm["ear_inner_span_mm"])
    x_in = ear_span / 2.0
    x_out = x_in + ear_t
    z_pivot = float(cm["pivot_height_z_mm"])
    z_ear_top = z_pivot + 14.0
    arc_r = 15.0  # Guarantees >= 3.2 mm solid PLA wall margin at 70 deg pitch

    # 1. Base plate (Z in [0, bz])
    builder.add_box(bx, by, bz, center_xy_mm=(0.0, 0.0), z_start_mm=0.0)

    # 2. Twin 2040 anti-rotation locating ribs on bottom face (Z in [-rib_h, 0])
    rib_len = bx - 8.0
    for sy in (-slot_y, slot_y):
        builder.add_box_on_plane(
            "XY",
            offset_mm=0.0,
            a_min_mm=-rib_len / 2.0,
            a_max_mm=rib_len / 2.0,
            b_min_mm=sy - rib_w / 2.0,
            b_max_mm=sy + rib_w / 2.0,
            depth_mm=rib_h,
            flip_dir=True,
        )

    # 3. Twin M5 micro-adjustment elongated slots along X
    half_tr = travel / 2.0
    builder.add_straight_slot_cut_on_plane(
        "XY",
        offset_mm=bz,
        slots_mm=[((-half_tr, -slot_y), (half_tr, -slot_y)), ((-half_tr, slot_y), (half_tr, slot_y))],
        slot_width_mm=m5_d,
        through_all=True,
    )

    # 4. Left & right dual pivot ears (eliminates single-sided cantilever)
    for x_start in (-x_out, x_in):
        builder.add_box_on_plane(
            "YZ",
            offset_mm=x_start,
            a_min_mm=-by / 2.0,
            a_max_mm=by / 2.0,
            b_min_mm=bz,
            b_max_mm=z_ear_top,
            depth_mm=ear_t,
            flip_dir=False,
        )

    # 5. 4 triangular gusset ribs bracing the outer faces of both ears down to the base
    gusset_x_outer = bx / 2.0 - 0.5
    gusset_z_top = bz + 26.0
    gusset_thick = 5.0
    for y_start in (-by / 2.0 + 2.0, by / 2.0 - 2.0 - gusset_thick):
        # Right gusset
        builder.add_polygon_boss_on_plane(
            "XZ",
            offset_mm=y_start,
            points_mm=[(x_out, bz), (gusset_x_outer, bz), (x_out, gusset_z_top)],
            depth_mm=gusset_thick,
            flip_dir=False,
        )
        # Left gusset
        builder.add_polygon_boss_on_plane(
            "XZ",
            offset_mm=y_start,
            points_mm=[(-x_out, bz), (-gusset_x_outer, bz), (-x_out, gusset_z_top)],
            depth_mm=gusset_thick,
            flip_dir=False,
        )

    # 6. Horizontal M5 pivot through-hole across both ears
    builder.add_circle_cut_on_plane(
        "YZ",
        offset_mm=x_out + 2.0,
        centers_mm=[(0.0, z_pivot)],
        diameter_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 7. Curved pitch-lock arc slot (30 deg to 70 deg pitch -> YZ angles -120 deg to -160 deg)
    p_min = float(cm["pitch_min_deg"])
    p_max = float(cm["pitch_max_deg"])
    builder.add_arc_slot_cut_on_plane(
        "YZ",
        offset_mm=x_out + 2.0,
        center_mm=(0.0, z_pivot),
        radius_mm=arc_r,
        start_deg=-90.0 - p_min,
        end_deg=-90.0 - p_max,
        slot_width_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 8. Stress-relief fillets on ear top corners and base outer corners
    builder.add_fillet(
        4.0,
        edge_points_mm=[
            (-x_out + ear_t / 2.0, -by / 2.0, z_ear_top),
            (-x_out + ear_t / 2.0, by / 2.0, z_ear_top),
            (x_in + ear_t / 2.0, -by / 2.0, z_ear_top),
            (x_in + ear_t / 2.0, by / 2.0, z_ear_top),
        ],
    )
    builder.add_fillet(
        3.0,
        edge_points_mm=[
            (-bx / 2.0, -by / 2.0, bz / 2.0),
            (bx / 2.0, -by / 2.0, bz / 2.0),
            (bx / 2.0, by / 2.0, bz / 2.0),
            (-bx / 2.0, by / 2.0, bz / 2.0),
        ],
    )

    builder.rebuild()
    return {
        "part_name": "B1_01_Cam_2040_Base_Proto",
        "expected_size_xyz_mm": (bx, by, z_ear_top + rib_h),
        "pivot_z_mm": z_pivot,
        "arc_radius_mm": arc_r,
    }


def build_cam_mv_cs016_cradle(builder: ParametricPartBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Part 1B: Open-front/open-rear U-cradle for Hikrobot MV-CS016-10UC (fits inside Part 1A)."""
    tol = params["fdm_tolerances"]
    cam = params["camera_mv_cs016_10uc"]
    cm = params["camera_mount"]

    cam_w = float(cam["body_width_mm"])
    inner_w = cam_w + 0.6  # 29.6 mm clear channel for 29.0 mm camera body
    wall = float(cm["cradle_wall_mm"])
    outer_w = inner_w + 2.0 * wall  # 39.6 mm (fits into 40.4 mm base span with 0.4 mm/side gap)
    bottom_t = float(cm["cradle_bottom_mm"])
    length_y = float(cm["cradle_length_mm"])
    side_h = 34.0  # Z in [0, 34]
    z_pivot = 26.0
    arc_r = 15.0
    z_lock = z_pivot - arc_r  # 11.0 mm (lines up at -90 - pitch_deg in Base arc slot)

    m3_d = float(cam["mount_hole_thread_mm"]) + float(tol["through_hole_clearance_mm"])
    m5_d = float(params["extrusion_2040"]["fastener_bolt_d_mm"]) + float(tol["through_hole_clearance_mm"])
    px = float(cam["mount_hole_pitch_x_mm"]) / 2.0
    py = float(cam["mount_hole_pitch_y_mm"]) / 2.0

    # 1. Cradle bottom plate
    builder.add_box(outer_w, length_y, bottom_t, center_xy_mm=(0.0, 0.0), z_start_mm=0.0)

    # 2. Left & right side walls (front & rear completely open for C-mount lens and USB3/IO cables!)
    for x_start in (-outer_w / 2.0, inner_w / 2.0):
        builder.add_box_on_plane(
            "YZ",
            offset_mm=x_start,
            a_min_mm=-length_y / 2.0,
            a_max_mm=length_y / 2.0,
            b_min_mm=bottom_t,
            b_max_mm=side_h,
            depth_mm=wall,
            flip_dir=False,
        )

    # 3. 4x M3 camera mounting through-holes on bottom plate (parameterized pitch)
    builder.add_through_holes(
        m3_d,
        centers_xy_mm=[(-px, -py), (px, -py), (px, py), (-px, py)],
        z_top_mm=bottom_t,
    )

    # 4. Side M5 pivot through-hole & pitch-lock through-hole
    builder.add_circle_cut_on_plane(
        "YZ",
        offset_mm=outer_w / 2.0 + 2.0,
        centers_mm=[(0.0, z_pivot), (0.0, z_lock)],
        diameter_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 5. Top corner fillets on side walls
    builder.add_fillet(
        4.0,
        edge_points_mm=[
            (-outer_w / 2.0 + wall / 2.0, -length_y / 2.0, side_h),
            (-outer_w / 2.0 + wall / 2.0, length_y / 2.0, side_h),
            (inner_w / 2.0 + wall / 2.0, -length_y / 2.0, side_h),
            (inner_w / 2.0 + wall / 2.0, length_y / 2.0, side_h),
        ],
    )

    builder.rebuild()
    return {
        "part_name": "B1_02_Cam_MV_CS016_Cradle_Proto",
        "expected_size_xyz_mm": (outer_w, length_y, side_h),
        "pivot_z_mm": z_pivot,
        "lock_z_mm": z_lock,
    }


def build_laser_split_collar(builder: ParametricPartBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Part 2A: Symmetric split cylindrical clamp collar for 650nm line laser (360-deg axial rotation)."""
    tol = params["fdm_tolerances"]
    las = params["laser_650nm"]
    lm = params["laser_mount"]

    bore_d = float(las["diameter_mm"]) + float(tol["clamp_bore_clearance_mm"])
    outer_d = max(float(lm["collar_outer_diameter_mm"]), bore_d + 8.0)
    outer_r = outer_d / 2.0
    length_y = float(lm["collar_length_mm"])
    split_gap = float(lm["collar_split_gap_mm"])
    ear_h = float(lm["collar_clamp_ear_height_mm"])
    ear_w = float(lm["collar_clamp_ear_width_mm"])
    m3_d = 3.0 + float(tol["through_hole_clearance_mm"])
    m5_d = 5.0 + float(tol["through_hole_clearance_mm"])

    lug_w = float(lm["yoke_inner_span_mm"]) - 0.8  # 27.2 mm fits inside 28.0 mm yoke span
    lug_y = 18.0
    z_pivot = -(outer_r + 4.0)  # -16 mm (clears laser cylinder completely)
    arc_r = 12.0
    z_lock = z_pivot - arc_r  # -28 mm
    z_bottom = z_lock - 6.0  # -34 mm

    # 1. Main cylindrical body (solid first, bored cleanly after merging top ear & bottom lug)
    builder.add_circle_boss_on_plane(
        "XZ",
        offset_mm=-length_y / 2.0,
        center_mm=(0.0, 0.0),
        diameter_mm=outer_d,
        inner_diameter_mm=None,
        depth_mm=length_y,
        flip_dir=False,
    )

    # 2. Top split clamping ear block (Z from outer_r - 3 to outer_r + ear_h)
    z_ear_top = outer_r + ear_h
    builder.add_box_on_plane(
        "XZ",
        offset_mm=-length_y / 2.0,
        a_min_mm=-ear_w / 2.0,
        a_max_mm=ear_w / 2.0,
        b_min_mm=outer_r - 3.0,
        b_max_mm=z_ear_top,
        depth_mm=length_y,
        flip_dir=False,
    )

    # 3. Lower symmetric pivot/lock mounting lug (merged cleanly into cylinder underside)
    builder.add_box_on_plane(
        "XZ",
        offset_mm=-lug_y / 2.0,
        a_min_mm=-lug_w / 2.0,
        a_max_mm=lug_w / 2.0,
        b_min_mm=z_bottom,
        b_max_mm=-(outer_r - 3.0),
        depth_mm=lug_y,
        flip_dir=False,
    )

    # 4. Bore the laser cylindrical cavity cleanly through the merged body (works for any laser_diameter_mm)
    builder.add_circle_cut_on_plane(
        "XZ",
        offset_mm=length_y / 2.0 + 2.0,
        centers_mm=[(0.0, 0.0)],
        diameter_mm=bore_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 5. Cut vertical split gap through top clamping ear down into the inner bore
    builder.add_rect_cut_on_plane(
        "XZ",
        offset_mm=length_y / 2.0 + 2.0,
        a_min_mm=-split_gap / 2.0,
        a_max_mm=split_gap / 2.0,
        b_min_mm=bore_d / 2.0 - 1.5,
        b_max_mm=z_ear_top + 2.0,
        through_all=True,
        cut_negative_normal=True,
    )

    # 6. Horizontal M3 clamping screw through-hole across top split ears (2 screws for rigid grip)
    z_m3 = outer_r + ear_h / 2.0
    builder.add_circle_cut_on_plane(
        "YZ",
        offset_mm=ear_w / 2.0 + 2.0,
        centers_mm=[(-length_y / 4.0, z_m3), (length_y / 4.0, z_m3)],
        diameter_mm=m3_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 7. Horizontal M5 pivot & pitch-lock through-holes in lower lug
    builder.add_circle_cut_on_plane(
        "YZ",
        offset_mm=lug_w / 2.0 + 2.0,
        centers_mm=[(0.0, z_pivot), (0.0, z_lock)],
        diameter_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 8. Bottom lug edge fillets
    builder.add_fillet(
        3.0,
        edge_points_mm=[
            (0.0, -lug_y / 2.0, z_bottom),
            (0.0, lug_y / 2.0, z_bottom),
        ],
    )

    builder.rebuild()
    return {
        "part_name": "B1_03_Laser_Split_Collar_Proto",
        "expected_size_xyz_mm": (max(outer_d, lug_w), length_y, z_ear_top - z_bottom),
        "bore_diameter_mm": bore_d,
        "pivot_z_mm": z_pivot,
        "lock_z_mm": z_lock,
    }


def build_laser_2040_yoke(builder: ParametricPartBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Part 2B: Symmetric 2040 extrusion pitch yoke for left & right line lasers."""
    tol = params["fdm_tolerances"]
    ext = params["extrusion_2040"]
    lm = params["laser_mount"]

    bx = float(lm["yoke_base_length_x_mm"])
    by = float(lm["yoke_base_width_y_mm"])
    bz = float(lm["yoke_base_thickness_mm"])
    rib_w = float(ext["slot_opening_width_mm"]) - float(tol["slot_rib_clearance_mm"])
    rib_h = float(ext["rib_height_mm"])
    slot_y = float(ext["slot_center_pitch_mm"]) / 2.0
    m5_d = float(ext["fastener_bolt_d_mm"]) + float(tol["through_hole_clearance_mm"])
    travel = float(lm["yoke_micro_adjust_travel_mm"])

    ear_t = float(lm["yoke_ear_thickness_mm"])
    ear_span = float(lm["yoke_inner_span_mm"])
    x_in = ear_span / 2.0
    x_out = x_in + ear_t
    z_pivot = float(lm["yoke_pivot_height_z_mm"])
    z_ear_top = z_pivot + 11.0
    arc_r = 12.0  # Matches collar pivot-to-lock spacing

    # 1. Base plate
    builder.add_box(bx, by, bz, center_xy_mm=(0.0, 0.0), z_start_mm=0.0)

    # 2. Twin 2040 anti-rotation ribs
    rib_len = bx - 8.0
    for sy in (-slot_y, slot_y):
        builder.add_box_on_plane(
            "XY",
            offset_mm=0.0,
            a_min_mm=-rib_len / 2.0,
            a_max_mm=rib_len / 2.0,
            b_min_mm=sy - rib_w / 2.0,
            b_max_mm=sy + rib_w / 2.0,
            depth_mm=rib_h,
            flip_dir=True,
        )

    # 3. Twin M5 micro-adjustment slots along X (for baseline distance adjustment!)
    half_tr = travel / 2.0
    builder.add_straight_slot_cut_on_plane(
        "XY",
        offset_mm=bz,
        slots_mm=[((-half_tr, -slot_y), (half_tr, -slot_y)), ((-half_tr, slot_y), (half_tr, slot_y))],
        slot_width_mm=m5_d,
        through_all=True,
    )

    # 4. Left & right symmetric yoke ears
    ear_y = 36.0
    for x_start in (-x_out, x_in):
        builder.add_box_on_plane(
            "YZ",
            offset_mm=x_start,
            a_min_mm=-ear_y / 2.0,
            a_max_mm=ear_y / 2.0,
            b_min_mm=bz,
            b_max_mm=z_ear_top,
            depth_mm=ear_t,
            flip_dir=False,
        )

    # 5. 4 triangular gusset ribs
    gusset_x_outer = bx / 2.0 - 0.5
    gusset_z_top = bz + 22.0
    gusset_thick = 5.0
    for y_start in (-ear_y / 2.0 + 1.0, ear_y / 2.0 - 1.0 - gusset_thick):
        builder.add_polygon_boss_on_plane(
            "XZ",
            offset_mm=y_start,
            points_mm=[(x_out, bz), (gusset_x_outer, bz), (x_out, gusset_z_top)],
            depth_mm=gusset_thick,
            flip_dir=False,
        )
        builder.add_polygon_boss_on_plane(
            "XZ",
            offset_mm=y_start,
            points_mm=[(-x_out, bz), (-gusset_x_outer, bz), (-x_out, gusset_z_top)],
            depth_mm=gusset_thick,
            flip_dir=False,
        )

    # 6. M5 pivot through-hole
    builder.add_circle_cut_on_plane(
        "YZ",
        offset_mm=x_out + 2.0,
        centers_mm=[(0.0, z_pivot)],
        diameter_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 7. Curved pitch-lock arc slot (25 deg to 65 deg pitch -> YZ angles -115 deg to -155 deg)
    p_min = float(lm["pitch_min_deg"])
    p_max = float(lm["pitch_max_deg"])
    builder.add_arc_slot_cut_on_plane(
        "YZ",
        offset_mm=x_out + 2.0,
        center_mm=(0.0, z_pivot),
        radius_mm=arc_r,
        start_deg=-90.0 - p_min,
        end_deg=-90.0 - p_max,
        slot_width_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 8. Corner fillets
    builder.add_fillet(
        4.0,
        edge_points_mm=[
            (-x_out + ear_t / 2.0, -ear_y / 2.0, z_ear_top),
            (-x_out + ear_t / 2.0, ear_y / 2.0, z_ear_top),
            (x_in + ear_t / 2.0, -ear_y / 2.0, z_ear_top),
            (x_in + ear_t / 2.0, ear_y / 2.0, z_ear_top),
        ],
    )
    builder.add_fillet(
        3.0,
        edge_points_mm=[
            (-bx / 2.0, -by / 2.0, bz / 2.0),
            (bx / 2.0, -by / 2.0, bz / 2.0),
            (bx / 2.0, by / 2.0, bz / 2.0),
            (-bx / 2.0, by / 2.0, bz / 2.0),
        ],
    )

    builder.rebuild()
    return {
        "part_name": "B1_04_Laser_2040_Yoke_Proto",
        "expected_size_xyz_mm": (bx, by, z_ear_top + rib_h),
        "pivot_z_mm": z_pivot,
        "arc_radius_mm": arc_r,
    }


def build_temp_rig_2040_foot(builder: ParametricPartBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Part 3: Heavy-duty benchtop 2040 extrusion socket foot with 4-way gussets (reusable)."""
    tol = params["fdm_tolerances"]
    ext = params["extrusion_2040"]
    tr = params["temp_rig"]

    bx = float(tr["foot_base_x_mm"])
    by = float(tr["foot_base_y_mm"])
    bz = float(tr["foot_base_z_mm"])
    sock_h = float(tr["foot_socket_height_mm"])
    wall = float(tr["foot_socket_wall_mm"])
    fit = float(tol["sliding_fit_clearance_mm"])

    inner_x = float(ext["thickness_mm"]) + fit  # 20.4 mm
    inner_y = float(ext["width_mm"]) + fit  # 40.4 mm
    outer_x = inner_x + 2.0 * wall  # 32.4 mm
    outer_y = inner_y + 2.0 * wall  # 52.4 mm
    z_top = bz + sock_h
    m5_d = 5.0 + float(tol["through_hole_clearance_mm"])

    # 1. Wide anti-tip base plate
    builder.add_box(bx, by, bz, center_xy_mm=(0.0, 0.0), z_start_mm=0.0)

    # 2. Central vertical 2040 socket tower
    builder.add_box(outer_x, outer_y, sock_h, center_xy_mm=(0.0, 0.0), z_start_mm=bz)

    # 3. Cut 2040 socket pocket down to Z = 4 mm (leaves 4 mm bottom stop plate)
    builder.add_groove(inner_x, inner_y, depth_mm=z_top - 4.0, center_xy_mm=(0.0, 0.0), z_top_mm=z_top)

    # 4. Triangular gusset ribs along +/- X (major tipping axis)
    gusset_t = 6.0
    for y_start in (-inner_y / 4.0 - gusset_t / 2.0, inner_y / 4.0 - gusset_t / 2.0):
        builder.add_polygon_boss_on_plane(
            "XZ",
            offset_mm=y_start,
            points_mm=[(outer_x / 2.0, bz), (bx / 2.0 - 4.0, bz), (outer_x / 2.0, z_top - 4.0)],
            depth_mm=gusset_t,
            flip_dir=False,
        )
        builder.add_polygon_boss_on_plane(
            "XZ",
            offset_mm=y_start,
            points_mm=[(-outer_x / 2.0, bz), (-(bx / 2.0 - 4.0), bz), (-outer_x / 2.0, z_top - 4.0)],
            depth_mm=gusset_t,
            flip_dir=False,
        )

    # 5. 4x M5 benchtop/optical-breadboard anchor through-holes
    hx = bx / 2.0 - 10.0
    hy = by / 2.0 - 10.0
    builder.add_through_holes(m5_d, centers_xy_mm=[(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)], z_top_mm=bz)

    # 6. 2x M5 side clamping bolt holes into 2040 T-nuts (along X and along Y)
    builder.add_circle_cut_on_plane(
        "YZ",
        offset_mm=outer_x / 2.0 + 2.0,
        centers_mm=[(-10.0, bz + sock_h * 0.55), (10.0, bz + sock_h * 0.55)],
        diameter_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 7. Base corner fillets
    builder.add_fillet(
        4.0,
        edge_points_mm=[
            (-bx / 2.0, -by / 2.0, bz / 2.0),
            (bx / 2.0, -by / 2.0, bz / 2.0),
            (bx / 2.0, by / 2.0, bz / 2.0),
            (-bx / 2.0, by / 2.0, bz / 2.0),
        ],
    )

    builder.rebuild()
    return {
        "part_name": "B1_05_Temp_Rig_2040_Foot_Proto",
        "expected_size_xyz_mm": (bx, by, z_top),
    }


def build_calib_board_base(builder: ParametricPartBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Part 4A: Adjustable-tilt calibration board stand base (0-45 deg, zero pattern occlusion)."""
    tol = params["fdm_tolerances"]
    cb = params["calib_board_holder"]

    bx = float(cb["base_x_mm"])
    by = float(cb["base_y_mm"])
    bz = float(cb["base_z_mm"])
    m5_d = 5.0 + float(tol["through_hole_clearance_mm"])

    ear_span = 72.0  # Holds 71.2 mm wide tilting jaw
    ear_t = 7.0
    x_in = ear_span / 2.0
    x_out = x_in + ear_t
    ear_y = 48.0
    z_pivot = 36.0
    z_ear_top = 48.0
    arc_r = 16.0

    # 1. Heavy base plate
    builder.add_box(bx, by, bz, center_xy_mm=(0.0, 0.0), z_start_mm=0.0)

    # 2. Dual tilt ears
    for x_start in (-x_out, x_in):
        builder.add_box_on_plane(
            "YZ",
            offset_mm=x_start,
            a_min_mm=-ear_y / 2.0,
            a_max_mm=ear_y / 2.0,
            b_min_mm=bz,
            b_max_mm=z_ear_top,
            depth_mm=ear_t,
            flip_dir=False,
        )

    # 3. 4 outer triangular gussets
    gx_out = bx / 2.0 - 2.0
    gz_top = bz + 24.0
    gt = 5.0
    for y_start in (-ear_y / 2.0 + 2.0, ear_y / 2.0 - 2.0 - gt):
        builder.add_polygon_boss_on_plane(
            "XZ",
            offset_mm=y_start,
            points_mm=[(x_out, bz), (gx_out, bz), (x_out, gz_top)],
            depth_mm=gt,
            flip_dir=False,
        )
        builder.add_polygon_boss_on_plane(
            "XZ",
            offset_mm=y_start,
            points_mm=[(-x_out, bz), (-gx_out, bz), (-x_out, gz_top)],
            depth_mm=gt,
            flip_dir=False,
        )

    # 4. 4x M5 base anchor holes
    hx = bx / 2.0 - 8.0
    hy = by / 2.0 - 10.0
    builder.add_through_holes(m5_d, centers_xy_mm=[(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)], z_top_mm=bz)

    # 5. M5 pivot hole + 0-45 deg tilt arc slot (-90 deg to -135 deg)
    builder.add_circle_cut_on_plane(
        "YZ",
        offset_mm=x_out + 2.0,
        centers_mm=[(0.0, z_pivot)],
        diameter_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )
    builder.add_arc_slot_cut_on_plane(
        "YZ",
        offset_mm=x_out + 2.0,
        center_mm=(0.0, z_pivot),
        radius_mm=arc_r,
        start_deg=-90.0 - float(cb["tilt_min_deg"]),
        end_deg=-90.0 - float(cb["tilt_max_deg"]),
        slot_width_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    builder.add_fillet(
        4.0,
        edge_points_mm=[
            (-bx / 2.0, -by / 2.0, bz / 2.0),
            (bx / 2.0, -by / 2.0, bz / 2.0),
            (bx / 2.0, by / 2.0, bz / 2.0),
            (-bx / 2.0, by / 2.0, bz / 2.0),
        ],
    )

    builder.rebuild()
    return {
        "part_name": "B1_06_Calib_Board_Base_Proto",
        "expected_size_xyz_mm": (bx, by, z_ear_top),
        "pivot_z_mm": z_pivot,
        "arc_radius_mm": arc_r,
    }


def build_calib_board_jaw(builder: ParametricPartBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Part 4B: Tilting bottom-edge clamping jaw for calibration chessboard (zero corner occlusion)."""
    tol = params["fdm_tolerances"]
    cb = params["calib_board_holder"]

    jaw_w = 71.2  # Fits cleanly inside 72.0 mm base ear span (0.4 mm/side gap)
    jaw_y = 20.0
    jaw_h = 38.0  # Gives 3.35 mm solid PLA wall between Z=22 pivot hole and Z=28 slot bottom
    slot_w = float(cb["board_thickness_mm"]) + 0.4  # Parameterized board thickness + tolerance
    slot_depth = float(cb["clamp_slot_depth_mm"])
    m3_d = 3.0 + float(tol["through_hole_clearance_mm"])
    m5_d = 5.0 + float(tol["through_hole_clearance_mm"])

    z_pivot = 22.0
    z_lock = z_pivot - 16.0  # 6.0 mm (matches Base arc_r = 16 mm)

    # 1. Main tilting jaw block
    builder.add_box(jaw_w, jaw_y, jaw_h, center_xy_mm=(0.0, 0.0), z_start_mm=0.0)

    # 2. Top board-edge retention slot (only grips bottom 10 mm edge, never covers chessboard pattern!)
    builder.add_groove(jaw_w + 2.0, slot_w, depth_mm=slot_depth, center_xy_mm=(0.0, 0.0), z_top_mm=jaw_h)

    # 3. Horizontal M5 pivot & tilt-lock through-holes
    builder.add_circle_cut_on_plane(
        "YZ",
        offset_mm=jaw_w / 2.0 + 2.0,
        centers_mm=[(0.0, z_pivot), (0.0, z_lock)],
        diameter_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 4. 2x rear M3 nylon thumbscrew holes pressing board gently against front lip
    z_thumb = jaw_h - slot_depth / 2.0
    builder.add_circle_cut_on_plane(
        "XZ",
        offset_mm=jaw_y / 2.0 + 2.0,
        centers_mm=[(-22.0, z_thumb), (22.0, z_thumb)],
        diameter_mm=m3_d,
        depth_mm=jaw_y / 2.0 + 2.0,
        through_all=False,
        cut_negative_normal=True,
    )

    builder.rebuild()
    return {
        "part_name": "B1_07_Calib_Board_Jaw_Proto",
        "expected_size_xyz_mm": (jaw_w, jaw_y, jaw_h),
        "board_slot_width_mm": slot_w,
        "pivot_z_mm": z_pivot,
        "lock_z_mm": z_lock,
    }


def build_printable_2040_beam(
    builder: ParametricPartBuilder,
    params: dict[str, Any],
    length_mm: float = 240.0,
) -> dict[str, Any]:
    """Part 3B: 100% 3D-printable PLA 2040-compatible structural beam (prints flat, 0 supports).

    Uses twin 6.2 mm x 2.0 mm alignment grooves (matching B1_01/B1_04 anti-rotation ribs)
    plus segmented M5 through-slots (with solid stiffening bridges) so standard M5x30 bolts
    + nuts clamp anywhere without needing fragile printed T-slot overhangs or T-nuts.
    """
    tol = params["fdm_tolerances"]
    ext = params["extrusion_2040"]

    w_y = float(ext["width_mm"])  # 40.0 mm
    t_z = float(ext["thickness_mm"])  # 20.0 mm
    slot_y = float(ext["slot_center_pitch_mm"]) / 2.0  # +/- 10.0 mm
    groove_w = float(ext["slot_opening_width_mm"]) + 0.2  # 6.2 mm (clear slip for 5.6 mm ribs)
    groove_d = 2.0
    m5_d = float(ext["fastener_bolt_d_mm"]) + float(tol["through_hole_clearance_mm"])

    # 1. Main 240 x 40 x 20 mm solid beam (Z in [0, 20])
    builder.add_box(length_mm, w_y, t_z, center_xy_mm=(0.0, 0.0), z_start_mm=0.0)

    # 2. Top-face twin 6.2 mm x 2.0 mm alignment grooves along X (Z in [18, 20])
    for sy in (-slot_y, slot_y):
        builder.add_groove(length_mm + 2.0, groove_w, depth_mm=groove_d, center_xy_mm=(0.0, sy), z_top_mm=t_z)

    # 3. Segmented M5 through-slots along X on both Y = +/-10 mm tracks
    #    3 segments leave solid stiffening bridges at X = +/-47.5 mm and both ends for high torsional rigidity
    half_l = length_mm / 2.0
    end_margin = 14.0
    seg_slots: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for sy in (-slot_y, slot_y):
        seg_slots.extend(
            [
                ((-half_l + end_margin, sy), (-56.0, sy)),
                ((-40.0, sy), (40.0, sy)),
                ((56.0, sy), (half_l - end_margin, sy)),
            ]
        )
    builder.add_straight_slot_cut_on_plane(
        "XY",
        offset_mm=t_z,
        slots_mm=seg_slots,
        slot_width_mm=m5_d,
        through_all=True,
    )

    # 4. End M5 holes on both +/- X ends for vertical foot socket clamping (X = +/- (half_l - 22))
    #    Already accessible through the outer slot segment [-106, -56] & [56, 106]!
    #    Add gentle 1.0 mm chamfers on the 4 longitudinal edges for comfortable handling & clean first layer
    builder.add_chamfer(
        1.0,
        edge_points_mm=[
            (0.0, -w_y / 2.0, t_z),
            (0.0, w_y / 2.0, t_z),
        ],
        angle_deg=45.0,
    )

    builder.rebuild()
    return {
        "part_name": "B1_08_Printable_2040_Beam_240mm_Proto",
        "expected_size_xyz_mm": (length_mm, w_y, t_z),
    }


def build_printable_2040_corner_bracket(builder: ParametricPartBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Part 3C: Heavy-duty gusseted 90-deg L-corner bracket for 3D-printable 2040 beams (0 supports)."""
    tol = params["fdm_tolerances"]
    ext = params["extrusion_2040"]

    w_y = float(ext["width_mm"])  # 40.0 mm
    slot_y = float(ext["slot_center_pitch_mm"]) / 2.0  # +/- 10.0 mm
    m5_d = float(ext["fastener_bolt_d_mm"]) + float(tol["through_hole_clearance_mm"])
    arm = 56.0  # 56 x 56 mm L-arms
    thick = 8.0
    gusset_t = 5.0

    # L-bracket in XZ plane:
    # - Horizontal flange: X in [0, arm], Z in [0, thick], Y in [-20, +20]
    # - Vertical flange  : X in [0, thick], Z in [0, arm], Y in [-20, +20]
    # 1. Horizontal arm
    builder.add_box_on_plane(
        "XY",
        offset_mm=0.0,
        a_min_mm=0.0,
        a_max_mm=arm,
        b_min_mm=-w_y / 2.0,
        b_max_mm=w_y / 2.0,
        depth_mm=thick,
        flip_dir=False,
    )

    # 2. Vertical arm
    builder.add_box_on_plane(
        "XY",
        offset_mm=thick,
        a_min_mm=0.0,
        a_max_mm=thick,
        b_min_mm=-w_y / 2.0,
        b_max_mm=w_y / 2.0,
        depth_mm=arm - thick,
        flip_dir=False,
    )

    # 3. Twin outer triangular stiffening gussets (at Y = -20..-15 and Y = +15..+20, leaving center open for bolts!)
    for y_start in (-w_y / 2.0, w_y / 2.0 - gusset_t):
        builder.add_polygon_boss_on_plane(
            "XZ",
            offset_mm=y_start,
            points_mm=[(thick, thick), (arm - 2.0, thick), (thick, arm - 2.0)],
            depth_mm=gusset_t,
            flip_dir=False,
        )

    # 4. Twin M5 through-slots on horizontal arm (X in [22, 44], Y = +/-10 mm)
    builder.add_straight_slot_cut_on_plane(
        "XY",
        offset_mm=thick + 1.0,
        slots_mm=[((22.0, -slot_y), (44.0, -slot_y)), ((22.0, slot_y), (44.0, slot_y))],
        slot_width_mm=m5_d,
        through_all=True,
    )

    # 5. Twin M5 through-slots on vertical arm (Z in [22, 44], Y = +/-10 mm)
    builder.add_straight_slot_cut_on_plane(
        "YZ",
        offset_mm=thick + 1.0,
        slots_mm=[((-slot_y, 22.0), (-slot_y, 44.0)), ((slot_y, 22.0), (slot_y, 44.0))],
        slot_width_mm=m5_d,
        through_all=True,
        cut_negative_normal=True,
    )

    # 6. Outer corner fillet along the 90-deg spine (X=0, Z=0)
    builder.add_fillet(3.0, edge_points_mm=[(0.0, 0.0, 0.0)])

    builder.rebuild()
    return {
        "part_name": "B1_09_Printable_2040_Corner_Bracket_Proto",
        "expected_size_xyz_mm": (arm, w_y, arm),
    }


def build_ref_2040_beam(builder: ParametricPartBuilder, length_mm: float = 300.0) -> dict[str, Any]:
    """Reference 2040 EU aluminum extrusion envelope (with twin 6 mm top/bottom T-slot channels)."""
    builder.add_box(length_mm, 40.0, 20.0, center_xy_mm=(0.0, 0.0), z_start_mm=-20.0)
    # Cut simplified 6 mm wide x 2.5 mm deep channels on top face (Z=0) so mounting ribs seat with zero interference!
    for sy in (-10.0, 10.0):
        builder.add_groove(length_mm + 2.0, 6.0, depth_mm=2.5, center_xy_mm=(0.0, sy), z_top_mm=0.0)
    builder.rebuild()
    return {"part_name": "B1_Ref_2040_Beam_300mm", "expected_size_xyz_mm": (length_mm, 40.0, 20.0)}


def build_ref_camera_body(builder: ParametricPartBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Reference envelope of Hikrobot MV-CS016-10UC + C-mount lens for assembly clearance checking."""
    cam = params["camera_mv_cs016_10uc"]
    w = float(cam["body_width_mm"])
    h = float(cam["body_height_mm"])
    l = float(cam["body_length_mm"])
    lens_d = float(cam["lens_outer_diameter_mm"])
    lens_l = float(cam["lens_length_mm"])

    # Camera body centered in X/Y, bottom sitting at Z=0
    builder.add_box(w, l, h, center_xy_mm=(0.0, 0.0), z_start_mm=0.0)
    # Front C-mount lens extending toward +Y (outward away from 2040 beam at +50 deg pitch)
    builder.add_circle_boss_on_plane(
        "XZ",
        offset_mm=l / 2.0,
        center_mm=(0.0, h / 2.0),
        diameter_mm=lens_d,
        depth_mm=lens_l,
        flip_dir=False,
    )
    builder.rebuild()
    return {"part_name": "B1_Ref_Camera_MV_CS016_Envelope", "expected_size_xyz_mm": (max(w, lens_d), l + lens_l, max(h, lens_d))}
