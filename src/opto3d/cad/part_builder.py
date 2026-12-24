"""Reusable parametric 3D modeling builder over SolidWorks COM API.

All public dimensions are accepted in MILLIMETERS (mm) and DEGREES (deg),
and converted strictly to SolidWorks internal SI units (meters / radians).

Supported primitives:
- add_box          : Rectangular prism (长方体)
- add_cylinder     : Solid cylinder (圆柱体)
- add_ring         : Hollow cylindrical ring (圆环)
- add_through_hole : Through-all circular hole (通孔)
- add_blind_hole   : Blind circular hole (盲孔)
- add_groove       : Rectangular slot / groove cut (凹槽)
- add_fillet       : Constant-radius edge fillet (圆角)
- add_chamfer      : Distance-angle edge chamfer (倒角)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from opto3d.cad.sw_constants import (
    SW_CHAMFER_ANGLE_DISTANCE,
    SW_CHAMFER_OPT_KEEP_FEATURE,
    SW_CHAMFER_OPT_TANGENT_PROPAGATION,
    SW_END_COND_BLIND,
    SW_END_COND_THROUGH_ALL,
    SW_FILLET_CONSTANT_RADIUS,
    SW_FILLET_OPT_KEEP_FEATURES,
    SW_FILLET_OPT_PROPAGATE,
    SW_FILLET_OPT_UNIFORM_RADIUS,
    SW_REF_PLANE_CONSTRAINT_DISTANCE,
    SW_REF_PLANE_CONSTRAINT_FLIP,
    SW_SOLID_BODY,
    deg_to_rad,
    m3_to_mm3,
    m_to_mm,
    mm_to_m,
)
from opto3d.cad.sw_session import SolidWorksError, SolidWorksSession, sw_get, vt_empty, vt_null_dispatch


@dataclass(frozen=True)
class ModelVerification:
    """Geometric and rebuild-health metrics extracted directly from a reopened SolidWorks part."""

    title: str
    solid_body_count: int
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]
    size_xyz_mm: tuple[float, float, float]
    volume_mm3: float
    surface_area_mm2: float
    center_of_mass_mm: tuple[float, float, float]
    feature_error_count: int = 0
    feature_errors: tuple[str, ...] = ()


class ParametricPartBuilder:
    """High-level parametric part builder supporting XY (Front), XZ (Top), and YZ (Right) planes in mm."""

    def __init__(self, session: SolidWorksSession, doc: Any) -> None:
        self._session = session
        self._doc = doc
        self._ext = doc.Extension
        self._fm = doc.FeatureManager
        self._sm = doc.SketchManager
        self._plane_cache: dict[tuple[str, float], str] = {}

        # Discover standard Front (XY), Top (XZ), Right (YZ) plane names regardless of UI language
        self._front_plane, self._top_plane, self._right_plane = self._discover_standard_planes()
        self._plane_cache[("XY", 0.0)] = self._front_plane
        self._plane_cache[("XZ", 0.0)] = self._top_plane
        self._plane_cache[("YZ", 0.0)] = self._right_plane

    @property
    def doc(self) -> Any:
        return self._doc

    @property
    def standard_planes(self) -> tuple[str, str, str]:
        return self._front_plane, self._top_plane, self._right_plane

    # ------------------------------------------------------------------
    # Plane & Sketch Helpers
    # ------------------------------------------------------------------
    def _discover_standard_planes(self) -> tuple[str, str, str]:
        """Find the first 3 RefPlane features (Front, Top, Right) independent of GB/EN locale."""
        ref_planes: list[str] = []
        feat = sw_get(self._doc, "FirstFeature")
        while feat is not None and len(ref_planes) < 3:
            type_name = str(sw_get(feat, "GetTypeName2"))
            if type_name == "RefPlane":
                ref_planes.append(str(sw_get(feat, "Name")))
            feat = sw_get(feat, "GetNextFeature")

        if len(ref_planes) < 3:
            raise SolidWorksError(f"Could not locate 3 standard reference planes (found: {ref_planes}).")
        return ref_planes[0], ref_planes[1], ref_planes[2]

    def get_or_create_plane(self, plane_type: str, offset_mm: float = 0.0) -> str:
        """Return a standard ('XY'=Front, 'XZ'=Top, 'YZ'=Right) or offset reference plane."""
        ptype = plane_type.upper()
        base_map = {"XY": self._front_plane, "XZ": self._top_plane, "YZ": self._right_plane}
        if ptype not in base_map:
            raise ValueError(f"Unsupported plane_type '{plane_type}'. Expected 'XY', 'XZ', or 'YZ'.")

        key = (ptype, round(float(offset_mm), 4))
        if key in self._plane_cache:
            return self._plane_cache[key]

        base_name = base_map[ptype]
        self._doc.ClearSelection2(True)
        ok = self._ext.SelectByID2(base_name, "PLANE", 0.0, 0.0, 0.0, False, 0, vt_null_dispatch(), 0)
        if not ok:
            raise SolidWorksError(f"Failed to select base plane '{base_name}'.")

        constraint = SW_REF_PLANE_CONSTRAINT_DISTANCE
        if key[1] < 0.0:
            constraint |= SW_REF_PLANE_CONSTRAINT_FLIP
        plane_feat = self._fm.InsertRefPlane(constraint, mm_to_m(abs(key[1])), 0, 0.0, 0, 0.0)
        if plane_feat is None:
            raise SolidWorksError(f"InsertRefPlane failed for {ptype} offset={key[1]} mm.")

        plane_name = str(sw_get(plane_feat, "Name"))
        self._plane_cache[key] = plane_name
        self._doc.ClearSelection2(True)
        return plane_name

    def get_or_create_xy_plane(self, z_mm: float) -> str:
        """Return the Front Plane (z=0) or an offset XY reference plane at z = z_mm."""
        return self.get_or_create_plane("XY", z_mm)

    def _begin_sketch_on_plane(self, plane_type: str, offset_mm: float = 0.0) -> str:
        plane_name = self.get_or_create_plane(plane_type, offset_mm)
        self._doc.ClearSelection2(True)
        ok = self._ext.SelectByID2(plane_name, "PLANE", 0.0, 0.0, 0.0, False, 0, vt_null_dispatch(), 0)
        if not ok:
            raise SolidWorksError(f"Failed to select sketch plane '{plane_name}' ({plane_type} @ {offset_mm} mm).")
        self._sm.InsertSketch(True)
        try:
            self._sm.AddToDB = True
            self._sm.DisplayWhenAdded = False
        except Exception:
            pass
        return plane_name

    def _begin_sketch_on_z(self, z_mm: float) -> str:
        return self._begin_sketch_on_plane("XY", z_mm)

    @staticmethod
    def _world_pair_to_sketch_uv(plane_type: str, a_mm: float, b_mm: float) -> tuple[float, float]:
        """Map intuitive model coordinates on each plane to SolidWorks sketch (u, v) in meters.

        - 'XY' (Front): input (x_mm, y_mm) -> sketch (u=+x, v=+y), normal=+Z
        - 'XZ' (Top)  : input (x_mm, z_mm) -> sketch (u=+x, v=-z), normal=+Y
        - 'YZ' (Right): input (y_mm, z_mm) -> sketch (u=-z, v=+y), normal=+X
        """
        ptype = plane_type.upper()
        if ptype == "XY":
            return mm_to_m(a_mm), mm_to_m(b_mm)
        if ptype == "XZ":
            return mm_to_m(a_mm), mm_to_m(-b_mm)
        if ptype == "YZ":
            return mm_to_m(-b_mm), mm_to_m(a_mm)
        raise ValueError(f"Unsupported plane_type '{plane_type}'.")

    def _finish_sketch_options(self) -> None:
        try:
            self._sm.AddToDB = False
            self._sm.DisplayWhenAdded = True
        except Exception:
            pass

    def _extrude_boss(self, depth_mm: float, flip_dir: bool = False, merge: bool = True) -> Any:
        if depth_mm <= 0:
            raise ValueError(f"Extrusion depth must be positive, got {depth_mm} mm.")
        self._finish_sketch_options()
        feat = self._fm.FeatureExtrusion2(
            True,  # Sd (single direction)
            False,  # Flip
            bool(flip_dir),  # Dir (False=+Z, True=-Z on Front Plane)
            SW_END_COND_BLIND,  # T1
            SW_END_COND_BLIND,  # T2
            mm_to_m(depth_mm),  # D1
            0.0,  # D2
            False,  # Dchk1
            False,  # Dchk2
            False,  # Ddir1
            False,  # Ddir2
            0.0,  # Dang1
            0.0,  # Dang2
            False,  # OffsetReverse1
            False,  # OffsetReverse2
            False,  # TranslateSurface1
            False,  # TranslateSurface2
            bool(merge),  # Merge
            True,  # UseFeatScope
            True,  # UseAutoSelect
            0,  # T0 (StartFromSketchPlane)
            0.0,  # StartOffset
            False,  # FlipStartOffset
        )
        if feat is None:
            raise SolidWorksError(f"FeatureExtrusion2 failed (depth={depth_mm} mm, flip_dir={flip_dir}).")
        self._doc.ClearSelection2(True)
        return feat

    def _extrude_cut(self, depth_mm: float | None, through_all: bool = False, cut_downward: bool = True) -> Any:
        """Cut into solid. On XY planes facing +Z, SolidWorks FeatureCut4 default Dir=False cuts along -Z."""
        self._finish_sketch_options()
        end_cond = SW_END_COND_THROUGH_ALL if through_all else SW_END_COND_BLIND
        cut_depth_m = 0.0 if through_all else mm_to_m(float(depth_mm or 0.0))
        if not through_all and cut_depth_m <= 0.0:
            raise ValueError(f"Blind cut depth must be positive, got {depth_mm} mm.")

        # SolidWorks FeatureCut4: Dir=False cuts along -Z (into material below plane), Dir=True flips to +Z
        dir_flip = not bool(cut_downward)

        feat = self._fm.FeatureCut4(
            True,  # Sd
            False,  # Flip (flip side to cut)
            dir_flip,  # Dir (False = -Z downward into solid, True = +Z upward)
            end_cond,  # T1
            SW_END_COND_BLIND,  # T2
            cut_depth_m,  # D1
            0.0,  # D2
            False,  # Dchk1
            False,  # Dchk2
            False,  # Ddir1
            False,  # Ddir2
            0.0,  # Dang1
            0.0,  # Dang2
            False,  # OffsetReverse1
            False,  # OffsetReverse2
            False,  # TranslateSurface1
            False,  # TranslateSurface2
            False,  # NormalCut
            True,  # UseFeatScope
            True,  # UseAutoSelect
            False,  # AssemblyFeatureScope
            False,  # AutoSelectComponents
            False,  # PropagateFeatureToParts
            0,  # T0
            0.0,  # StartOffset
            False,  # FlipStartOffset
            False,  # OptimizeGeometry
        )
        if feat is None:
            raise SolidWorksError(
                f"FeatureCut4 failed (through_all={through_all}, depth_mm={depth_mm}, cut_downward={cut_downward})."
            )
        self._doc.ClearSelection2(True)
        return feat

    # ------------------------------------------------------------------
    # Public Reusable Parametric Primitives (all dimensions in mm / deg)
    # ------------------------------------------------------------------
    def add_box(
        self,
        width_x_mm: float,
        length_y_mm: float,
        height_z_mm: float,
        center_xy_mm: tuple[float, float] = (0.0, 0.0),
        z_start_mm: float = 0.0,
        merge: bool = True,
    ) -> Any:
        """Create a rectangular prism (长方体) extruded along +Z from z_start_mm."""
        cx, cy = center_xy_mm
        x1, x2 = mm_to_m(cx - width_x_mm / 2.0), mm_to_m(cx + width_x_mm / 2.0)
        y1, y2 = mm_to_m(cy - length_y_mm / 2.0), mm_to_m(cy + length_y_mm / 2.0)

        self._begin_sketch_on_z(z_start_mm)
        self._sm.CreateCornerRectangle(x1, y1, 0.0, x2, y2, 0.0)
        return self._extrude_boss(height_z_mm, flip_dir=False, merge=merge)

    def add_cylinder(
        self,
        diameter_mm: float,
        height_z_mm: float,
        center_xy_mm: tuple[float, float] = (0.0, 0.0),
        z_start_mm: float = 0.0,
        merge: bool = True,
    ) -> Any:
        """Create a solid cylinder (圆柱体) extruded along +Z from z_start_mm."""
        cx, cy = mm_to_m(center_xy_mm[0]), mm_to_m(center_xy_mm[1])
        r = mm_to_m(diameter_mm / 2.0)

        self._begin_sketch_on_z(z_start_mm)
        self._sm.CreateCircleByRadius(cx, cy, 0.0, r)
        return self._extrude_boss(height_z_mm, flip_dir=False, merge=merge)

    def add_ring(
        self,
        outer_diameter_mm: float,
        inner_diameter_mm: float,
        height_z_mm: float,
        center_xy_mm: tuple[float, float] = (0.0, 0.0),
        z_start_mm: float = 0.0,
        merge: bool = True,
    ) -> Any:
        """Create a hollow cylindrical ring (圆环) extruded along +Z from z_start_mm."""
        if inner_diameter_mm <= 0 or outer_diameter_mm <= inner_diameter_mm:
            raise ValueError(
                f"Invalid ring diameters: outer={outer_diameter_mm} mm, inner={inner_diameter_mm} mm."
            )
        cx, cy = mm_to_m(center_xy_mm[0]), mm_to_m(center_xy_mm[1])
        r_out = mm_to_m(outer_diameter_mm / 2.0)
        r_in = mm_to_m(inner_diameter_mm / 2.0)

        self._begin_sketch_on_z(z_start_mm)
        self._sm.CreateCircleByRadius(cx, cy, 0.0, r_out)
        self._sm.CreateCircleByRadius(cx, cy, 0.0, r_in)
        return self._extrude_boss(height_z_mm, flip_dir=False, merge=merge)

    def add_through_hole(
        self,
        diameter_mm: float,
        center_xy_mm: tuple[float, float],
        z_top_mm: float,
        cut_downward: bool = True,
    ) -> Any:
        """Create a single circular through-hole (通孔) starting at z_top_mm."""
        return self.add_through_holes(diameter_mm, [center_xy_mm], z_top_mm, cut_downward=cut_downward)

    def add_through_holes(
        self,
        diameter_mm: float,
        centers_xy_mm: Iterable[tuple[float, float]],
        z_top_mm: float,
        cut_downward: bool = True,
    ) -> Any:
        """Create one or more identical circular through-holes (通孔阵列) in one cut feature."""
        centers = list(centers_xy_mm)
        if not centers:
            raise ValueError("centers_xy_mm must not be empty.")
        r = mm_to_m(diameter_mm / 2.0)

        self._begin_sketch_on_z(z_top_mm)
        for cx_mm, cy_mm in centers:
            self._sm.CreateCircleByRadius(mm_to_m(cx_mm), mm_to_m(cy_mm), 0.0, r)
        return self._extrude_cut(depth_mm=None, through_all=True, cut_downward=cut_downward)

    def add_blind_hole(
        self,
        diameter_mm: float,
        depth_mm: float,
        center_xy_mm: tuple[float, float],
        z_top_mm: float,
        cut_downward: bool = True,
    ) -> Any:
        """Create a circular blind hole (盲孔) cut to exact depth_mm from z_top_mm."""
        r = mm_to_m(diameter_mm / 2.0)
        cx, cy = mm_to_m(center_xy_mm[0]), mm_to_m(center_xy_mm[1])

        self._begin_sketch_on_z(z_top_mm)
        self._sm.CreateCircleByRadius(cx, cy, 0.0, r)
        return self._extrude_cut(depth_mm=depth_mm, through_all=False, cut_downward=cut_downward)

    def add_groove(
        self,
        width_x_mm: float,
        length_y_mm: float,
        depth_mm: float,
        center_xy_mm: tuple[float, float],
        z_top_mm: float,
        cut_downward: bool = True,
    ) -> Any:
        """Create a rectangular groove / pocket cut (凹槽) from z_top_mm."""
        cx, cy = center_xy_mm
        x1, x2 = mm_to_m(cx - width_x_mm / 2.0), mm_to_m(cx + width_x_mm / 2.0)
        y1, y2 = mm_to_m(cy - length_y_mm / 2.0), mm_to_m(cy + length_y_mm / 2.0)

        self._begin_sketch_on_z(z_top_mm)
        self._sm.CreateCornerRectangle(x1, y1, 0.0, x2, y2, 0.0)
        return self._extrude_cut(depth_mm=depth_mm, through_all=False, cut_downward=cut_downward)

    def _select_edges_by_points(
        self,
        edge_points_mm: Iterable[tuple[float, float, float]],
        mark: int = 1,
        tolerance_mm: float = 0.5,
    ) -> int:
        """Select B-Rep edges by exact 3D closest-point matching (100% viewport/occlusion independent)."""
        targets = list(edge_points_mm)
        if not targets:
            raise ValueError("edge_points_mm must contain at least one 3D pick point.")

        bodies = self._doc.GetBodies2(SW_SOLID_BODY, True)
        if not bodies:
            raise SolidWorksError("No solid bodies available to select edges from.")

        all_edges: list[Any] = []
        for body in bodies:
            edges = sw_get(body, "GetEdges")
            if edges:
                all_edges.extend(edges)
        if not all_edges:
            raise SolidWorksError("Solid body contains no selectable B-Rep edges.")

        sel_mgr = self._doc.SelectionManager
        sel_data = sw_get(sel_mgr, "CreateSelectData")
        sel_data.Mark = int(mark)

        self._doc.ClearSelection2(True)
        tol_m = mm_to_m(tolerance_mm)
        selected_count = 0

        for idx, (x_mm, y_mm, z_mm) in enumerate(targets):
            tx, ty, tz = mm_to_m(x_mm), mm_to_m(y_mm), mm_to_m(z_mm)
            best_edge = None
            best_dist = float("inf")

            for edge in all_edges:
                cp = edge.GetClosestPointOn(tx, ty, tz)
                if cp is None or len(cp) < 3:
                    continue
                dist = math.sqrt((cp[0] - tx) ** 2 + (cp[1] - ty) ** 2 + (cp[2] - tz) ** 2)
                if dist < best_dist:
                    best_dist = dist
                    best_edge = edge

            if best_edge is None or best_dist > tol_m:
                raise SolidWorksError(
                    f"No B-Rep edge found within {tolerance_mm} mm of ({x_mm}, {y_mm}, {z_mm}) mm "
                    f"(nearest={m_to_mm(best_dist):.4f} mm)."
                )

            ok = best_edge.Select4(idx > 0, sel_data)
            if not ok:
                raise SolidWorksError(f"B-Rep edge Select4 failed near ({x_mm}, {y_mm}, {z_mm}) mm.")
            selected_count += 1

        return selected_count

    def add_fillet(
        self,
        radius_mm: float,
        edge_points_mm: Iterable[tuple[float, float, float]],
    ) -> Any:
        """Apply a constant-radius fillet (圆角) to the specified edges using exact SW2024 FeatureFillet3."""
        if radius_mm <= 0:
            raise ValueError(f"Fillet radius must be positive, got {radius_mm} mm.")
        self._select_edges_by_points(edge_points_mm, mark=1)
        options = SW_FILLET_OPT_PROPAGATE | SW_FILLET_OPT_UNIFORM_RADIUS | SW_FILLET_OPT_KEEP_FEATURES
        empty = vt_empty()
        feat = self._fm.FeatureFillet3(
            options,  # Options
            mm_to_m(radius_mm),  # R1
            0.0,  # R2
            0.0,  # Rho
            SW_FILLET_CONSTANT_RADIUS,  # Ftyp
            0,  # OverflowType (swFilletOverFlowType_Default)
            0,  # ConicRhoType
            empty,  # Radii
            empty,  # Dist2Arr
            empty,  # RhoArr
            empty,  # SetBackDistances
            empty,  # PointRadiusArray
            empty,  # PointDist2Array
            empty,  # PointRhoArray
        )
        if feat is None:
            raise SolidWorksError(f"FeatureFillet3 failed for radius={radius_mm} mm.")
        self._doc.ClearSelection2(True)
        return feat

    def add_chamfer(
        self,
        distance_mm: float,
        edge_points_mm: Iterable[tuple[float, float, float]],
        angle_deg: float = 45.0,
    ) -> Any:
        """Apply a distance-angle chamfer (倒角) to the specified edges."""
        if distance_mm <= 0:
            raise ValueError(f"Chamfer distance must be positive, got {distance_mm} mm.")
        self._select_edges_by_points(edge_points_mm, mark=1)
        options = SW_CHAMFER_OPT_TANGENT_PROPAGATION | SW_CHAMFER_OPT_KEEP_FEATURE
        feat = self._fm.InsertFeatureChamfer(
            options,
            SW_CHAMFER_ANGLE_DISTANCE,
            mm_to_m(distance_mm),
            deg_to_rad(angle_deg),
            0.0,
            0.0,
            0.0,
            0.0,
        )
        if feat is None:
            raise SolidWorksError(
                f"InsertFeatureChamfer failed (distance={distance_mm} mm, angle={angle_deg} deg)."
            )
        self._doc.ClearSelection2(True)
        return feat

    # ------------------------------------------------------------------
    # Multi-plane Primitives (Gussets, Slots, Side Holes, Rings on XY/XZ/YZ)
    # ------------------------------------------------------------------
    def add_polygon_boss_on_plane(
        self,
        plane_type: str,
        offset_mm: float,
        points_mm: Iterable[tuple[float, float]],
        depth_mm: float,
        flip_dir: bool = False,
        merge: bool = True,
    ) -> Any:
        """Extrude a closed polygon (e.g., triangular gusset rib / L-bracket) on XY, XZ, or YZ plane."""
        pts = list(points_mm)
        if len(pts) < 3:
            raise ValueError("Polygon requires at least 3 vertices.")
        self._begin_sketch_on_plane(plane_type, offset_mm)
        uv = [self._world_pair_to_sketch_uv(plane_type, a, b) for a, b in pts]
        for i in range(len(uv)):
            u1, v1 = uv[i]
            u2, v2 = uv[(i + 1) % len(uv)]
            self._sm.CreateLine(u1, v1, 0.0, u2, v2, 0.0)
        return self._extrude_boss(depth_mm, flip_dir=flip_dir, merge=merge)

    def add_box_on_plane(
        self,
        plane_type: str,
        offset_mm: float,
        a_min_mm: float,
        a_max_mm: float,
        b_min_mm: float,
        b_max_mm: float,
        depth_mm: float,
        flip_dir: bool = False,
        merge: bool = True,
    ) -> Any:
        """Extrude a rectangle defined by explicit coordinate bounds on XY, XZ, or YZ."""
        u1, v1 = self._world_pair_to_sketch_uv(plane_type, a_min_mm, b_min_mm)
        u2, v2 = self._world_pair_to_sketch_uv(plane_type, a_max_mm, b_max_mm)
        self._begin_sketch_on_plane(plane_type, offset_mm)
        self._sm.CreateCornerRectangle(u1, v1, 0.0, u2, v2, 0.0)
        return self._extrude_boss(depth_mm, flip_dir=flip_dir, merge=merge)

    def add_rect_cut_on_plane(
        self,
        plane_type: str,
        offset_mm: float,
        a_min_mm: float,
        a_max_mm: float,
        b_min_mm: float,
        b_max_mm: float,
        depth_mm: float | None = None,
        through_all: bool = False,
        cut_negative_normal: bool = True,
    ) -> Any:
        """Cut a rectangular slot/gap/pocket on XY, XZ, or YZ plane."""
        u1, v1 = self._world_pair_to_sketch_uv(plane_type, a_min_mm, b_min_mm)
        u2, v2 = self._world_pair_to_sketch_uv(plane_type, a_max_mm, b_max_mm)
        self._begin_sketch_on_plane(plane_type, offset_mm)
        self._sm.CreateCornerRectangle(u1, v1, 0.0, u2, v2, 0.0)
        return self._extrude_cut(depth_mm=depth_mm, through_all=through_all, cut_downward=cut_negative_normal)

    def add_circle_boss_on_plane(
        self,
        plane_type: str,
        offset_mm: float,
        center_mm: tuple[float, float],
        diameter_mm: float,
        depth_mm: float,
        inner_diameter_mm: float | None = None,
        flip_dir: bool = False,
        merge: bool = True,
    ) -> Any:
        """Extrude a solid cylinder or hollow ring on XY, XZ, or YZ plane."""
        u, v = self._world_pair_to_sketch_uv(plane_type, center_mm[0], center_mm[1])
        self._begin_sketch_on_plane(plane_type, offset_mm)
        self._sm.CreateCircleByRadius(u, v, 0.0, mm_to_m(diameter_mm / 2.0))
        if inner_diameter_mm is not None and inner_diameter_mm > 0:
            self._sm.CreateCircleByRadius(u, v, 0.0, mm_to_m(inner_diameter_mm / 2.0))
        return self._extrude_boss(depth_mm, flip_dir=flip_dir, merge=merge)

    def add_circle_cut_on_plane(
        self,
        plane_type: str,
        offset_mm: float,
        centers_mm: Iterable[tuple[float, float]],
        diameter_mm: float,
        depth_mm: float | None = None,
        through_all: bool = True,
        cut_negative_normal: bool = True,
    ) -> Any:
        """Cut one or more circular holes on XY, XZ, or YZ plane."""
        centers = list(centers_mm)
        if not centers:
            raise ValueError("centers_mm must not be empty.")
        r = mm_to_m(diameter_mm / 2.0)
        self._begin_sketch_on_plane(plane_type, offset_mm)
        for a, b in centers:
            u, v = self._world_pair_to_sketch_uv(plane_type, a, b)
            self._sm.CreateCircleByRadius(u, v, 0.0, r)
        return self._extrude_cut(depth_mm=depth_mm, through_all=through_all, cut_downward=cut_negative_normal)

    def add_straight_slot_cut_on_plane(
        self,
        plane_type: str,
        offset_mm: float,
        slots_mm: Iterable[tuple[tuple[float, float], tuple[float, float]]],
        slot_width_mm: float,
        depth_mm: float | None = None,
        through_all: bool = True,
        cut_negative_normal: bool = True,
    ) -> Any:
        """Cut one or more rounded straight adjustment slots (长腰孔) on XY, XZ, or YZ plane."""
        slot_list = list(slots_mm)
        if not slot_list:
            raise ValueError("slots_mm must not be empty.")
        w_m = mm_to_m(slot_width_mm)
        self._begin_sketch_on_plane(plane_type, offset_mm)
        for (a1, b1), (a2, b2) in slot_list:
            u1, v1 = self._world_pair_to_sketch_uv(plane_type, a1, b1)
            u2, v2 = self._world_pair_to_sketch_uv(plane_type, a2, b2)
            # SlotCreationType=0 (swSketchSlotCreationType_line), SlotLengthType=0 (center-to-center)
            self._sm.CreateSketchSlot(0, 0, w_m, u1, v1, 0.0, u2, v2, 0.0, 0.0, 0.0, 0.0, 1, False)
        return self._extrude_cut(depth_mm=depth_mm, through_all=through_all, cut_downward=cut_negative_normal)

    def add_arc_slot_cut_on_plane(
        self,
        plane_type: str,
        offset_mm: float,
        center_mm: tuple[float, float],
        radius_mm: float,
        start_deg: float,
        end_deg: float,
        slot_width_mm: float,
        depth_mm: float | None = None,
        through_all: bool = True,
        cut_negative_normal: bool = True,
    ) -> Any:
        """Cut a curved 3-point arc slot (弧形俯仰锁紧槽) on XY, XZ, or YZ plane with zero direction ambiguity."""
        ca, cb = center_mm
        mid_deg = 0.5 * (start_deg + end_deg)
        a1 = ca + radius_mm * math.cos(math.radians(start_deg))
        b1 = cb + radius_mm * math.sin(math.radians(start_deg))
        a2 = ca + radius_mm * math.cos(math.radians(end_deg))
        b2 = cb + radius_mm * math.sin(math.radians(end_deg))
        am = ca + radius_mm * math.cos(math.radians(mid_deg))
        bm = cb + radius_mm * math.sin(math.radians(mid_deg))

        u1, v1 = self._world_pair_to_sketch_uv(plane_type, a1, b1)
        u2, v2 = self._world_pair_to_sketch_uv(plane_type, a2, b2)
        um, vm = self._world_pair_to_sketch_uv(plane_type, am, bm)

        self._begin_sketch_on_plane(plane_type, offset_mm)
        # swSketchSlotCreationType_3pointarc = 3 (start, end, midpoint on arc -> unambiguous short arc!)
        self._sm.CreateSketchSlot(
            3, 0, mm_to_m(slot_width_mm), u1, v1, 0.0, u2, v2, 0.0, um, vm, 0.0, 1, False
        )
        return self._extrude_cut(depth_mm=depth_mm, through_all=through_all, cut_downward=cut_negative_normal)

    def rebuild(self) -> None:
        """Force full geometric rebuild."""
        self._doc.ForceRebuild3(False)

    # ------------------------------------------------------------------
    # Verification & Inspection (works on freshly opened documents too)
    # ------------------------------------------------------------------
    @staticmethod
    def check_feature_errors(doc: Any) -> list[str]:
        """Walk every feature in the FeatureManager tree and report any rebuild errors."""
        errors: list[str] = []
        feat = sw_get(doc, "FirstFeature")
        while feat is not None:
            try:
                res = feat.GetErrorCode2(False)
                # GetErrorCode2 returns errorCode (int) or (errorCode, isWarning) depending on binding
                err_code = res[0] if isinstance(res, tuple) else int(res)
                if err_code != 0:
                    fname = str(sw_get(feat, "Name"))
                    ftype = str(sw_get(feat, "GetTypeName2"))
                    errors.append(f"{fname} ({ftype}): error_code={err_code}")
            except Exception:
                pass
            feat = sw_get(feat, "GetNextFeature")
        return errors

    @staticmethod
    def verify_part_document(doc: Any) -> ModelVerification:
        """Query solid body count, bounding box (mm), volume (mm^3), COM, and feature errors via API."""
        doc.ForceRebuild3(False)
        title = str(sw_get(doc, "GetTitle"))
        feat_errors = ParametricPartBuilder.check_feature_errors(doc)

        bodies = doc.GetBodies2(SW_SOLID_BODY, True)
        body_count = len(bodies) if bodies is not None else 0

        box = doc.GetPartBox(True)
        if box is None or len(box) != 6:
            raise SolidWorksError(f"GetPartBox failed for '{title}'.")
        xmin, ymin, zmin, xmax, ymax, zmax = (m_to_mm(v) for v in box)
        size_xyz = (xmax - xmin, ymax - ymin, zmax - zmin)

        mp = sw_get(doc.Extension, "CreateMassProperty2")
        if mp is None:
            mp = sw_get(doc.Extension, "CreateMassProperty")
        if mp is None:
            raise SolidWorksError(f"CreateMassProperty failed for '{title}'.")
        try:
            mp.UseSystemUnits = True
            sw_get(mp, "Recalculate")
        except Exception:
            pass

        vol_mm3 = m3_to_mm3(float(sw_get(mp, "Volume")))
        area_mm2 = float(sw_get(mp, "SurfaceArea")) * 1e6
        com_raw = sw_get(mp, "CenterOfMass")
        com_mm = (m_to_mm(com_raw[0]), m_to_mm(com_raw[1]), m_to_mm(com_raw[2]))

        return ModelVerification(
            title=title,
            solid_body_count=body_count,
            bbox_min_mm=(xmin, ymin, zmin),
            bbox_max_mm=(xmax, ymax, zmax),
            size_xyz_mm=size_xyz,
            volume_mm3=vol_mm3,
            surface_area_mm2=area_mm2,
            center_of_mass_mm=com_mm,
            feature_error_count=len(feat_errors),
            feature_errors=tuple(feat_errors),
        )
