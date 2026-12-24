"""High-precision optical calibration target detection (chessboard & circle grids)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np


@dataclass(frozen=True)
class TargetSpec:
    """Geometric specification of a planar optical calibration target."""

    pattern: str = "chessboard"  # "chessboard", "circles_symmetric", "circles_asymmetric"
    cols: int = 11
    rows: int = 8
    square_size_mm: float = 10.0

    @classmethod
    def from_dict(cls, cfg: dict[str, Any]) -> "TargetSpec":
        t = cfg.get("target", cfg)
        return cls(
            pattern=str(t.get("pattern", cls.pattern)).lower(),
            cols=int(t.get("cols", cls.cols)),
            rows=int(t.get("rows", cls.rows)),
            square_size_mm=float(t.get("square_size_mm", cls.square_size_mm)),
        )


@dataclass
class TargetDetection:
    """Detected subpixel target features and sharpness metadata."""

    found: bool
    corners_px: np.ndarray  # float32 (N, 1, 2) OpenCV convention
    object_points_mm: np.ndarray  # float32 (N, 3)
    sharpness_laplacian: float
    hull_px: np.ndarray  # float32 (K, 2) convex hull of detected corners


def build_target_object_points(spec: TargetSpec) -> np.ndarray:
    """Build exact 3D planar object coordinates (Z=0) in millimeters."""
    if spec.cols < 3 or spec.rows < 3 or spec.square_size_mm <= 0:
        raise ValueError(f"Invalid target spec: {spec}")

    pts: list[tuple[float, float, float]] = []
    if spec.pattern in ("chessboard", "circles_symmetric"):
        for r in range(spec.rows):
            for c in range(spec.cols):
                pts.append((c * spec.square_size_mm, r * spec.square_size_mm, 0.0))
    elif spec.pattern == "circles_asymmetric":
        for r in range(spec.rows):
            for c in range(spec.cols):
                x = (2 * c + (r % 2)) * spec.square_size_mm
                y = r * spec.square_size_mm
                pts.append((x, y, 0.0))
    else:
        raise ValueError(f"Unsupported calibration pattern: '{spec.pattern}'")

    return np.asarray(pts, dtype=np.float32)


def _to_gray(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return image
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def detect_calibration_target(image: np.ndarray, spec: TargetSpec) -> TargetDetection:
    """Detect subpixel corners/centers on a planar optical calibration target."""
    gray = _to_gray(image)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    pattern_size = (spec.cols, spec.rows)
    obj_pts = build_target_object_points(spec)

    found = False
    corners: np.ndarray | None = None

    if spec.pattern == "chessboard":
        # Prefer sector-based detector (more accurate & robust on high-precision boards)
        if hasattr(cv2, "findChessboardCornersSB"):
            sb_flags = cv2.CALIB_CB_EXHAUSTIVE | cv2.CALIB_CB_ACCURACY
            found, corners = cv2.findChessboardCornersSB(gray, pattern_size, flags=sb_flags)
        if not found:
            cb_flags = cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE
            found, corners = cv2.findChessboardCorners(gray, pattern_size, flags=cb_flags)
            if found and corners is not None:
                criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 1e-4)
                corners = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), criteria)
    elif spec.pattern == "circles_symmetric":
        found, corners = cv2.findCirclesGrid(gray, pattern_size, flags=cv2.CALIB_CB_SYMMETRIC_GRID)
    elif spec.pattern == "circles_asymmetric":
        found, corners = cv2.findCirclesGrid(gray, pattern_size, flags=cv2.CALIB_CB_ASYMMETRIC_GRID)
    else:
        raise ValueError(f"Unsupported calibration pattern: '{spec.pattern}'")

    if not found or corners is None or len(corners) != len(obj_pts):
        return TargetDetection(
            found=False,
            corners_px=np.empty((0, 1, 2), dtype=np.float32),
            object_points_mm=obj_pts,
            sharpness_laplacian=sharpness,
            hull_px=np.empty((0, 2), dtype=np.float32),
        )

    corners_f32 = corners.reshape(-1, 1, 2).astype(np.float32)
    hull = cv2.convexHull(corners_f32.reshape(-1, 2)).reshape(-1, 2).astype(np.float32)
    return TargetDetection(
        found=True,
        corners_px=corners_f32,
        object_points_mm=obj_pts,
        sharpness_laplacian=sharpness,
        hull_px=hull,
    )


def filter_points_inside_target(
    points_xy: np.ndarray,
    hull_px: np.ndarray,
    inner_margin_px: float = 8.0,
) -> np.ndarray:
    """Return boolean mask of 2D image points lying strictly inside the target convex hull."""
    if len(points_xy) == 0 or len(hull_px) < 3:
        return np.zeros((len(points_xy),), dtype=bool)

    contour = hull_px.reshape(-1, 1, 2).astype(np.float32)
    keep = np.zeros((len(points_xy),), dtype=bool)
    for idx, (x, y) in enumerate(points_xy):
        # Positive signed distance means inside contour
        dist = cv2.pointPolygonTest(contour, (float(x), float(y)), True)
        if dist >= float(inner_margin_px):
            keep[idx] = True
    return keep


def draw_target_detection(image_bgr: np.ndarray, detection: TargetDetection, spec: TargetSpec) -> np.ndarray:
    """Render detected target corners and sharpness HUD onto a copy of the image."""
    vis = image_bgr.copy() if image_bgr.ndim == 3 else cv2.cvtColor(image_bgr, cv2.COLOR_GRAY2BGR)
    if detection.found:
        cv2.drawChessboardCorners(vis, (spec.cols, spec.rows), detection.corners_px, True)
        hull_i32 = np.round(detection.hull_px).astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(vis, [hull_i32], True, (0, 255, 255), 2, cv2.LINE_AA)
        status = f"TARGET LOCKED ({spec.cols}x{spec.rows}) | Sharpness={detection.sharpness_laplacian:.1f}"
        color = (0, 255, 0)
    else:
        status = f"TARGET NOT FOUND ({spec.pattern} {spec.cols}x{spec.rows}) | Sharpness={detection.sharpness_laplacian:.1f}"
        color = (0, 80, 255)

    cv2.putText(vis, status, (14, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(vis, status, (14, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.75, color, 2, cv2.LINE_AA)
    return vis
