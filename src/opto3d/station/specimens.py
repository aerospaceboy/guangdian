"""Analytic verification artefacts from the released V3.5 specimen dimensions.

These definitions are used only for virtual image generation and verification.
The measurement path receives only the resulting sensor data.
"""

from __future__ import annotations

from math import acos, pi, sqrt
import numpy as np

GAUGE = "X02_HoleSlotGauge"
TWIN = "X03_FreeformTest"
VOLUMES = {
    GAUGE: pi * 40**2 * 120 - 5 * (2 * pi * 7.5**2 + 15 * 15 + 20 * 15),
    TWIN: pi * (45**2 * 45 + 32**2 * 20 + 16**2 * 35 + 14**2 * 30 - 9**2 * 8),
}


def _intersection(a, b, d):
    if a + b <= d:
        return 0.0
    if abs(a - b) >= d:
        return pi * min(a, b) ** 2
    return (
        a * a * acos((d * d + a * a - b * b) / (2 * d * a))
        + b * b * acos((d * d + b * b - a * a) / (2 * d * b))
        - 0.5 * sqrt((-d + a + b) * (d + a - b) * (d - a + b) * (d + a + b))
    )


def hidden_regions():
    # The left boss overhangs the middle tier. Both bosses also cover part
    # of the central recess. Neither gap is inferable from the upper envelope.
    skirt = pi * 16**2 - _intersection(16, 32, 18)
    gap = _intersection(9, 16, 18) + _intersection(9, 14, 18)
    return dict(skirt_area_mm2=skirt, covered_recess_mm2=gap, hidden_mm3=20 * skirt + 8 * gap)


def openings(x, y):
    return (
        (x * x + y * y < 7.5**2),
        ((x - 20) ** 2 + y * y < 7.5**2),
        (np.abs(x + 20) < 7.5) & (np.abs(y) < 7.5),
        (np.abs(x) < 10) & (np.abs(y - 22) < 7.5),
    )


def upper_surface(case, x, y):
    r2 = x * x + y * y
    if case == GAUGE:
        return np.where(
            r2 < 40**2, np.where(np.logical_or.reduce(openings(x, y)), 115.0, 120.0), 0.0
        )
    if case == TWIN:
        return np.select(
            [
                ((x + 18) ** 2 + y * y) < 16**2,
                ((x - 18) ** 2 + y * y) < 14**2,
                r2 < 9**2,
                r2 < 32**2,
                r2 < 45**2,
            ],
            [100.0, 95.0, 57.0, 65.0, 45.0],
            default=0.0,
        )
    raise ValueError(case)


def visible(case, x, y, z, eye):
    """Visibility of a top return to one source in object coordinates.

    Intersect the line of sight with each extrusion for z above the return.
    Wall returns themselves, diffuse scattering and underside reflections are
    deliberately not synthesized. Openings are convex and have disjoint rims.
    """
    x, y, z, ex, ey = np.broadcast_arrays(x, y, z, eye[0], eye[1])
    if eye[2] <= 120:
        raise ValueError("Virtual source must be above the specimen")
    ux = (ex - x) / (eye[2] - z)
    uy = (ey - y) / (eye[2] - z)
    length2 = ux * ux + uy * uy
    ok = np.ones_like(x, dtype=bool)

    def opaque(left, right, cx, radius):
        # Closest horizontal approach to an upright solid over the height range.
        ix = (z < right) & ok
        if not ix.any():
            return
        a = x[ix] - cx
        b = y[ix]
        t = -(a * ux[ix] + b * uy[ix]) / np.maximum(length2[ix], 1.0e-16)
        t = np.clip(t, np.maximum(0.0, left - z[ix]), right - z[ix])
        ok[ix] &= (a + ux[ix] * t) ** 2 + (b + uy[ix] * t) ** 2 >= radius**2

    if case == GAUGE:
        opaque(0.0, 115.0, 0.0, 40.0)
        # An exterior ray cannot enter a hole through the solid outside rim.
        outside = z == 0
        if outside.any():
            a = x[outside]
            b = y[outside]
            t = np.clip(
                -(a * ux[outside] + b * uy[outside]) / np.maximum(length2[outside], 1e-16),
                115.0,
                120.0,
            )
            ok[outside] &= (a + ux[outside] * t) ** 2 + (b + uy[outside] * t) ** 2 >= 40**2
        hole = z == 115
        if hole.any():
            u, v = x[hole], y[hole]
            ok[hole] &= np.logical_or.reduce(
                [
                    a & b
                    for a, b in zip(openings(u, v), openings(u + 5 * ux[hole], v + 5 * uy[hole]))
                ]
            )
    elif case == TWIN:
        opaque(0.0, 45.0, 0.0, 45.0)
        # The flat lower tier can only enter the annulus from its outer edge.
        floor = z == 57
        if floor.any():
            ok[floor] &= (x[floor] + 8 * ux[floor]) ** 2 + (y[floor] + 8 * uy[floor]) ** 2 < 9**2
        outer = z < 57
        if outer.any():
            a = x[outer]
            b = y[outer]
            t = np.clip(
                -(a * ux[outer] + b * uy[outer]) / np.maximum(length2[outer], 1e-16),
                45 - z[outer],
                65 - z[outer],
            )
            ok[outer] &= (a + ux[outer] * t) ** 2 + (b + uy[outer] * t) ** 2 >= 32**2
        opaque(65.0, 100.0, -18.0, 16.0)
        opaque(65.0, 95.0, 18.0, 14.0)
    else:
        raise ValueError(case)
    return ok


def observed(case, x, y, z, theta, laser, pupil):
    ok = np.ones(np.broadcast_shapes(np.shape(x), np.shape(y), np.shape(z)), bool)
    for point in (laser, pupil):
        c, s = np.cos(theta), np.sin(theta)
        eye = (c * point[0] + s * point[1], c * point[1] - s * point[0], point[2])
        ok &= visible(case, x, y, z, eye)
    return ok
