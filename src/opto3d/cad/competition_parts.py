"""Competition 3D-printable parametric test parts with analytical ground-truth volume."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from opto3d.cad.part_builder import ParametricPartBuilder


@dataclass(frozen=True)
class TestMountSpec:
    """Parameters (mm) for the 3D-printable Opto3D laser & stage mount test part.

    Exercises all 8 required primitives:
    box, cylinder, ring, through-holes, blind hole, grooves, fillets, chamfer.
    """

    __test__ = False

    base_x_mm: float = 100.0
    base_y_mm: float = 80.0
    base_z_mm: float = 12.0
    column_diameter_mm: float = 50.0
    column_height_mm: float = 18.0
    ring_outer_diameter_mm: float = 50.0
    ring_inner_diameter_mm: float = 36.0
    ring_height_mm: float = 6.0
    mount_hole_diameter_mm: float = 5.2  # M5 3D-printed clearance hole
    mount_hole_offset_x_mm: float = 40.0
    mount_hole_offset_y_mm: float = 30.0
    blind_hole_diameter_mm: float = 16.0
    blind_hole_depth_mm: float = 15.0
    groove_width_x_mm: float = 16.0
    groove_length_y_mm: float = 30.0
    groove_depth_mm: float = 4.0
    groove_center_x_mm: float = 40.0
    corner_fillet_radius_mm: float = 4.0
    top_ring_chamfer_mm: float = 1.5

    @property
    def expected_size_xyz_mm(self) -> tuple[float, float, float]:
        total_z = self.base_z_mm + self.column_height_mm + self.ring_height_mm
        return (self.base_x_mm, self.base_y_mm, total_z)

    @property
    def analytical_volume_mm3(self) -> float:
        """Exact closed-form theoretical solid volume in mm^3."""
        v_box = self.base_x_mm * self.base_y_mm * self.base_z_mm
        r_col = self.column_diameter_mm / 2.0
        v_col = math.pi * (r_col ** 2) * self.column_height_mm

        r_out = self.ring_outer_diameter_mm / 2.0
        r_in = self.ring_inner_diameter_mm / 2.0
        v_ring = math.pi * (r_out ** 2 - r_in ** 2) * self.ring_height_mm

        r_th = self.mount_hole_diameter_mm / 2.0
        v_through_holes = 4.0 * math.pi * (r_th ** 2) * self.base_z_mm

        r_bh = self.blind_hole_diameter_mm / 2.0
        v_blind_hole = math.pi * (r_bh ** 2) * self.blind_hole_depth_mm

        v_grooves = 2.0 * (self.groove_width_x_mm * self.groove_length_y_mm * self.groove_depth_mm)

        rf = self.corner_fillet_radius_mm
        v_fillets = 4.0 * (rf ** 2) * (1.0 - math.pi / 4.0) * self.base_z_mm

        c = self.top_ring_chamfer_mm
        # 45-degree chamfer on outer circular rim of radius r_out: pi * c^2 * (r_out - c/3)
        v_chamfer = math.pi * (c ** 2) * (r_out - c / 3.0)

        return v_box + v_col + v_ring - v_through_holes - v_blind_hole - v_grooves - v_fillets - v_chamfer


def build_competition_test_mount(builder: ParametricPartBuilder, spec: TestMountSpec | None = None) -> TestMountSpec:
    """Build the 3D-printable Opto3D laser & stage mount test part using all 8 primitives."""
    s = spec or TestMountSpec()
    z_base_top = s.base_z_mm
    z_col_top = z_base_top + s.column_height_mm
    z_ring_top = z_col_top + s.ring_height_mm

    # 1. 长方体底座 (Box)
    builder.add_box(s.base_x_mm, s.base_y_mm, s.base_z_mm, center_xy_mm=(0.0, 0.0), z_start_mm=0.0)

    # 2. 中央载物台支撑圆柱体 (Cylinder)
    builder.add_cylinder(s.column_diameter_mm, s.column_height_mm, center_xy_mm=(0.0, 0.0), z_start_mm=z_base_top)

    # 3. 顶部中空定位圆环 (Ring)
    builder.add_ring(
        s.ring_outer_diameter_mm,
        s.ring_inner_diameter_mm,
        s.ring_height_mm,
        center_xy_mm=(0.0, 0.0),
        z_start_mm=z_col_top,
    )

    # 4. 四角 M5 安装通孔 (Through-holes)
    ox, oy = s.mount_hole_offset_x_mm, s.mount_hole_offset_y_mm
    builder.add_through_holes(
        s.mount_hole_diameter_mm,
        centers_xy_mm=[(-ox, -oy), (ox, -oy), (ox, oy), (-ox, oy)],
        z_top_mm=z_base_top,
    )

    # 5. 中央盲孔 (Blind hole)
    builder.add_blind_hole(
        s.blind_hole_diameter_mm,
        s.blind_hole_depth_mm,
        center_xy_mm=(0.0, 0.0),
        z_top_mm=z_col_top,
    )

    # 6. 左右双激光支架定位凹槽 (Grooves)
    builder.add_groove(
        s.groove_width_x_mm,
        s.groove_length_y_mm,
        s.groove_depth_mm,
        center_xy_mm=(-s.groove_center_x_mm, 0.0),
        z_top_mm=z_base_top,
    )
    builder.add_groove(
        s.groove_width_x_mm,
        s.groove_length_y_mm,
        s.groove_depth_mm,
        center_xy_mm=(s.groove_center_x_mm, 0.0),
        z_top_mm=z_base_top,
    )

    # 7. 底座四角竖直圆角 (Fillets)
    hx, hy, hz = s.base_x_mm / 2.0, s.base_y_mm / 2.0, s.base_z_mm / 2.0
    builder.add_fillet(
        s.corner_fillet_radius_mm,
        edge_points_mm=[(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)],
    )

    # 8. 顶部圆环外缘 45° 装配导向倒角 (Chamfer)
    r_out = s.ring_outer_diameter_mm / 2.0
    builder.add_chamfer(
        s.top_ring_chamfer_mm,
        edge_points_mm=[(r_out, 0.0, z_ring_top)],
        angle_deg=45.0,
    )

    builder.rebuild()
    return s
