"""Generate only simulated examples. No original photographs or personal device IDs."""

from __future__ import annotations
import argparse
import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cv2
import numpy as np

from . import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
from verify_image_scan import run as make_rig
from verify_x02_placement import move_virtual_specimen
from opto3d import ALGORITHM_VERSION
from opto3d.station import scene, specimens
from opto3d.simulation import ALL_TARGETS
from opto3d.scanning.calibrations import Rig, CalibrationStore
from opto3d.scanning.manifest import reconstruct
from opto3d.scanning.analysis import evaluate
from opto3d.station.correction import fingerprint
from opto3d.utils.atomic import write_json
from opto3d.utils.image_io import save_lossless_image

# Poses are recorded for the independent tests, never supplied to registration.
RUNS = [
    ("01_孔槽方体_居中", "B_pockets", 0.0, 0.0, 0.0),
    ("02_孔槽方体_换位", "B_pockets", 5.6, -3.2, 13.0),
    ("03_孔槽方体_复测", "B_pockets", -4.0, 2.4, -7.5),
    ("04_孔槽方体_转向", "B_pockets", 1.2, 6.2, 91.5),
    ("05_孔槽方体_遮挡", "B_pockets", 0.0, 0.0, 0.0),
    ("07_X02_居中", specimens.GAUGE, 0.0, 0.0, 0.0),
    ("08_X02_换位", specimens.GAUGE, 12.0, -14.0, 0.0),
    ("09_圆柱_居中", "A_cylinder", 0.0, 0.0, 0.0),
    ("10_圆柱_偏心", "A_cylinder", 4.6, 2.2, 0.0),
    ("11_起伏曲面_居中", "C_freeform", 0.0, 0.0, 0.0),
    ("12_起伏曲面_换位", "C_freeform", -3.0, 6.0, -32.0),
]


def make_poses(case, dx, dy, angle):
    if case == specimens.GAUGE:
        return move_virtual_specimen((dx, dy))
    original = scene.surface
    c, s = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))

    def moved(name, x, y):
        x, y = x - dx, y - dy
        return original(name, c * x + s * y, -s * x + c * y)

    return patch.object(scene, "surface", moved)


def shade(sim, angle, a, b):
    phi = np.linspace(0, 2 * np.pi, 64)
    t = np.deg2rad(angle)
    x, y = 12 + 7 * np.cos(phi), -8 + 7 * np.sin(phi)
    uv = sim.project(
        np.c_[x * np.cos(t) - y * np.sin(t), x * np.sin(t) + y * np.cos(t), np.full_like(phi, 70.0)]
    )
    for im in (a, b):
        cv2.fillConvexPoly(im, np.rint(uv).astype("i4"), (22, 22, 22))


def write_case(folder, r):
    folder.mkdir()
    write_json(folder / "report.json", r.report)
    g = r.grid
    np.savez_compressed(
        folder / "height.npz", height_mm=g.values, domain=g.domain, x_mm=g.x, y_mm=g.y
    )


def photographic_examples(dest):
    """An illustrative exposure series. The synthetic response is explicitly linear."""
    sim = scene.Simulator()
    dark, a, b = sim.triplet(36, "B_pockets")
    for n, exposure in enumerate([500, 1000, 1500, 2000, 3000, 5000]):
        folder = dest / f"曝光_{exposure:05d}"
        folder.mkdir(parents=True)
        digests = {}
        for name, src in zip(("off", "a", "b"), (dark, a, b)):
            f = folder / (name + ".bmp")
            m = src.astype("f4")
            signal = m[:, :, 2] - 22.0
            # Independent scaling on the second channel prevents single-channel ranking.
            m[:, :, 2] = 22.0 + signal * (exposure / 2000.0) * (0.81 if name == "b" else 1.0)
            image = np.rint(np.clip(m, 0, 255)).astype("u1")
            save_lossless_image(image, f)
            digests[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
        write_json(
            folder / "triplet.json",
            dict(
                synthetic=True,
                serial="SIM-OPTOLAB",
                acquisition_algorithm=ALGORITHM_VERSION,
                status="complete",
                images_sha256=digests,
                frame_numbers=list(range(3 * n + 1, 3 * n + 4)),
                exposure_us=exposure,
                gain_db=0.0,
            ),
        )


def generate(dest, *, workers=3):
    cv2.setNumThreads(1)
    dest.mkdir(exist_ok=False, parents=True)
    reports = dest / "测量记录"
    reports.mkdir()
    photographic_examples(dest / "曝光测试")
    with TemporaryDirectory(prefix="lab_demo_") as tmp:
        make_rig(Path(tmp), prepare_only=True)
        folder = CalibrationStore(Path(tmp) / "synthetic-only").current
        rig = Rig.load(folder)
        calibration_id = fingerprint(folder)
    sensor = scene.Simulator()
    truth = []
    for i, (name, case, dx, dy, angle) in enumerate(RUNS):

        def pair(j):
            deg = j * 0.5
            dark, a, b = sensor.triplet(deg, case)
            if name.startswith("05"):
                shade(sensor, deg, a, b)
            return reconstruct(deg, a, b, dark, rig)

        with make_poses(case, dx, dy, angle), ThreadPoolExecutor(workers) as pool:
            frames = [s for group in pool.map(pair, range(720)) for s in group]
        acq = dict(
            status="complete",
            mode="measure",
            format="synthetic",
            case=case,
            positions=720,
            completed=720,
            serial="SIM-OPTOLAB",
            step_deg=0.5,
            exposure_us=2000.0,
            gain_db=0.0,
            controller="SIM",
            synthetic=True,
            acquisition_algorithm=ALGORITHM_VERSION,
            run_id=f"lab-demo-{name[:2]}",
            calibration_id=calibration_id,
        )
        result = evaluate(
            frames,
            rig.axis,
            source=case,
            step=0.5,
            position_count=720,
            synthetic=True,
            save_cloud=False,
            truth=ALL_TARGETS[case],
            extra=acq,
        )
        write_case(reports / name, result)
        truth.append(dict(id=acq["run_id"], shape=case, x_mm=dx, y_mm=dy, angle_deg=angle))
        print(name, round(result.report["volume_cm3"], 5), result.report["warnings"], flush=True)
        if i == 0:
            result.report["replayed"] = True
            write_case(reports / "06_孔槽方体_同圈复算", result)
    write_json(dest / "模拟摆位真值.json", dict(synthetic=True, poses=truth))
    write_json(
        dest / "模拟停机" / "session.json",
        dict(
            status="stopped",
            synthetic=True,
            mode="measure",
            positions=720,
            completed=217,
            controller="E6",
            error="模拟操作员中止，未生成完整测量结果",
        ),
    )
    return dest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=3, choices=(1, 2, 3, 4))
    args = p.parse_args()
    print(generate(args.out, workers=args.workers))
