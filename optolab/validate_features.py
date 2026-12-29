"""Synthetic feature scans. Only the scorer can access dimensions and volume truth."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict, replace
from pathlib import Path
import argparse
import json
import math

import cv2
import numpy as np

from . import precision
from .validation import Frames, simulation_rig
from opto3d.reconstruction.fusion import Profile


@dataclass(frozen=True)
class Specimen:
    kind: str
    a: float  # half extents in mm
    b: float
    height: float
    width: float
    length: float
    depth: float
    phase: float
    dx: float
    dy: float
    seed: int
    occlude: bool = False
    gain: float = 1.0
    noise: int = 3

    def local(self, x, y):
        a = math.radians(self.phase)
        x, y = x - self.dx, y - self.dy
        return x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)

    def opening(self, u, v):
        x, y = u - self.a * 0.34, v + self.b * 0.21
        if self.kind == "slot":
            return (abs(x) < self.width / 2) & (abs(y) < self.length / 2)
        return x * x + y * y < (self.width / 2) ** 2

    def surface(self, x, y):
        u, v = self.local(x, y)
        if self.kind == "free":
            r, t = u / self.a, v / self.b
            z = (
                self.height
                + self.depth * r * r
                + 3.1 * t * t
                + self.width * np.sin(3.4 * r) * np.cos(2.6 * t)
                + self.length * np.sin(3.6 * t)
                - 3 * r * t
            )
            return np.where(r * r + t * t < 1, z, 0.0), np.zeros_like(x, dtype=bool)
        body = (abs(u) < self.a) & (abs(v) < self.b)
        hole = self.opening(u, v)
        return np.where(body, self.height - self.depth * hole, 0.0), hole

    def truth(self):
        if self.kind == "free":
            # The odd terms integrate to zero, E[u²/a²] = E[v²/b²] = 1/4.
            return math.pi * self.a * self.b * (self.height + (self.depth + 3.1) / 4)
        area = self.width * self.length if self.kind == "slot" else math.pi * (self.width / 2) ** 2
        return 4 * self.a * self.b * self.height - area * self.depth


def specimen(kind, i, *, shadow=False):
    rng = np.random.default_rng(375931 + i * 41 + ("blind", "through", "slot", "free").index(kind))
    a, b = rng.uniform([37, 29], [47, 38])
    h = rng.uniform(34, 73)
    width, length = rng.uniform(12, 24), 0.0
    depth = rng.uniform(3, 9)
    if kind == "slot":
        width, length = rng.uniform([7, 15], [17, 36])
    if kind == "through":
        depth = h
    if kind == "free":
        width, length, depth = rng.uniform([4, 3, -7], [11, 9, 12])
    if i == 0 and kind in ("blind", "slot"):
        a, b, h, width, depth = 40.0, 40.0, 70.0, 15.0, 5.0
        length = 15.0 if kind == "slot" else 0.0
    phase, dx, dy = rng.uniform([0, -8, -7], [180, 8, 7])
    return Specimen(
        kind, a, b, h, width, length, depth, phase, dx, dy, int(rng.integers(2**30)), shadow
    )


class FeatureFrames(Frames):
    """Independent PSF renderer with optional visibility tests for straight-wall recesses."""

    def lit_feature(self, obj, angle, channel):
        rng = np.random.default_rng(self.seed + channel + int(100 * angle))
        v, laser = self.rays[channel]
        a = math.radians(angle)
        X, Y = self.r * v[0], self.r * v[1]
        ca, sa = math.cos(a), math.sin(a)
        z, pit = obj.surface(X * ca + Y * sa, Y * ca - X * sa)
        visible = np.ones(len(z), dtype=bool)
        if obj.occlude and pit.any():
            # Convex opening: floor must be visible both from the laser and camera.
            for eye in (laser, self.origin):
                t = (obj.height - z[pit]) / (eye[2] - z[pit])
                x = X[pit] + t * (eye[0] - X[pit])
                y = Y[pit] + t * (eye[1] - Y[pit])
                visible[pit] &= obj.opening(*obj.local(x * ca + y * sa, y * ca - x * sa))
        return self.render(X, Y, z, visible, a, channel, rng, gain=obj.gain, noise_level=obj.noise)


def image_pairs(obj, rig, step, check=lambda: None, progress=lambda *_: None):
    scene = FeatureFrames(obj.seed, obj.phase)
    count = round(360 / step)

    def pair(i):
        check()
        angle = i * step
        a, b = (scene.lit_feature(obj, angle, j) for j in range(2))
        return precision.pair(angle, scene.dark, a, b, rig)

    rows = []
    with ThreadPoolExecutor(4) as pool:
        for start in range(0, count, 16):
            check()
            end = min(start + 16, count)
            for group in pool.map(pair, range(start, end)):
                rows.extend(group)
            progress("投影和提取双光截面", end, count)
    return rows


def demonstration(key, check, progress):
    from time import perf_counter

    start = perf_counter()
    check()
    progress("准备模拟光路", 0, 0)
    rig = simulation_rig()
    shadow = key == "shadow_through"
    kind = key.split("_", 1)[1]
    obj = specimen(kind, 3 if shadow else 0, shadow=shadow or kind in ("blind", "slot"))
    rows = image_pairs(obj, rig, 0.5, check, progress)
    result = precision.analyse(
        rows, rig.axis, step=0.5, synthetic=True, started=start, check=check, progress=progress
    )
    return result, float(obj.truth() / 1000)


def cache(path, rows, spec, step):
    data = {}
    for idx in (0, 1):
        data[f"p{idx}"] = np.vstack([r[idx].points_mm for r in rows])
        data[f"n{idx}"] = np.array([len(r[idx].points_mm) for r in rows])
    data["counts"] = np.array([r[0].signal_counts for r in rows])
    data["changes"] = np.array([r[2] for r in rows])
    with path.open("xb") as f:
        np.savez(f, spec=json.dumps(asdict(spec)), step=step, **data)


def read_cache(path, spec, step):
    with np.load(path, allow_pickle=False) as d:
        if Specimen(**json.loads(str(d["spec"]))) != spec or float(d["step"]) != step:
            raise ValueError(f"参数与缓存不符 {path}")
        clouds = [np.split(d[f"p{i}"], np.cumsum(d[f"n{i}"])[:-1]) for i in (0, 1)]
        counts = d["counts"]
        return [
            (
                Profile(
                    (i // 2) * step,
                    precision.LASERS[i % 2],
                    a,
                    signal_counts=tuple(map(int, counts[i])),
                ),
                Profile(
                    (i // 2) * step,
                    precision.LASERS[i % 2],
                    b,
                    signal_counts=tuple(map(int, counts[i])),
                ),
                int(k),
            )
            for i, (a, b, k) in enumerate(zip(*clouds, d["changes"]))
        ]


def optical_cases():
    for i in (0, 1, 2):
        for kind in ("blind", "slot", "through", "free"):
            yield f"{kind}_{i}", specimen(kind, i, shadow=kind in ("blind", "slot"))
    for kind in ("through", "blind", "slot"):
        yield f"shadow_{kind}", specimen(kind, 3, shadow=True)


def holdout_cases():
    for i, gain, noise in [(41, 0.87, 5), (57, 1.06, 2)]:
        for kind in ("blind", "through", "slot", "free"):
            item = specimen(kind, i, shadow=kind in ("blind", "slot"))
            yield f"reserve_{kind}_{i}", replace(item, gain=gain, noise=noise)


def occlusion_cases():
    """Blind spots: for some of these openings the bottom is never illuminated."""
    for i, (kind, height, width, length, depth) in enumerate(
        [
            ("through", 55, 15, 0, 55),
            ("through", 70, 22, 0, 70),
            ("through", 18, 28, 0, 18),
            ("through", 15, 32, 0, 15),
            ("blind", 52, 12, 0, 9),
            ("blind", 70, 15, 0, 19),
            ("slot", 48, 8, 29, 9),
            ("slot", 60, 6, 25, 17),
        ]
    ):
        item = specimen(kind, 173 + i, shadow=True)
        yield f"visibility_{kind}_{i}", replace(
            item, height=height, width=width, length=length, depth=depth
        )


def geometric_pairs(obj, step, pitch, sigma, perspective):
    """Direct camera-space samples with random phase and independent range noise.

    Here the axial distance is ideal and every floor returns. The simple two
    pitch model is a stress test for sampling, not the optical renderer.
    """
    from opto3d.simulation import geometry

    cfg, _, rotation, eye, axis = geometry()
    rng = np.random.default_rng(obj.seed + 315)
    floor = np.arange(-91, 91, pitch)
    upper_pitch = pitch * (1 - obj.height / 400) if perspective else pitch
    upper = np.arange(-91, 91, upper_pitch)

    def generate():
        for i in range(round(360 / step)):
            a = math.radians(i * step)
            for name, laser in zip(precision.LASERS, ("A", "B")):
                v = np.array(cfg[laser][:2])
                v = v / np.linalg.norm(v)
                x, y = v[0] * math.cos(a) + v[1] * math.sin(a), v[1] * math.cos(a) - v[
                    0
                ] * math.sin(a)
                s = floor + rng.uniform(0, pitch)
                h, _ = obj.surface(s * x, s * y)
                if perspective:
                    t = upper + rng.uniform(0, upper_pitch)
                    top, _ = obj.surface(t * x, t * y)
                    s = np.r_[s[h == 0], t[top > 0]]
                    h = np.r_[h[h == 0], top[top > 0]]
                s += rng.normal(0, sigma / 3, len(s))
                h += rng.normal(0, sigma, len(s))
                cam = (np.column_stack((s * v[0], s * v[1], h)) - eye) @ rotation.T
                p = Profile(i * step, name, cam)
                yield p, p, 0

    return generate(), axis


def measure_case(name, spec, rows, axis, step, images):
    # No object name, dimension, visibility flag or truth passed to estimation.
    r = precision.analyse(rows, axis, step=step, synthetic=True, images=images)
    truth = float(spec.truth() / 1000)
    previous = r.boundary.previous_cm3
    return dict(
        name=name,
        specimen=asdict(spec),
        step_deg=step,
        images=images,
        points=r.optical.report["points"],
        truth_cm3=truth,
        e6_cm3=r.base.report["volume_cm3"],
        p1_cm3=previous,
        candidate_cm3=r.candidate_cm3,
        p1_error_pct=100 * abs(previous / truth - 1),
        error_pct=100 * abs(r.candidate_cm3 / truth - 1),
        selected=r.selected,
        contour=asdict(r.boundary),
        missing_fraction=r.optical.report["missing_fraction"],
        missing_bound_cm3=r.optical.report["missing_bound_cm3"],
        warnings=r.notes,
        compute=r.optical.report["compute"],
    )


def summary(rows):
    a = np.asarray([r["p1_error_pct"] for r in rows])
    b = np.asarray([r["error_pct"] for r in rows])
    return dict(
        samples=len(rows),
        mean_before_pct=float(a.mean()),
        mean_after_pct=float(b.mean()),
        max_before_pct=float(a.max()),
        max_after_pct=float(b.max()),
        improved=int((b < a).sum()),
        same=int((a == b).sum()),
        worse=int((b > a).sum()),
        accepted=sum(r["selected"].startswith("P2") for r in rows),
        review=sum(bool(r["warnings"]) for r in rows),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--suite", choices=["optical", "holdout", "geometry", "visibility"], required=True
    )
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--cache", type=Path, help="Local synthetic image profile cache only")
    cli.add_argument("--variants", type=int, default=16)
    args = cli.parse_args()
    if args.variants < 1 or args.out.exists():
        cli.error("请指定新文件和正整数测试数量")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(1)
    samples = []

    def append(row):
        samples.append(row)
        print(
            row["name"],
            round(row["p1_error_pct"], 5),
            round(row["error_pct"], 5),
            row["selected"],
            row["contour"]["status"],
            flush=True,
        )

    if args.suite == "geometry":
        for i in range(args.variants):
            for kind in ("blind", "slot", "through", "free"):
                obj = specimen(kind, i + 100)
                step = 0.25 if i % 4 == 3 else 0.5
                sigma = [0.008, 0.018, 0.028, 0.012][(i // 2) % 4]
                pitch = [0.165, 0.20, 0.185, 0.225][(i // 2 + i // 8) % 4]
                perspective = bool(i % 2)
                rows, axis = geometric_pairs(obj, step, pitch, sigma, perspective)
                row = measure_case(f"metric_{kind}_{i}", obj, rows, axis, step, False)
                row.update(axial_noise_mm=sigma, pitch_mm=pitch, two_pitches=perspective)
                append(row)
    else:
        rig = simulation_rig()
        cases = {"optical": optical_cases, "holdout": holdout_cases, "visibility": occlusion_cases}[
            args.suite
        ]()
        if args.cache:
            args.cache.mkdir(exist_ok=True, parents=True)
        for name, obj in cases:
            f = args.cache / (name + ".npz") if args.cache else None
            if f and f.exists():
                rows = read_cache(f, obj, 0.5)
            else:
                rows = image_pairs(obj, rig, 0.5)
                if f:
                    cache(f, rows, obj, 0.5)
            append(measure_case(name, obj, rows, rig.axis, 0.5, True))
            del rows
    output = dict(
        synthetic=True, hardware=False, suite=args.suite, summary=summary(samples), samples=samples
    )
    print(output["summary"])
    with args.out.open("x", encoding="utf8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    main()
