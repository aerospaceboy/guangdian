"""Fit a spindle in camera coordinates from ordered board corners or cylinder centers (mm)."""

from dataclasses import dataclass, asdict
from pathlib import Path
import numpy as np
import yaml
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from opto3d.utils.atomic import write_text


def unit(x):
    x = np.asarray(x, float)
    norm = np.linalg.norm(x)
    if x.shape != (3,) or not np.isfinite(norm) or norm < 1e-10:
        raise ValueError("Expected a nonzero finite 3-vector")
    return x / norm


def transverse(n):
    seed = np.eye(3)[np.argmin(np.abs(n))]
    return unit(seed - (seed @ n) * n)


@dataclass
class AxisCalibration:
    n: np.ndarray
    c: np.ndarray  # intersection of spindle and platform
    plane_normal: np.ndarray
    z0: float  # plane_normal dot X = z0
    axial_rmse_mm: float = 0.0
    radial_rmse_mm: float = 0.0
    tilt_deg: float = 0.0
    platform_rmse_mm: float = 0.0
    fit_rmse_mm: float = 0.0
    rotation_sign: int = 1  # map increasing step counts to right-handed angles about n

    def __post_init__(self):
        plane_norm = np.linalg.norm(self.plane_normal)
        self.n = unit(self.n)
        self.c = np.asarray(self.c, float)
        self.plane_normal = unit(self.plane_normal)
        self.z0 = float(self.z0 / plane_norm)
        residuals = [
            self.axial_rmse_mm,
            self.radial_rmse_mm,
            self.tilt_deg,
            self.platform_rmse_mm,
            self.fit_rmse_mm,
        ]
        if (
            self.rotation_sign not in (-1, 1)
            or not np.isfinite(residuals).all()
            or min(residuals) < 0
        ):
            raise ValueError("Invalid spindle metrics or direction")
        if (
            self.c.shape != (3,)
            or not np.isfinite(self.c).all()
            or not np.isclose(self.plane_normal @ self.c, self.z0, atol=1e-5, rtol=0)
        ):
            raise ValueError("Spindle origin must lie on the platform")
        if self.n @ self.plane_normal < 0.5:
            raise ValueError("Check direction of rotation and platform normal")

    def basis(self):
        x = transverse(self.plane_normal)
        return np.array([x, np.cross(self.plane_normal, x), self.plane_normal])

    def save(self, path):
        data = {
            k: v.tolist() if isinstance(v, np.ndarray) else float(v)
            for k, v in asdict(self).items()
        }
        data["rotation_sign"] = int(self.rotation_sign)
        return write_text(path, yaml.safe_dump(data, sort_keys=False))

    @classmethod
    def load(cls, path):
        return cls(**yaml.safe_load(Path(path).read_text("utf8")))


def calibrate_axis(angles_deg, tracks_mm, platform_mm, *, toward_camera=False):
    """tracks[view, landmark, xyz] with fixed correspondence, or one eccentric center per view.

    Positive angles obey the right-hand rule. Independently observe the unloaded platter.
    """
    theta = np.deg2rad(np.asarray(angles_deg, float))
    q = np.asarray(tracks_mm, float)
    if q.ndim == 2:
        q = q[:, None, :]
    plane = np.asarray(platform_mm, float)
    if (
        theta.ndim != 1
        or len(theta) < 6
        or q.ndim != 3
        or q.shape[0] != len(theta)
        or q.shape[2] != 3
        or q.shape[1] == 0
    ):
        raise ValueError("Need at least six matched angles and landmark tracks")
    if (
        plane.ndim != 2
        or plane.shape[1] != 3
        or len(plane) < 3
        or not all(np.isfinite(x).all() for x in (theta, q, plane))
    ):
        raise ValueError("Missing platform or non-finite calibration input")
    angles = np.unique(np.round(np.asarray(angles_deg, float) % 360, 7) % 360)
    if len(angles) < 6:
        raise ValueError("Need at least six distinct angles")
    angles = np.deg2rad(angles)
    if np.diff(np.r_[angles, angles[0] + 2 * np.pi]).max() > np.pi / 2 + 1e-8:
        raise ValueError("Insufficient 360-degree coverage")
    center = plane.mean(0)
    _, s, vt = np.linalg.svd(plane - center, full_matrices=False)
    if s[1] / np.sqrt(len(plane)) < 1:
        raise ValueError("Degenerate platform samples")
    normal = vt[-1]
    # Each circular orbit is affine in cos(theta), sin(theta). Its two harmonic
    # vectors give the oriented normal and a point on the spindle.
    X = np.column_stack((np.ones_like(theta), np.cos(theta), np.sin(theta)))
    offsets, u, w = np.linalg.lstsq(X, q.reshape(len(q), -1), rcond=None)[0].reshape(
        3, -1, 3
    )
    if np.max(np.linalg.norm(u, axis=1)) < 2:
        raise ValueError("Use an eccentric target with at least 2 mm radius")
    n0 = unit(np.cross(u, w).sum(0))
    if normal @ n0 < 0:
        normal = -normal
    if normal @ n0 < 0.5:
        raise ValueError("Axis and platform inconsistent")
    z0 = normal @ center
    c0 = offsets.mean(0)
    c0 += n0 * ((z0 - normal @ c0) / (normal @ n0))
    x = transverse(normal)
    axes = np.array([x, np.cross(normal, x)])

    def unpack(p):
        return unit(n0 + p[:2] @ axes), c0 + p[2:] @ axes

    def residual(p):
        n, c = unpack(p)
        inv = Rotation.from_rotvec(-theta[:, None] * n).as_matrix()
        base = np.einsum("nij,nkj->nki", inv, q - c)
        return (base - base.mean(0)).ravel()

    opt = least_squares(residual, np.zeros(4), loss="soft_l1", f_scale=0.05)
    if not opt.success or np.linalg.matrix_rank(opt.jac) < 4:
        raise ValueError("Unobservable spindle fit")
    n, c = unpack(opt.x)
    axial = (q - c) @ n
    radial = np.linalg.norm(q - c - axial[..., None] * n, axis=-1)

    def rms(a):
        return float(np.sqrt(np.mean(a * a)))

    # A camera above the table sees positive heights toward its optical centre.
    # Reversing the motor must reverse the angle sign, not turn the object upside down.
    sign = -1 if toward_camera and z0 > 0 else 1
    return AxisCalibration(
        n * sign,
        c,
        normal * sign,
        float(z0 * sign),
        rms(axial - axial.mean(0)),
        rms(radial - radial.mean(0)),
        float(np.degrees(np.arccos(np.clip(n @ normal, -1, 1)))),
        rms(plane @ normal - z0),
        rms(opt.fun),
        sign,
    )
