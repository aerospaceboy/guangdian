"""A bounded preview of real table-frame points, independent of integration."""

from __future__ import annotations
from time import monotonic

import cv2
import numpy as np

from opto3d.reconstruction.fusion import rewind

MAX_POINTS = 90000


def thin(points, limit=MAX_POINTS):
    if len(points) > limit:
        points = points[np.linspace(0, len(points) - 1, limit, dtype=np.int64)]
    return np.ascontiguousarray(points, dtype=np.float32)


class LiveCloud:
    """Distribute a fixed rendering budget across the captured angles.

    No point selection here can affect the point cloud used for the volume.
    """

    def __init__(self, axis, positions, emit, limit=MAX_POINTS):
        self.axis = axis
        self.basis = axis.basis()
        self.emit = emit
        self.limit = limit
        self.quota = max(1, limit // max(1, 2 * positions))
        self.chunks = []
        self.last = 0.0

    def push(self, frame):
        if not self.emit:
            return
        p = rewind(thin(frame.points_mm, self.quota), frame.angle_deg, self.axis) @ self.basis.T
        ok = (
            np.isfinite(p).all(axis=1)
            & (p[:, 2] > 0.2)
            & (p[:, 2] < 125)
            & (np.hypot(*p[:, :2].T) < 95)
        )
        if ok.any():
            self.chunks.append(p[ok].astype(np.float32))
        now = monotonic()
        if self.chunks and now - self.last >= 0.14:
            self.flush()
            self.last = now

    def flush(self):
        if self.chunks and self.emit:
            self.emit(thin(np.vstack(self.chunks), self.limit))


def render_cloud(points, width, height, azimuth=-28.0, elevation=37.0, zoom=1.0):
    """Orthographic projection with an explicit depth buffer. Output is BGR."""
    w, h = int(width), int(height)
    if not (
        32 <= w <= 4096
        and 32 <= h <= 4096
        and np.isfinite([zoom, azimuth, elevation]).all()
        and 0.2 <= zoom <= 8
    ):
        raise ValueError("Invalid viewport")
    p = np.asarray(points, np.float32)
    if p.ndim != 2 or p.shape[1] != 3:
        raise ValueError("Expected XYZ")
    p = p[
        np.isfinite(p).all(1)
        & (p[:, 2] > 0.2)
        & (p[:, 2] < 125)
        & (p[:, 0] ** 2 + p[:, 1] ** 2 < 96**2)
    ]
    image = np.empty((h, w, 3), np.uint8)
    image[:] = np.linspace([44, 34, 20], [57, 46, 32], h).astype(np.uint8)[:, None, :]
    if not len(p):
        return image
    p = thin(p)
    a, e = np.deg2rad([azimuth, elevation])
    ca, sa, ce, se = np.cos(a), np.sin(a), np.cos(e), np.sin(e)
    # u to the right, v upwards and n towards the observer
    basis = np.asarray([[ca, sa, 0], [-sa * se, ca * se, ce], [sa * ce, -ca * ce, se]], np.float32)
    low, high = p.min(0), p.max(0)
    centre = (low + high) * 0.5
    size = max(np.hypot(*(high - low)[:2]), high[2] - low[2], 15.0)
    scale = 0.81 * min(w, h) * zoom / size

    def project(pts):
        u, v, n = ((pts - centre) @ basis.T).T
        return (
            np.rint(w * 0.5 + u * scale).astype(int),
            np.rint(h * 0.48 - v * scale).astype(int),
            n,
        )

    # A faint table grid helps distinguish tilt from actual surface relief.
    for s in range(-90, 91, 15):
        end = np.sqrt(90**2 - s * s)
        lines = np.array([[-end, s, 0], [end, s, 0], [s, -end, 0], [s, end, 0]], np.float32)
        x, y, _ = project(lines)
        for i in (0, 2):
            cv2.line(
                image,
                (int(x[i]), int(y[i])),
                (int(x[i + 1]), int(y[i + 1])),
                (72, 66, 50),
                1,
                cv2.LINE_AA,
            )
    x, y, z = project(p)
    valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    where = y[valid] * w + x[valid]
    depth = np.full(w * h, -np.inf, dtype=np.float32)
    np.maximum.at(depth, where, z[valid])
    visible = depth[where] == z[valid]
    intensity = np.clip(p[valid][visible, 2] / max(1, float(high[2])) * 230 + 25, 0, 255).astype(
        "uint8"
    )
    if intensity.size:
        colors = cv2.applyColorMap(intensity.reshape(-1, 1), cv2.COLORMAP_VIRIDIS)[:, 0, :]
        dots = np.zeros_like(image)
        dots.reshape(-1, 3)[where[visible]] = colors
        # Display footprint only. No pixels or mesh samples enter integration.
        radius = 1 if min(w, h) < 540 else 2
        if len(points) < 15000:
            radius = 2
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
        dots = cv2.dilate(dots, k)
        cv2.copyTo(dots, cv2.cvtColor(dots, cv2.COLOR_BGR2GRAY), image)
    origin = np.array([44, h - 38])
    for i, (name, c) in enumerate(
        [("X", (123, 144, 246)), ("Y", (185, 219, 130)), ("Z", (247, 192, 103))]
    ):
        d = basis[:2, i] * [26, -26]
        pt = tuple((origin + d).astype(int))
        cv2.arrowedLine(image, tuple(origin), pt, c, 1, cv2.LINE_AA, tipLength=0.25)
        cv2.putText(
            image,
            name,
            tuple((origin + d * 1.35 + [-4, 3]).astype(int)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.34,
            c,
            1,
            cv2.LINE_AA,
        )
    return image
