"""Compare the exported browser traces with the Python geometry and OpenCV projection."""

from pathlib import Path
import argparse
import csv

import numpy as np
from opto3d.station import scene, specimens
from opto3d.simulation import surface
from opto3d.utils.atomic import write_json

MAPPING = {
    "pockets": "B_pockets",
    "gauge": specimens.GAUGE,
    "twin": specimens.TWIN,
    "wave": "C_freeform",
    "disc": "A_cylinder",
    "block": "A_cube",
    "ring": "B_through",
    "cone": "A_cone",
}


def verify(folder):
    sim = scene.Simulator()
    results = []
    for file, case in MAPPING.items():
        with (folder / (file + ".csv")).open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))[1:]
        assert len(rows) == 1800 and all(r[0] == "模拟" for r in rows)
        angle, dx, dy = map(float, rows[0][2:5])
        a = np.deg2rad(angle)
        c, s = np.cos(a), np.sin(a)
        maximum = [0.0, 0.0, 0.0]
        for k, beam in enumerate("AB"):
            group = rows[k * 900 : (k + 1) * 900]
            assert all(r[5] == beam for r in group)
            actual = np.array([list(map(float, r[6:12])) for r in group])
            t = (np.arange(900) + 0.5) * 0.2 - 90
            origin = np.array(sim.cfg[beam])
            unit = origin[:2] / np.linalg.norm(origin[:2])
            u, v = unit[:, None] * t
            x, y = c * u + s * v - dx, c * v - s * u - dy
            z = surface(case, x, y)
            xy = sim.project(np.c_[u, v, z])
            d = np.abs(np.c_[t, u, v, z, xy] - actual)
            maximum = np.maximum(maximum, [d[:, :3].max(), d[:, 3].max(), d[:, 4:].max()])
            if case in (specimens.GAUGE, specimens.TWIN):
                keep = np.ones(len(t), bool)
                direction = np.array(sim.cfg["laser_aim"]) - origin
                for point in (
                    origin + direction / np.linalg.norm(direction) * sim.cfg["laser_l"] / 2,
                    sim.pupil,
                ):
                    eye = (
                        c * point[0] + s * point[1] - dx,
                        c * point[1] - s * point[0] - dy,
                        point[2],
                    )
                    keep &= specimens.visible(case, x, y, z, eye)
                keep &= (xy[:, 0] >= 0) & (xy[:, 1] >= 0) & (xy[:, 0] < 1440) & (xy[:, 1] < 1080)
                np.testing.assert_array_equal(keep, [r[12] == "可见" for r in group])
        assert max(maximum) < 0.0000051, (file, maximum)
        results.append(
            dict(
                case=case,
                angle=angle,
                dx=dx,
                dy=dy,
                n=len(rows),
                max_xy_mm=float(maximum[0]),
                max_height_mm=float(maximum[1]),
                max_component_px=float(maximum[2]),
                visibility_checked=case in specimens.VOLUMES,
            )
        )
    print("PASS", len(results), "surfaces", sum(r["n"] for r in results), "samples")
    return dict(simulation=True, hardware=False, comparisons=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    if not __debug__:
        cli.error("Enable assertions")
    write_json(args.folder / "projection.json", verify(args.folder))
