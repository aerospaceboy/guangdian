"""Offline cross-validation on new shapes with a separate forward image model.

Use bilinear splatting of a projected curve and an isotropic optical PSF rather
than drawing a vertical Gaussian in each column. Truth is compared only after
the evaluation call. No measurements or physical devices are required.
"""

from __future__ import annotations
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
from time import perf_counter

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from opto3d.simulation import geometry
from opto3d.scanning.manifest import reconstruct
from opto3d.scanning.calibrations import Rig, CalibrationStore
from opto3d.scanning.analysis import evaluate
from opto3d.utils.atomic import write_json
from verify_image_scan import run as estimate_rig

# Radii and wall positions intentionally differ from the desktop demo objects.
# Arbitrary subpixel shifts, rotation, brightness, optical blur and a dark texture.
OBJECTS = {
    "block": (82.7 * 59.3 * 47.35, 21.0, 7.35, -3.54),
    "disc": (np.pi * 33.7**2 * 72.6, 73.0, -10.17, 7.41),
    "recesses": (
        85.4 * 62.6 * 56.5 - np.pi * 7.95**2 * 6.25 - 17.6 * 21.2 * 4.8,
        33.0,
        -4.13,
        2.82,
    ),
    "annulus": (np.pi * (41.25**2 - 9.3**2) * 77.85, 119.0, 8.45, -4.21),
    "ellipse": (np.pi * 47.75 * 34.35 * 52.7, 48.0, -5.31, -3.93),
}


def elevations(name, x, y, phase=0.0):
    _, angle, dx, dy = OBJECTS[name]
    a = np.deg2rad(angle + phase)
    x, y = x - dx, y - dy
    u = x * np.cos(a) + y * np.sin(a)
    v = y * np.cos(a) - x * np.sin(a)
    if name == "block":
        return np.where((abs(u) < 82.7 / 2) & (abs(v) < 59.3 / 2), 47.35, 0.0)
    if name == "disc":
        return np.where(u * u + v * v < 33.7**2, 72.6, 0.0)
    if name == "annulus":
        return np.where(
            (u * u + v * v < 41.25**2) & ((u - 6.35) ** 2 + (v + 7.1) ** 2 > 9.3**2), 77.85, 0.0
        )
    if name == "recesses":
        in_slot = (abs(u + 19.35) < 8.8) & (abs(v - 2.45) < 10.6)
        in_hole = (u - 14.75) ** 2 + (v + 6.55) ** 2 < 7.95**2
        top = 56.5 - 6.25 * in_hole - 4.8 * in_slot
        return np.where((abs(u) < 85.4 / 2) & (abs(v) < 62.6 / 2), top, 0.0)
    # Odd deviations over an ellipse have exactly zero integral.
    ripple = (
        52.7 + 10.3 * np.sin(u / 12.4) + 6.7 * np.sin(v / 10.2) * np.cos(u / 13.8) + 0.002 * u * v
    )
    return np.where((u / 47.75) ** 2 + (v / 34.35) ** 2 < 1, ripple, 0.0)


class Frames:
    def __init__(self, seed, phase=0.0):
        cfg, self.camera, self.rotation, self.origin, _ = geometry()
        self.phase = phase
        self.rays = []
        for key in ("A", "B"):
            source = np.array(cfg[key])
            line = source[:2] / np.linalg.norm(source[:2])
            self.rays.append((line, source))
        self.r = np.arange(-94.7, 94.7, 0.045)
        self.dark = np.random.default_rng(seed).integers(
            16, 30, size=(self.camera.image_height, self.camera.image_width, 3), dtype=np.uint8
        )
        self.seed = seed

    def lit(self, name, angle, channel):
        rng = np.random.default_rng(self.seed + channel + int(100 * angle))
        v, laser = self.rays[channel]
        a = np.deg2rad(angle)
        X, Y = self.r * v[0], self.r * v[1]
        x, y = X * np.cos(a) + Y * np.sin(a), Y * np.cos(a) - X * np.sin(a)
        z = elevations(name, x, y, self.phase)
        visible = np.ones(len(x), bool)
        if name == "recesses":
            pits = (z > 0) & (z < 56.5)
            for origin in (laser, self.origin):
                u = (56.5 - z) / (origin[2] - z)
                qx = X + u * (origin[0] - X)
                qy = Y + u * (origin[1] - Y)
                edge = elevations(
                    name,
                    qx * np.cos(a) + qy * np.sin(a),
                    qy * np.cos(a) - qx * np.sin(a),
                    self.phase,
                )
                visible &= (~pits) | (edge == z)
        return self.render(X, Y, z, visible, a, channel, rng)

    def render(self, X, Y, z, visible, a, channel, rng, *, gain=1.0, noise_level=3):
        """Project a sampled profile without joining gaps or depth discontinuities."""
        world = np.column_stack((X, Y, z))
        cam = (world - self.origin) @ self.rotation.T
        uv = cv2.projectPoints(
            cam, np.zeros(3), np.zeros(3), self.camera.camera_matrix, self.camera.dist_coeffs
        )[0].reshape(-1, 2)
        # Integrate projected arc length. No line segment across a depth jump or occultation.
        ds = np.linalg.norm(np.diff(uv, axis=0), axis=1)
        ds[(ds > 1.25) | ~visible[1:] | ~visible[:-1]] = 0.0
        weights = (np.r_[ds, 0.0] + np.r_[0.0, ds]) * 0.5
        weights *= 0.88 + 0.09 * np.sin((self.r + 11 * channel) / 8.0) + 0.03 * np.cos(self.r / 5.0)
        u0, v0 = np.floor(uv.min(0)).astype(int) - 16
        w, h = np.ceil(uv.max(0)).astype(int) - [u0, v0] + 17
        if min(u0, v0) < 0 or u0 + w > self.dark.shape[1] or v0 + h > self.dark.shape[0]:
            raise ValueError("Projected trajectory outside field")
        px, py = (uv - [u0, v0]).T
        j, i = px.astype(int), py.astype(int)
        fx, fy = px - j, py - i
        base = i * w + j
        raster = np.zeros(h * w, np.float32)
        for delta, weight in (
            (0, (1 - fx) * (1 - fy)),
            (1, fx * (1 - fy)),
            (w, (1 - fx) * fy),
            (w + 1, fx * fy),
        ):
            np.add.at(raster, base + delta, (weights * weight).astype(np.float32))
        sigma = 1.94 + 0.30 * np.cos(2 * a + 0.4 * channel + self.phase)
        signal = cv2.GaussianBlur(raster.reshape(h, w), (0, 0), sigma)
        signal *= np.float32(np.sqrt(2 * np.pi) * sigma * (167 + 7 * np.sin(a)) * gain)
        noise = rng.integers(-noise_level, noise_level + 1, signal.shape, dtype=np.int16)
        frame = self.dark.copy()
        channel = frame[v0 : v0 + h, u0 : u0 + w, 2]
        channel[:] = np.clip(channel + signal + noise, 0.0, 255.0).round().astype(np.uint8)
        return frame

    def pair(self, name, angle, rig):
        return reconstruct(
            angle, self.lit(name, angle, 0), self.lit(name, angle, 1), self.dark, rig
        )


def run(output, *, step=0.5, workers=3, phase=0.0, seed=61125, objects=tuple(OBJECTS)):
    if step not in (0.25, 0.5) or not 1 <= workers <= 6:
        raise ValueError("Invalid benchmark settings")
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    events = []
    cv2.setNumThreads(1)
    frames = Frames(seed, phase)
    with tempfile.TemporaryDirectory(prefix="op3general_") as tmp:
        calibration = estimate_rig(Path(tmp), prepare_only=True)
        rig = Rig.load(CalibrationStore(Path(tmp) / "synthetic-only").current)
    for name in objects:
        start = perf_counter()
        with ThreadPoolExecutor(workers) as pool:
            profiles = [
                p
                for pair in pool.map(
                    lambda angle: frames.pair(name, float(angle), rig), np.arange(0.0, 360.0, step)
                )
                for p in pair
            ]
        split = perf_counter()
        result = evaluate(
            profiles,
            rig.axis,
            source=name,
            step=step,
            position_count=round(360 / step),
            synthetic=True,
        )
        end = perf_counter()
        r = result.report
        truth = OBJECTS[name][0]
        signed = [100 * (r[key] / truth - 1.0) for key in ("height_mm3", "slices_mm3", "mesh_mm3")]
        item = dict(
            case=name,
            true_mm3=truth,
            errors_pct=signed,
            projection_and_stripes_s=split - start,
            volume_s=end - split,
            result=r,
        )
        events.append(item)
        write_json(output / (name + ".json"), item)
        print(name, np.round(signed, 4), r["warnings"], flush=True)
    report = dict(
        synthetic=True,
        hardware=False,
        step=step,
        workers=workers,
        phase=phase,
        seed=seed,
        method="Bilinear arc-length deposition, isotropic variable PSF, textured background",
        calibration=calibration,
        events=events,
    )
    write_json(output / "results.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--phase", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=61125)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--step", type=float, default=0.5, choices=(0.25, 0.5))
    p.add_argument("--case", action="append", choices=list(OBJECTS))
    args = p.parse_args()
    run(
        args.out,
        step=args.step,
        workers=args.workers,
        phase=args.phase,
        seed=args.seed,
        objects=args.case or tuple(OBJECTS),
    )
